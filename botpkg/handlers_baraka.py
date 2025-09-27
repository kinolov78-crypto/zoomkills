# Handlers
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, FSInputFile, ReplyKeyboardMarkup, KeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.exceptions import TelegramBadRequest

from .runtime import bot, dp
from .config import *
from .states import *
from .db import *
from .utils import *

@dp.message(lambda msg: msg.text == "🃏 Баррака")  # <-- Изменено
# <-- Имя функции осталось start_baraka для совместимости
async def start_baraka(message: Message):
    user_id = message.from_user.id
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT bg.game_id, bg.bet, bg.max_players, COUNT(bp.user_id) as current_players
            FROM baraka_games bg
            LEFT JOIN baraka_players bp ON bg.game_id = bp.game_id
            WHERE bg.status = 'waiting'
            GROUP BY bg.game_id
            HAVING current_players < bg.max_players
            ORDER BY bg.created_at DESC
        """) as cursor:
            games = await cursor.fetchall()

    msg = "<b>🃏 Лобби игры \"Баррака\"</b>\n"  # <-- Изменено
    msg += "\n<b>📋 Правила игры:</b>\n"
    msg += "• Начальная раздача: 1 карта\n"
    msg += "• Валет=2, Дама=3, Король=4, Туз=11\n"
    msg += "• Масти 1-10 дают такие же очки\n"
    msg += "• Игра только между игроками\n"
    msg += "• Победитель: игрок с наибольшим счетом ≤21\n"

    builder = InlineKeyboardBuilder()
    builder.button(text="➕ Создать игру", callback_data="create_game_baraka")

    if games:
        msg += "\n<b>Доступные лобби:</b>\n"
        for game_id, bet, max_players, current_players in games:
            builder.button(
                text=f"{game_id} ({current_players}/{max_players}) {bet:.0f} RUB",
                callback_data=f"game_baraka_info:{game_id}"
            )
    else:
        msg += "\nНет доступных лобби. Создайте своё!"

    builder.button(text="📋 Мои лобби", callback_data="my_games_baraka")
    builder.button(text="🔙 Назад", callback_data="back_to_games")
    builder.adjust(1, *[1] * len(games), 1, 1)

    # --- ИЗМЕНЕНО ---
    # Вместо await message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")
    # Используйте отправку фото с подписью:
    try:
        # Замените на путь к вашему файлу
        photo_file = FSInputFile("img/baraka_lobby.jpg")
        await message.answer_photo(
            photo=photo_file,
            caption=msg,  # Текст лобби будет подписью к фото
            reply_markup=builder.as_markup(),
            parse_mode="HTML"
        )
    except FileNotFoundError:
        # <-- Изменено
        logger.warning(
            "Файл изображения лобби Баррака не найден: img/baraka_lobby.jpg")
        await message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")
    except Exception as e:
        # <-- Изменено
        logger.error(f"Ошибка при отправке изображения лобби Баррака: {e}")
        await message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "create_game_baraka")
async def create_game_baraka_handler(callback: CallbackQuery, state: FSMContext):
    await state.set_state(BarakaGameState.waiting_for_bet)
    await callback.message.delete()
    current_min_bet = await get_setting("min_bet", "20")
    msg = f"Введите ставку на игрока (минимум {current_min_bet} RUB):"
    builder = InlineKeyboardBuilder()
    builder.button(text="❌ Отменить",
                   callback_data="cancel_game_baraka_creation")
    builder.button(text="🔙 Назад", callback_data="back_to_baraka_lobby")
    await callback.message.answer(msg, reply_markup=builder.as_markup())

@dp.callback_query(F.data == "cancel_game_baraka_creation")
async def cancel_game_baraka_creation(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.delete()
    await callback.message.answer(
        "Создание игры отменено.",
        reply_markup=InlineKeyboardBuilder().button(text="🃏 Вернуться к лобби",
                                                    callback_data="back_to_baraka_lobby").as_markup()
    )

@dp.message(BarakaGameState.waiting_for_bet)
async def handle_baraka_bet_amount(message: Message, state: FSMContext):
    try:
        value_text = message.text.strip()
        if not value_text.isdigit():
            await message.answer("Введите целое число, например 20")
            return
        value = int(value_text)

        current_min_bet = int(await get_setting("min_bet", "20"))
        if value < current_min_bet:
            await message.answer(f"Минимальная ставка составляет {current_min_bet} RUB")
            return

        # Проверка баланса
        user_id = message.from_user.id
        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)) as cursor:
                row = await cursor.fetchone()
                if not row or row[0] < value:
                    await message.answer("❌ Недостаточно средств")
                    await state.clear()
                    return

            # 🔴 ПРОВЕРКА: Максимум 3 активных лобби у одного создателя
            async with db.execute("""
                SELECT COUNT(*)
                FROM baraka_games
                WHERE creator_id = ? AND status = 'waiting'
            """, (user_id,)) as cursor:
                active_games_count = (await cursor.fetchone())[0]
                if active_games_count >= 3:
                    await message.answer(
                        "❌ Вы не можете создать больше 3 активных лобби одновременно. Завершите или дождитесь начала одной из ваших игр.",
                        reply_markup=InlineKeyboardBuilder().button(text="🃏 Вернуться к лобби",
                                                                    callback_data="back_to_baraka_lobby").as_markup()
                    )
                    await state.clear()
                    return

            # Создание игры
            game_id = generate_game_id()
            players = 6  # Фиксированное количество игроков, можно сделать настраиваемым
            await db.execute(
                "INSERT INTO baraka_games (game_id, creator_id, bet, max_players, created_at) VALUES (?, ?, ?, ?, ?)",
                (game_id, user_id, value, players, int(time.time()))
            )

            # Создаем руку для создателя (1 карта)
            hand = [deal_card()]
            # Предполагается, что эта функция существует
            score = calculate_score(hand)
            await db.execute(
                "INSERT INTO baraka_players (game_id, user_id, hand, score, turn_order) VALUES (?, ?, ?, ?, ?)",
                (game_id, user_id, json.dumps(hand), score, 1)
            )
            await db.execute("UPDATE users SET balance = balance - ? WHERE user_id = ?", (value, user_id))
            await db.commit()

        await state.clear()
        await message.answer(
            f"""✅ Лобби создано!
🆔 ID: {game_id}
💰 Ставка: {value} RUB
👥 Игроков: 1/{players}
⏳ Ожидаем других игроков...""",
            reply_markup=InlineKeyboardBuilder().button(
                text="🔙 Назад к лобби", callback_data="back_to_baraka_lobby").as_markup()
        )

        # Лог в админ-чат
        try:
            user_chat = await bot.get_chat(user_id)
            username = f"@{user_chat.username}" if user_chat.username else f"ID{user_id}"
        except:
            username = f"ID{user_id}"

        try:
            await bot.send_message(
                -1002534050538,  # Замените на ID вашего админ-чата
                f"""🆕 Создано лобби Баррака!
🆔 ID: {game_id}
👤 Создатель: {username} (ID: {user_id})
💰 Ставка: {value} RUB
👥 Макс игроков: {players}"""
            )
        except Exception:
            pass

    except ValueError:
        await message.answer("Введите целое число, например 20")
    except Exception as e:
        print(f"[ERROR] Ошибка при создании игры Баррака: {e}")
        await message.answer("❌ Произошла ошибка при создании игры.")
        await state.clear()

@dp.callback_query(F.data.startswith("game_baraka_info:"))
async def game_baraka_info_handler(callback: CallbackQuery):
    game_id = callback.data.split(":")[1]
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT bg.bet, bg.max_players, bg.status, bg.creator_id, bg.created_at, bg.winner_id, bg.started_at, COUNT(bp.user_id) as current_players
            FROM baraka_games bg
            LEFT JOIN baraka_players bp ON bg.game_id = bp.game_id
            WHERE bg.game_id = ?
            GROUP BY bg.game_id
        """, (game_id,)) as cursor:
            row = await cursor.fetchone()
            if not row:
                await callback.answer("Игра не найдена", show_alert=True)
                return

        bet, max_players, status, creator_id, created_at, winner_id, started_at, current_players = row

        # Проверка, участвует ли пользователь
        async with db.execute("SELECT 1 FROM baraka_players WHERE game_id = ? AND user_id = ?", (game_id, user_id)) as cursor:
            is_participant = await cursor.fetchone()

        # Получение информации об игроках для отображения
        players_info = ""
        if status in ["playing", "finished"]:
            async with db.execute("""
                SELECT u.user_id, u.username, bp.hand, bp.score, bp.is_standing, bp.turn_order
                FROM baraka_players bp
                JOIN users u ON bp.user_id = u.user_id
                WHERE bp.game_id = ?
                ORDER BY bp.turn_order
            """, (game_id,)) as cursor:
                players = await cursor.fetchall()
                for p_user_id, p_username, p_hand_json, p_score, p_is_standing, p_turn_order in players:
                    try:
                        name = f"@{p_username}" if p_username else f"ID{p_user_id}"
                    except:
                        name = f"ID{p_user_id}"
                    hand = json.loads(p_hand_json) if p_hand_json else []
                    players_info += f"• {name} (порядок: {p_turn_order}) - карты: {hand_to_str(hand)} - очки: {p_score}"
                    if p_is_standing:
                        players_info += " - ПАС"
                    players_info += "\n"

        msg = f"""<b>🔍 ИНФОРМАЦИЯ ОБ ИГРЕ</b>
🎮 Тип: Баррака
🆔 ID: {game_id}
👤 Создатель: ID{creator_id}
💰 Ставка: {bet} RUB
👥 Игроков: {current_players}/{max_players}
🔄 Статус: {'Ожидание' if status == 'waiting' else 'Игра' if status == 'playing' else 'Завершена'}
📅 Создана: {datetime.fromtimestamp(created_at).strftime('%d.%m.%Y %H:%M')}
🏆 Победитель: {f'ID{winner_id}' if winner_id else 'Не определен'}

👥 <b>Игроки:</b>
{players_info}"""

        builder = InlineKeyboardBuilder()
        if not is_participant and status == "waiting" and current_players < max_players:
            builder.button(text="✅ Вступить",
                           callback_data=f"join_game_baraka:{game_id}")
        builder.button(text="🔙 Назад", callback_data="back_to_baraka_lobby")

        await callback.message.delete()
        await callback.message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data.startswith("game_baraka_hit:"))
async def game_baraka_hit_handler(callback: CallbackQuery):
    game_id = callback.data.split(":")[1]
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        # Проверяем статус игры и игрока
        async with db.execute("""
            SELECT bg.status, bp.is_standing, bp.hand
            FROM baraka_games bg
            JOIN baraka_players bp ON bg.game_id = bp.game_id
            WHERE bg.game_id = ? AND bp.user_id = ?
        """, (game_id, user_id)) as cursor:
            row = await cursor.fetchone()
            if not row or row[0] != "playing" or row[1]:  # is_standing == 1
                await callback.answer("❌ Ход невозможен", show_alert=True)
                return

        # Добавляем карту
        new_card = deal_card()
        hand_json = row[2]
        hand = json.loads(hand_json) if hand_json else []
        hand.append(new_card)
        new_score = calculate_score(hand)

        # Обновляем данные игрока
        await db.execute(
            "UPDATE baraka_players SET hand = ?, score = ?, last_turn_time = ? WHERE game_id = ? AND user_id = ?",
            (json.dumps(hand), new_score, int(time.time()), game_id, user_id)
        )
        await db.commit()

        # Проверка на перебор (Буст)
        if new_score > 21:
            await db.execute("UPDATE baraka_players SET is_standing = 1 WHERE game_id = ? AND user_id = ?", (game_id, user_id))
            await db.commit()
            # --- ИЗМЕНЕНО ---
            msg_text = f"""❌ Перебор!
Ваши карты: {hand_to_str(hand)}
Сумма: {new_score}"""
            await callback.message.edit_text(msg_text, reply_markup=None)
            # Отправляем стикеры мастей
            await send_hand_card_stickers(bot, user_id, hand)
            # --- КОНЕЦ ИЗМЕНЕНИЯ ---
            # Переход хода к следующему игроку
            await proceed_to_next_baraka_player(game_id, user_id, bot)
            return

        # Редактируем сообщение с новой картой и таймером
        try:
            # --- ИЗМЕНЕНО ---
            msg_text = f"""🃏 Ваш ход в игре Баррака!
Ваши карты: {hand_to_str(hand)}
Сумма: {new_score}
⏳ Осталось: 5:00"""
            # Пытаемся отредактировать существующее сообщение
            await callback.message.edit_text(
                msg_text,
                reply_markup=InlineKeyboardBuilder()
                .button(text="🃏 Взять карту", callback_data=f"game_baraka_hit:{game_id}")
                .button(text="✋ Пас", callback_data=f"game_baraka_stand:{game_id}")
                .as_markup()
            )
            # Отправляем стикеры мастей
            await send_hand_card_stickers(bot, user_id, hand)
            # --- КОНЕЦ ИЗМЕНЕНИЯ ---
            # Перезапускаем таймер
            asyncio.create_task(update_game_21_timer_message(
                bot, user_id, callback.message.message_id, game_id, user_id))
        except:
            # Если редактирование не удалось, отправляем новое сообщение
            # --- ИЗМЕНЕНО ---
            msg_text = f"""🃏 Ваш ход в игре Баррака!
Ваши карты: {hand_to_str(hand)}
Сумма: {new_score}
⏳ Осталось: 5:00"""
            sent = await callback.message.answer(
                msg_text,
                reply_markup=InlineKeyboardBuilder()
                .button(text="🃏 Взять карту", callback_data=f"game_baraka_hit:{game_id}")
                .button(text="✋ Пас", callback_data=f"game_baraka_stand:{game_id}")
                .as_markup()
            )
            # Отправляем стикеры мастей
            await send_hand_card_stickers(bot, user_id, hand)
            # --- КОНЕЦ ИЗМЕНЕНИЯ ---
            # Перезапускаем таймер
            asyncio.create_task(update_game_21_timer_message(
                bot, user_id, sent.message_id, game_id, user_id))

        await callback.answer()

@dp.callback_query(F.data.startswith("game_baraka_stand:"))
async def game_baraka_stand_handler(callback: CallbackQuery):
    game_id = callback.data.split(":")[1]
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        # Проверяем статус игры
        async with db.execute("SELECT bg.status FROM baraka_games bg WHERE bg.game_id = ? AND bg.status = 'playing'", (game_id,)) as cursor:
            if not await cursor.fetchone():
                await callback.answer("❌ Игра не активна", show_alert=True)
                return

        # Проверяем, что это ход игрока (не обязательно, но на всякий случай)
        # async with db.execute("SELECT ... FROM baraka_players WHERE game_id = ? AND user_id = ? AND ...", (game_id, user_id)) as cursor:
        #     if not await cursor.fetchone():
        #          await callback.answer("❌ Это не ваш ход", show_alert=True)
        #          return

        # Устанавливаем флаг "Пас"
        await db.execute("UPDATE baraka_players SET is_standing = 1 WHERE game_id = ? AND user_id = ?", (game_id, user_id))
        await db.commit()

        await callback.message.edit_text("✋ Вы пасанули.", reply_markup=None)
        await callback.answer("Вы пасанули.")

        # Переход хода к следующему игроку
        await proceed_to_next_baraka_player(game_id, user_id, bot)

async def proceed_to_next_baraka_player(game_id: str, current_player_id: int, bot: Bot):
    """Определяет следующего игрока в игре Баррака и отправляет ему сообщение."""
    async with aiosqlite.connect(DB_PATH) as db:
        # Ищем следующего игрока, который еще не пасанул
        async with db.execute("""
            SELECT user_id, hand, score
            FROM baraka_players
            WHERE game_id = ? AND is_standing = 0
            ORDER BY turn_order ASC
            LIMIT 1
        """, (game_id,)) as cursor:
            next_player = await cursor.fetchone()

        if next_player:
            next_pid, hand_json, score = next_player
            hand = json.loads(hand_json)
            try:
                # Пытаемся отредактировать существующее сообщение или отправить новое
                try:
                    await bot.edit_message_text(
                        chat_id=next_pid,
                        # Требуется message_id, который мы не имеем здесь
                        message_id=callback.message.message_id,
                        text=f"""🃏 Ваш ход в игре Баррака!
Ваши карты: {hand_to_str(hand)}
Сумма: {score}
⏳ Осталось: 5:00""",
                        reply_markup=InlineKeyboardBuilder()
                        .button(text="🃏 Взять карту", callback_data=f"game_baraka_hit:{game_id}")
                        .button(text="✋ Пас", callback_data=f"game_baraka_stand:{game_id}")
                        .as_markup()
                    )
                except:
                    # Если редактирование не удалось, отправляем новое сообщение
                    sent = await bot.send_message(
                        next_pid,
                        f"""🃏 Ваш ход в игре Баррака!
Ваши карты: {hand_to_str(hand)}
Сумма: {score}
⏳ Осталось: 5:00""",
                        reply_markup=InlineKeyboardBuilder()
                        .button(text="🃏 Взять карту", callback_data=f"game_baraka_hit:{game_id}")
                        .button(text="✋ Пас", callback_data=f"game_baraka_stand:{game_id}")
                        .as_markup()
                    )
                    asyncio.create_task(update_game_21_timer_message(
                        bot, next_pid, sent.message_id, game_id, next_pid))
            except Exception as e:
                print(
                    f"[ERROR] Не удалось отправить сообщение игроку {next_pid}: {e}")
        else:
            # Все игроки завершили ходы или побустовали - завершаем игру
            await finish_baraka_game(game_id, bot)

async def finish_baraka_game(game_id: str, bot: Bot):
    """Завершает игру Баррака, определяет победителя и раздает выигрыш."""
    import json

    async with aiosqlite.connect(DB_PATH) as db:
        # Получаем данные игры
        async with db.execute("SELECT bet, creator_id FROM baraka_games WHERE game_id = ?", (game_id,)) as cursor:
            game_row = await cursor.fetchone()
            if not game_row:
                print(f"[ERROR] Игра {game_id} не найдена при завершении.")
                return
        bet, creator_id = game_row

        # Получаем всех игроков и их счет
        async with db.execute("""
            SELECT user_id, score, hand
            FROM baraka_players
            WHERE game_id = ?
            ORDER BY turn_order
        """, (game_id,)) as cursor:
            players = await cursor.fetchall()

        if not players:
            print(f"[ERROR] Нет игроков в игре {game_id} при завершении.")
            return

        # Определяем победителя(ей)
        # Лучший счет <= 21
        best_score = -1
        winners = []
        for user_id, score, hand_json in players:
            if score <= 21 and score > best_score:
                best_score = score
                # Сбрасываем список победителей
                winners = [(user_id, score, hand_json)]
            elif score == best_score and score <= 21:
                # Добавляем к списку победителей
                winners.append((user_id, score, hand_json))

        # Рассчитываем банк и выигрыш
        total_pot = bet * len(players)
        commission_percent = float(await get_setting("game_commission", "5"))
        commission = total_pot * (commission_percent / 100)
        prize_pool = total_pot - commission
        prize_per_winner = prize_pool / len(winners) if winners else 0

        # Формируем текст результатов
        results_text = "\n📊 <b>Результаты:</b>\n"
        for user_id, player_score, hand_json in players:
            try:
                user_chat = await bot.get_chat(user_id)
                name = f"@{user_chat.username}" if user_chat.username else f"ID{user_id}"
            except:
                name = f"ID{user_id}"
            hand = json.loads(hand_json) if hand_json else []
            # Определяем статус игрока
            if any(winner_id == user_id for winner_id, _, _ in winners):
                status = "🏆 ПОБЕДИТЕЛЬ"
            elif player_score > 21:
                status = "❌ Проиграл"
            else:
                status = "📈 Участвовал"
            results_text += f"{name}: {hand_to_str(hand)} (Сумма: {player_score}) - {status}\n"

        # Отправляем итог всем игрокам
        for user_id, _, _ in players:
            is_winner = any(winner_id == user_id for winner_id,
                            _, _ in winners)
            try:
                if is_winner:
                    msg = f"""🎉 Игра Баррака {game_id} завершена!
{results_text}
🏆 Вы выиграли! На ваш баланс начислено {prize_per_winner:.2f} RUB (комиссия {commission_percent}%)."""
                else:
                    if winners:
                        winner_ids_text = ", ".join(
                            [str(w[0]) for w in winners])
                        msg = f"""🎲 Игра Баррака {game_id} завершена!
{results_text}
😞 Вы не выиграли в этом раунде.
🏆 Победители: {winner_ids_text}"""
                    else:
                        msg = f"""🎲 Игра Баррака {game_id} завершена!
{results_text}
😞 Нет победителей в этом раунде."""

                await bot.send_message(user_id, msg)
            except:
                pass

        # Обновляем статус игры и победителя (если один)
        # Можно доработать для множественных победителей
        winner_id_to_set = winners[0][0] if len(winners) == 1 else None
        await db.execute("UPDATE baraka_games SET status = 'finished', winner_id = ? WHERE game_id = ?", (winner_id_to_set, game_id))

        # Начисляем выигрыш победителям
        if winners:
            for winner_id, _, _ in winners:
                await db.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (prize_per_winner, winner_id))
            await db.execute("UPDATE users SET games = games + 1 WHERE user_id IN ({})".format(','.join('?' * len(winners))), *[w[0] for w in winners])
        else:
            # Если нет победителей, можно начислить создателю или распределить иначе
            # Пока просто увеличиваем счетчик игр у всех
            user_ids = [p[0] for p in players]
            if user_ids:
                placeholders = ','.join('?' * len(user_ids))
                await db.execute(f"UPDATE users SET games = games + 1 WHERE user_id IN ({placeholders})", *user_ids)

        await db.commit()

        # Лог в админ-чат
        try:
            if winners:
                winners_list = ", ".join([str(w_id) for w_id, _, _ in winners])
                await bot.send_message(
                    -1002534050538,  # Замените на ID вашего админ-чата
                    f"""✅ Игра Баррака завершена
🆔 ID: {game_id}
🏆 Победители: {winners_list}
💰 Приз каждому: {prize_per_winner:.2f} RUB
🏦 Банк: {total_pot:.2f} RUB
💸 Комиссия: {commission:.2f} RUB ({commission_percent}%)"""
                )
            else:
                await bot.send_message(
                    -1002534050538,
                    f"""✅ Игра Баррака завершена
🆔 ID: {game_id}
🏁 Победителей нет
🏦 Банк: {total_pot:.2f} RUB
💸 Комиссия: {commission:.2f} RUB ({commission_percent}%)"""
                )
        except Exception as e:
            print(f"[ERROR] Не удалось отправить лог в админ-чат: {e}")

@dp.callback_query(F.data == "my_games_baraka")
async def my_games_baraka_handler(callback: CallbackQuery):
    await callback.message.delete()
    user_id = callback.from_user.id
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
             SELECT game_id, bet, max_players, status
             FROM baraka_games
             WHERE creator_id = ?
             ORDER BY created_at DESC
         """, (user_id,)) as cursor:
            games = await cursor.fetchall()

    msg = "<b>📋 Ваши лобби (Баррака)</b>\n"
    builder = InlineKeyboardBuilder()
    if not games:
        msg += "У вас нет созданных лобби."
    else:
        for game_id, bet, max_players, status in games:
            status_emoji = "⏳" if status == "waiting" else "🃏" if status == "playing" else "✅"
            builder.button(
                text=f"{status_emoji} {game_id} ({bet} RUB)",
                callback_data=f"game_baraka_info:{game_id}"
            )
    builder.button(text="🔙 Назад к лобби",
                   callback_data="back_to_baraka_lobby")
    builder.adjust(*[1] * len(games), 1)

    await callback.message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "back_to_baraka_lobby")
async def back_to_baraka_lobby_handler(callback: CallbackQuery):
    await callback.message.delete()
    # Вызываем хендлер меню "Баррака"
    # await start_baraka(callback.message) # Это может вызвать ошибку из-за типа callback.message
    # Лучше отправить новое сообщение:
    from aiogram.types import Message
    fake_message = Message(chat={"id": callback.message.chat.id}, from_user={
                           "id": callback.from_user.id})
    await start_baraka(fake_message)
