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
from .utils import can_place_bet, place_bet, pay_win, record_game

KNOWN_TEXT_BUTTONS = {
    "🎮 Игры", "👤 Профиль", "📚 Информация", "🖥 Статистика",
    "🎲 Кости", "🃏 21", "🎰 Джекпот", "🔙 Назад"
}


@dp.message(lambda msg: msg.text == "👤 Профиль")
async def profile_handler(message: Message):
    if message.text in KNOWN_TEXT_BUTTONS:
        return
    user_id = message.from_user.id
    user_data = await get_user(user_id)

    if not user_data:
        await message.answer("❌ Профиль не найден.")
        return

    reg_days = get_reg_days(user_data['reg_time'])
    reg_date = datetime.fromtimestamp(
        user_data['reg_time']).strftime('%d.%m.%Y')

    # Статистика игр
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(*) FROM dice_games WHERE creator_id = ?", (user_id,)) as cursor:
            dice_games_created = (await cursor.fetchone())[0]

        async with db.execute("SELECT COUNT(*) FROM blackjack_games WHERE creator_id = ?", (user_id,)) as cursor:
            bj_games_created = (await cursor.fetchone())[0]

        async with db.execute("SELECT COUNT(*) FROM referrals WHERE referrer_id = ?", (user_id,)) as cursor:
            referrals_count = (await cursor.fetchone())[0]

        async with db.execute("SELECT SUM(total_deposit) FROM referrals WHERE referrer_id = ?", (user_id,)) as cursor:
            referrals_deposits_row = await cursor.fetchone()
            referrals_deposits = referrals_deposits_row[0] if referrals_deposits_row[0] else 0.0

        async with db.execute("SELECT COUNT(*) FROM withdraw_requests WHERE user_id = ?", (user_id,)) as cursor:
            withdraw_requests = (await cursor.fetchone())[0]

    profile_msg = f"""👤 <b>Ваш профиль</b>
🆔 ID: {user_data['user_id']}
💰 Баланс: {user_data['balance']:.2f} RUB
📥 Депозит: {user_data['deposit']:.2f} RUB
📤 Выведено: {user_data['withdraw']:.2f} RUB
🎮 Игр сыграно: {user_data['games']}
📅 Регистрация: {reg_date}
🔗 Реферальный код: {user_data['ref_code']}
🔒 Статус: {user_data['status']}

📊 <b>Статистика:</b>
• Создано игр в кости: {dice_games_created}
• Создано игр в 21: {bj_games_created}
• Приглашено рефералов: {referrals_count}
• Депозиты рефералов: {referrals_deposits:.2f} RUB
• Заявок на вывод: {withdraw_requests}"""

    builder = InlineKeyboardBuilder()
    builder.button(text="💰 Выдать баланс", callback_data="withdraw")
    builder.button(text="📋 Активировать промокод",
                   callback_data="active_promo")
    builder.button(text="⭐️ Чеки", callback_data="show_checks")
    builder.button(text="👥 Реферальная система", callback_data="refferals_sys")
    builder.adjust(2, 2, 2)

    # --- ИЗМЕНЕНО ---
    # Вместо await message.answer(profile_msg, reply_markup=builder.as_markup(), parse_mode="HTML")
    # Используйте отправку фото с подписью:
    try:
        # Замените на путь к вашему файлу
        photo_file = FSInputFile("img/profile.jpg")
        await message.answer_photo(
            photo=photo_file,
            caption=profile_msg,  # Текст профиля будет подписью к фото
            reply_markup=builder.as_markup(),
            parse_mode="HTML"
        )
    except FileNotFoundError:
        # Если файл не найден, отправляем обычное текстовое сообщение как резерв
        logger.warning("Файл изображения профиля не найден: img/profile.jpg")
        await message.answer(profile_msg, reply_markup=builder.as_markup(), parse_mode="HTML")
    except Exception as e:
        # Обработка других возможных ошибок при отправке фото
        logger.error(f"Ошибка при отправке изображения профиля: {e}")
        await message.answer(profile_msg, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data.startswith("join_game:"))
async def join_game_handler(callback: CallbackQuery):
    game_id = callback.data.split(":")[1]
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        # Проверка игры
        async with db.execute("""
            SELECT dg.bet, dg.max_players, dg.status
            FROM dice_games dg
            WHERE dg.game_id = ? AND dg.status = 'waiting'
        """, (game_id,)) as cursor:
            row = await cursor.fetchone()
            if not row:
                await callback.answer("Игра не найдена или уже началась", show_alert=True)
                return
        bet, max_players, status = row

        # Проверка баланса
        async with db.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            if not row or row[0] < bet:
                await callback.answer("❌ Недостаточно средств", show_alert=True)
                return

        # Проверка, не состоит ли уже игрок в этой игре
        async with db.execute("SELECT 1 FROM dice_players WHERE game_id = ? AND user_id = ?", (game_id, user_id)) as cursor:
            if await cursor.fetchone():
                await callback.answer("Вы уже в игре", show_alert=True)
                # Перенаправляем в лобби или показываем инфо об игре?
                # await start_dice_game(callback.message) # Пример перенаправления
                return

        # Проверка, есть ли место
        async with db.execute("SELECT COUNT(*) FROM dice_players WHERE game_id = ?", (game_id,)) as cursor:
            current_players = (await cursor.fetchone())[0]
            if current_players >= max_players:
                await callback.answer("Лобби заполнено", show_alert=True)
                return

        # 🔴 ПРОВЕРКА: Участие в другой активной игре (Кости или 21 или Баррак)
        async with db.execute("""
            SELECT 1 FROM dice_games dg
            WHERE dg.creator_id = ? AND dg.status IN ('waiting', 'playing')
            UNION
            SELECT 1 FROM dice_players dp WHERE dp.user_id = ? AND dp.game_id IN (SELECT game_id FROM dice_games WHERE status IN ('waiting', 'playing'))
            UNION
            SELECT 1 FROM blackjack_games bg
            WHERE bg.creator_id = ? AND bg.status IN ('waiting', 'playing')
            UNION
            SELECT 1 FROM blackjack_players bp WHERE bp.user_id = ? AND bp.game_id IN (SELECT game_id FROM blackjack_games WHERE status IN ('waiting', 'playing'))
            UNION
            SELECT 1 FROM baraka_games bg2
            WHERE bg2.creator_id = ? AND bg2.status IN ('waiting', 'playing')
            UNION
            SELECT 1 FROM baraka_players bp2 WHERE bp2.user_id = ? AND bp2.game_id IN (SELECT game_id FROM baraka_games WHERE status IN ('waiting', 'playing'))
        """, (user_id, user_id, user_id, user_id, user_id, user_id)) as cursor:
            already_in_game = await cursor.fetchone()
            if already_in_game:
                await callback.answer("❌ Вы уже участвуете в другой игре. Дождитесь её окончания.", show_alert=True)
                return

        # Добавляем игрока
        turn_order = current_players + 1
        await db.execute("INSERT INTO dice_players (game_id, user_id, turn_order) VALUES (?, ?, ?)",
                         (game_id, user_id, turn_order))
        await place_bet(user_id, amount)
        await db.commit()

        # Получаем имя нового игрока для уведомления
        try:
            user_chat = await bot.get_chat(user_id)
            new_player_name = f"@{user_chat.username}" if user_chat.username else f"ID{user_id}"
        except:
            new_player_name = f"ID{user_id}"

        # Уведомляем всех игроков в лобби о новом участнике
        async with db.execute("SELECT user_id FROM dice_players WHERE game_id = ?", (game_id,)) as cursor:
            all_players = await cursor.fetchall()

        for (pid,) in all_players:
            if pid == user_id:  # Не отправляем уведомление себе
                continue
            try:
                await bot.send_message(pid, f"👤 Игрок {new_player_name} присоединился к игре {game_id}!")
            except:
                pass

        # Проверка на заполнение лобби
        if current_players + 1 == max_players:
            await db.execute("UPDATE dice_games SET status = 'playing', started_at = ? WHERE game_id = ?", (int(time.time()), game_id))
            await db.commit()

            # Запуск игры
            asyncio.create_task(run_dice_game(game_id))

            await callback.answer("✅ Вы вступили в игру! Игра началась!", show_alert=True)
        else:
            await callback.answer("✅ Вы вступили в игру!", show_alert=True)

        await callback.message.delete()
        await callback.message.answer(
            f"""Вы вступили в игру {game_id}!
⏳ Ожидайте начала...""",
            reply_markup=InlineKeyboardBuilder().button(
                text="🔙 Назад к лобби", callback_data="back_to_dice_lobby").as_markup()
        )

@dp.message(lambda msg: msg.text == "🃏 21")
async def start_blackjack(message: Message):
    if message.text in KNOWN_TEXT_BUTTONS:
        return
    user_id = message.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT bg.game_id, bg.bet, bg.max_players, COUNT(bp.user_id) as current_players
            FROM blackjack_games bg
            LEFT JOIN blackjack_players bp ON bg.game_id = bp.game_id
            WHERE bg.status = 'waiting'
            GROUP BY bg.game_id
            HAVING current_players < bg.max_players
            ORDER BY bg.created_at DESC
        """) as cursor:
            games = await cursor.fetchall()

    msg = "<b>🃏 Лобби игры \"21\"</b>\n"
    msg += "\n<b>📋 Правила игры:</b>\n"
    msg += "• Начальная раздача: 2 карты\n"
    msg += "• Валет=2, Дама=3, Король=4, Туз=11\n"
    msg += "• Масти 1-10 дают такие же очки\n"
    msg += "• Игра только между игроками\n"
    msg += "• Победитель: игрок с наибольшим счетом ≤21\n"

    builder = InlineKeyboardBuilder()
    builder.button(text="➕ Создать игру", callback_data="create_game_21")

    if games:
        msg += "\n<b>Доступные лобби:</b>\n"
        for game_id, bet, max_players, current_players in games:
            builder.button(
                text=f"{game_id} ({current_players}/{max_players}) {bet:.0f} RUB",
                callback_data=f"game_21_info:{game_id}"
            )
    else:
        msg += "\nНет доступных лобби. Создайте своё!"

    builder.button(text="📋 Мои лобби", callback_data="my_games_21")
    builder.button(text="🔙 Назад", callback_data="back_to_games")
    builder.adjust(1, *[1] * len(games), 1, 1)

    # --- ИЗМЕНЕНО ---
    # Вместо await message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")
    # Используйте отправку фото с подписью:
    try:
        # Замените на путь к вашему файлу
        photo_file = FSInputFile("img/blackjack_lobby.jpg")
        await message.answer_photo(
            photo=photo_file,
            caption=msg,  # Текст лобби будет подписью к фото
            reply_markup=builder.as_markup(),
            parse_mode="HTML"
        )
    except FileNotFoundError:
        logger.warning(
            "Файл изображения лобби 21 не найден: img/blackjack_lobby.jpg")
        await message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")
    except Exception as e:
        logger.error(f"Ошибка при отправке изображения лобби 21: {e}")
        await message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "create_game_21")
async def create_game_21_handler(callback: CallbackQuery, state: FSMContext):
    await state.set_state(BlackjackGameState.waiting_for_bet)
    await callback.message.delete()
    current_min_bet = await get_setting("min_bet", "20")
    msg = f"Введите ставку на игрока (минимум {current_min_bet} RUB):"
    builder = InlineKeyboardBuilder()
    builder.button(text="❌ Отменить", callback_data="cancel_game_21_creation")
    builder.button(text="🔙 Назад", callback_data="back_to_21_lobby")
    await callback.message.answer(msg, reply_markup=builder.as_markup())

@dp.message(BlackjackGameState.waiting_for_bet)
async def handle_21_bet_amount(message: Message, state: FSMContext):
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

        await state.update_data(bet_amount=value)
        await state.set_state(BlackjackGameState.waiting_for_players)

        msg = "Выберите количество игроков (от 2 до 6):"
        builder = InlineKeyboardBuilder()
        for i in range(2, 7):
            builder.button(text=str(i), callback_data=f"select_21_players:{i}")
        builder.button(text="❌ Отменить",
                       callback_data="cancel_game_21_creation")
        builder.adjust(3, 2, 1)
        await message.answer(msg, reply_markup=builder.as_markup())

    except ValueError:
        await message.answer("Введите целое число, например 20")

@dp.callback_query(F.data.startswith("select_21_players:"))
async def select_21_players_handler(callback: CallbackQuery, state: FSMContext):
    try:
        players = int(callback.data.split(":")[1])
        if players < 2 or players > 6:
            await callback.answer("Неверное количество игроков", show_alert=True)
            return

        user_data = await state.get_data()
        bet = user_data.get("bet_amount")

        if not bet:
            await callback.answer("Ошибка: данные устарели", show_alert=True)
            await state.clear()
            return

        user_id = callback.from_user.id
        user_data = await get_user(user_id)
        total_cost = bet * players

        if not user_data or user_data['balance'] < total_cost:
            await callback.answer("❌ Недостаточно средств", show_alert=True)
            await state.clear()
            return

        # 🔴 ПРОВЕРКА: Максимум 3 активных лобби у одного создателя
        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute("""
                SELECT COUNT(*)
                FROM blackjack_games
                WHERE creator_id = ? AND status = 'waiting'
            """, (user_id,)) as cursor:
                active_games_count = (await cursor.fetchone())[0]
                if active_games_count >= 3:
                    await callback.message.delete()
                    await callback.message.answer(
                        "❌ Вы не можете создать больше 3 активных лобби одновременно. Завершите или дождитесь начала одной из ваших игр.",
                        reply_markup=InlineKeyboardBuilder().button(text="🃏 Вернуться к лобби",
                                                                    callback_data="back_to_21_lobby").as_markup()
                    )
                    await state.clear()
                    return

        # Создание игры
        game_id = generate_game_id()
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                "INSERT INTO blackjack_games (game_id, creator_id, bet, max_players, created_at) VALUES (?, ?, ?, ?, ?)",
                (game_id, user_id, bet, players, int(time.time()))
            )
            await place_bet(user_id, amount)
            await db.commit()

        await state.clear()
        await callback.message.delete()
        await callback.message.answer(
            f"""✅ Лобби создано!
🆔 ID: {game_id}
💰 Ставка: {bet} RUB
👥 Игроков: 1/{players}
⏳ Ожидаем других игроков...""",
            reply_markup=InlineKeyboardBuilder().button(
                text="🔙 Назад к лобби", callback_data="back_to_21_lobby").as_markup()
        )

        # Лог в админ-чат
        try:
            user_chat = await bot.get_chat(user_id)
            username = f"@{user_chat.username}" if user_chat.username else f"ID{user_id}"
        except:
            username = f"ID{user_id}"

        try:
            await bot.send_message(-1002534050538, f"""🆕 Создано лобби 21!
🆔 ID: {game_id}
👤 Создатель: {username} (ID: {user_id})
💰 Ставка: {bet} RUB
👥 Макс игроков: {players}""")
        except Exception:
            pass

    except Exception as e:
        print(f"[ERROR] Ошибка при создании игры 21: {e}")
        await callback.answer("❌ Произошла ошибка при создании игры.", show_alert=True)
        await state.clear()

@dp.callback_query(F.data.startswith("game_21_info:"))
async def game_21_info_handler(callback: CallbackQuery):
    game_id = callback.data.split(":")[1]
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT bg.bet, bg.max_players, bg.status, bg.creator_id, bg.created_at, bg.winner_id, bg.started_at, COUNT(bp.user_id) as current_players
            FROM blackjack_games bg
            LEFT JOIN blackjack_players bp ON bg.game_id = bp.game_id
            WHERE bg.game_id = ?
            GROUP BY bg.game_id
        """, (game_id,)) as cursor:
            row = await cursor.fetchone()
            if not row:
                await callback.answer("Игра не найдена", show_alert=True)
                return

        bet, max_players, status, creator_id, created_at, winner_id, started_at, current_players = row

        # Проверка, участвует ли пользователь
        async with db.execute("SELECT 1 FROM blackjack_players WHERE game_id = ? AND user_id = ?", (game_id, user_id)) as cursor:
            is_participant = await cursor.fetchone()

        # Получение информации об игроках для отображения
        players_info = ""
        if status in ["playing", "finished"]:
            async with db.execute("""
                SELECT u.user_id, u.username, bp.hand, bp.score, bp.is_standing, bp.turn_order
                FROM blackjack_players bp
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

        info_text = f"""<b>🔍 ИНФОРМАЦИЯ ОБ ИГРЕ</b>
🎮 Тип: 21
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
                           callback_data=f"join_game_21:{game_id}")
        builder.button(text="🔙 Назад", callback_data="back_to_21_lobby")

        await callback.message.delete()
        await callback.message.answer(info_text, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data.startswith("join_game_21:"))
async def join_game_21_handler(callback: CallbackQuery):
    game_id = callback.data.split(":")[1]
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        # Проверка игры
        async with db.execute("""
            SELECT bg.bet, bg.max_players, bg.status
            FROM blackjack_games bg
            WHERE bg.game_id = ? AND bg.status = 'waiting'
        """, (game_id,)) as cursor:
            row = await cursor.fetchone()
            if not row:
                await callback.answer("Игра не найдена или уже началась", show_alert=True)
                return
        bet, max_players, status = row

        # Проверка баланса
        async with db.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            if not row or row[0] < bet:
                await callback.answer("❌ Недостаточно средств", show_alert=True)
                return

        # Проверка, не состоит ли уже игрок в этой игре
        async with db.execute("SELECT 1 FROM blackjack_players WHERE game_id = ? AND user_id = ?", (game_id, user_id)) as cursor:
            if await cursor.fetchone():
                await callback.answer("Вы уже в игре", show_alert=True)
                # Перенаправляем в лобби или показываем инфо об игре?
                # await start_blackjack(callback.message) # Пример перенаправления
                return

        # Проверка, есть ли место
        async with db.execute("SELECT COUNT(*) FROM blackjack_players WHERE game_id = ?", (game_id,)) as cursor:
            current_players = (await cursor.fetchone())[0]
            if current_players >= max_players:
                await callback.answer("Лобби заполнено", show_alert=True)
                return

        # 🔴 ПРОВЕРКА: Участие в другой активной игре (Кости или 21 или Баррак)
        async with db.execute("""
            SELECT 1 FROM dice_games dg
            WHERE dg.creator_id = ? AND dg.status IN ('waiting', 'playing')
            UNION
            SELECT 1 FROM dice_players dp WHERE dp.user_id = ? AND dp.game_id IN (SELECT game_id FROM dice_games WHERE status IN ('waiting', 'playing'))
            UNION
            SELECT 1 FROM blackjack_games bg
            WHERE bg.creator_id = ? AND bg.status IN ('waiting', 'playing')
            UNION
            SELECT 1 FROM blackjack_players bp WHERE bp.user_id = ? AND bp.game_id IN (SELECT game_id FROM blackjack_games WHERE status IN ('waiting', 'playing'))
            UNION
            SELECT 1 FROM baraka_games bg2
            WHERE bg2.creator_id = ? AND bg2.status IN ('waiting', 'playing')
            UNION
            SELECT 1 FROM baraka_players bp2 WHERE bp2.user_id = ? AND bp2.game_id IN (SELECT game_id FROM baraka_games WHERE status IN ('waiting', 'playing'))
        """, (user_id, user_id, user_id, user_id, user_id, user_id)) as cursor:
            already_in_game = await cursor.fetchone()
            if already_in_game:
                await callback.answer("❌ Вы уже участвуете в другой игре. Дождитесь её окончания.", show_alert=True)
                return

        # Добавляем игрока с начальной раздачей (2 карты)
        hand = [deal_card(), deal_card()]
        score = calculate_score(hand)
        turn_order = current_players + 1
        await db.execute(
            "INSERT INTO blackjack_players (game_id, user_id, hand, score, turn_order) VALUES (?, ?, ?, ?, ?)",
            (game_id, user_id, json.dumps(hand), score, turn_order)
        )
        await place_bet(user_id, amount)
        await db.commit()

        # Получаем имя нового игрока для уведомления
        try:
            user_chat = await bot.get_chat(user_id)
            new_player_name = f"@{user_chat.username}" if user_chat.username else f"ID{user_id}"
        except:
            new_player_name = f"ID{user_id}"

        # Уведомляем всех игроков в лобби о новом участнике
        async with db.execute("SELECT user_id FROM blackjack_players WHERE game_id = ?", (game_id,)) as cursor:
            all_players = await cursor.fetchall()

        for (pid,) in all_players:
            if pid == user_id:  # Не отправляем уведомление себе
                continue
            try:
                await bot.send_message(pid, f"👤 Игрок {new_player_name} присоединился к игре {game_id}!")
            except:
                pass

        # Проверка на заполнение лобби
        if current_players + 1 == max_players:
            await db.execute("UPDATE blackjack_games SET status = 'playing', started_at = ? WHERE game_id = ?", (int(time.time()), game_id))
            await db.commit()

            # Отправляем сообщение с таймером первому игроку
            async with db.execute("""
                SELECT user_id, hand, score
                FROM blackjack_players
                WHERE game_id = ?
                ORDER BY turn_order ASC
                LIMIT 1
            """, (game_id,)) as cursor:
                first_player = await cursor.fetchone()
                if first_player:
                    first_pid, hand_json, score = first_player
                    hand = json.loads(hand_json)
                    try:
                        sent = await bot.send_message(
                            first_pid,
                            f"""🃏 Ваш ход в игре 21!
Ваши карты: {hand_to_str(hand)}
Сумма: {score}
⏳ Осталось: 5:00""",
                            reply_markup=InlineKeyboardBuilder()
                            .button(text="🃏 Взять карту", callback_data=f"game_21_hit:{game_id}")
                            .button(text="✋ Пас", callback_data=f"game_21_stand:{game_id}")
                            .as_markup()
                        )
                        asyncio.create_task(update_game_21_timer_message(
                            bot, first_pid, sent.message_id, game_id, first_pid))
                    except Exception as e:
                        print(
                            f"[ERROR] Не удалось отправить сообщение игроку {first_pid}: {e}")

            # Уведомляем всех, что игра началась
            for (pid,) in all_players:
                try:
                    await bot.send_message(pid, f"▶️ Игра {game_id} началась! Игроки берут карты по очереди.")
                except:
                    pass

            await callback.answer("✅ Вы вступили в игру! Игра началась!", show_alert=True)
        else:
            await callback.answer("✅ Вы вступили в игру!", show_alert=True)

        await callback.message.delete()
        await callback.message.answer(
            f"""Вы вступили в игру {game_id}!
⏳ Ожидайте начала...""",
            reply_markup=InlineKeyboardBuilder().button(
                text="🔙 Назад к лобби", callback_data="back_to_21_lobby").as_markup()
        )

async def update_game_21_timer_message(bot: Bot, user_id: int, message_id: int, game_id: str, player_id: int, duration: int = 300):
    """Обновляет сообщение с таймером для игрока в 21."""
    end_time = time.time() + duration
    while time.time() < end_time:
        remaining = int(end_time - time.time())
        if remaining <= 0:
            break

        # Форматируем оставшееся время: M:SS
        mins, secs = divmod(remaining, 60)
        timer_text = f"{mins}:{secs:02d}"

        try:
            # Получаем текущую руку игрока для отображения
            async with aiosqlite.connect(DB_PATH) as db:
                async with db.execute("SELECT hand, score FROM blackjack_players WHERE game_id = ? AND user_id = ?",
                                      (game_id, player_id)) as cursor:
                    row = await cursor.fetchone()
                    if row:
                        hand_json, score = row
                        hand = json.loads(hand_json)
                        # Обновляем сообщение
                        await bot.edit_message_text(
                            chat_id=user_id,
                            message_id=message_id,
                            text=f"""🃏 Ваш ход в игре 21!
Ваши карты: {hand_to_str(hand)}
Сумма: {score}
⏳ Осталось: {timer_text}""",
                            reply_markup=InlineKeyboardBuilder()
                            .button(text="🃏 Взять карту", callback_data=f"game_21_hit:{game_id}")
                            .button(text="✋ Пас", callback_data=f"game_21_stand:{game_id}")
                            .as_markup()
                        )
                    else:
                        # Игрок не найден, возможно, игра завершена
                        break
        except Exception as e:
            # print(f"[DEBUG] Ошибка при обновлении таймера для {user_id}: {e}")
            # Ошибка может возникнуть, если сообщение удалено или изменено
            break

        await asyncio.sleep(1)  # Обновление каждую секунду

    # Время вышло
    try:
        # Автоматический пас
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("UPDATE blackjack_players SET is_standing = 1 WHERE game_id = ? AND user_id = ?",
                             (game_id, player_id))
            await db.commit()

        await bot.edit_message_text(
            chat_id=user_id,
            message_id=message_id,
            text="⏰ Время вышло! Вы автоматически пасанули.",
            reply_markup=None
        )

        # Переход хода к следующему игроку
        await proceed_to_next_player(game_id, player_id, bot)

    except Exception as e:
        print(f"[ERROR] Ошибка при завершении таймера для {user_id}: {e}")

async def proceed_to_next_player(game_id: str, current_player_id: int, bot: Bot):
    """Определяет следующего игрока в игре 21 и отправляет ему сообщение."""
    async with aiosqlite.connect(DB_PATH) as db:
        # Ищем следующего игрока, который еще не пасанул
        async with db.execute("""
            SELECT user_id, hand, score
            FROM blackjack_players
            WHERE game_id = ? AND is_standing = 0
            ORDER BY turn_order ASC
            LIMIT 1
        """, (game_id,)) as cursor:
            next_player = await cursor.fetchone()

        if next_player:
            next_pid, hand_json, score = next_player
            hand = json.loads(hand_json)
            try:
                sent = await bot.send_message(
                    next_pid,
                    f"""🃏 Ваш ход в игре 21!
Ваши карты: {hand_to_str(hand)}
Сумма: {score}
⏳ Осталось: 5:00""",
                    reply_markup=InlineKeyboardBuilder()
                    .button(text="🃏 Взять карту", callback_data=f"game_21_hit:{game_id}")
                    .button(text="✋ Пас", callback_data=f"game_21_stand:{game_id}")
                    .as_markup()
                )
                asyncio.create_task(update_game_21_timer_message(
                    bot, next_pid, sent.message_id, game_id, next_pid))
            except Exception as e:
                print(
                    f"[ERROR] Не удалось отправить сообщение игроку {next_pid}: {e}")
        else:
            # Все игроки завершили ходы или побустовали - завершаем игру
            await finish_blackjack_game(game_id, bot)

@dp.callback_query(F.data.startswith("game_21_hit:"))
async def game_21_hit_handler(callback: CallbackQuery):
    game_id = callback.data.split(":")[1]
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        # Проверяем статус игры и игрока
        async with db.execute("""
            SELECT bg.status, bp.is_standing, bp.hand
            FROM blackjack_games bg
            JOIN blackjack_players bp ON bg.game_id = bp.game_id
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
            "UPDATE blackjack_players SET hand = ?, score = ?, last_turn_time = ? WHERE game_id = ? AND user_id = ?",
            (json.dumps(hand), new_score, int(time.time()), game_id, user_id)
        )
        await db.commit()

        # Проверка на перебор (Буст)
        if new_score > 21:
            await db.execute("UPDATE blackjack_players SET is_standing = 1 WHERE game_id = ? AND user_id = ?", (game_id, user_id))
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
            await proceed_to_next_player(game_id, user_id, bot)
            return

        # Редактируем сообщение с новой картой и таймером
        try:
            # --- ИЗМЕНЕНО ---
            msg_text = f"""🃏 Ваш ход в игре 21!
Ваши карты: {hand_to_str(hand)}
Сумма: {new_score}
⏳ Осталось: 5:00"""
            # Пытаемся отредактировать существующее сообщение
            await callback.message.edit_text(
                msg_text,
                reply_markup=InlineKeyboardBuilder()
                .button(text="🃏 Взять карту", callback_data=f"game_21_hit:{game_id}")
                .button(text="✋ Пас", callback_data=f"game_21_stand:{game_id}")
                .as_markup()
            )
            # Отправляем стикеры мастей
            await send_hand_card_stickers(bot, user_id, hand)
            # --- КОНЕЦ ИЗМЕНЕНИЯ ---
            # Перезапускаем таймер
            asyncio.create_task(update_game_21_timer_message(
                bot, user_id, callback.message.message_id, game_id, user_id))
        except:
            msg_text = f"""🃏 Ваш ход в игре 21!
Ваши карты: {hand_to_str(hand)}
Сумма: {new_score}
⏳ Осталось: 5:00"""
            sent = await callback.message.answer(msg_text, reply_markup=InlineKeyboardBuilder()
                                                 .button(text="🃏 Взять карту", callback_data=f"game_21_hit:{game_id}")
                                                 .button(text="✋ Пас", callback_data=f"game_21_stand:{game_id}")
                                                 .as_markup())
            # Отправляем стикеры мастей
            await send_hand_card_stickers(bot, user_id, hand)
            # --- КОНЕЦ ИЗМЕНЕНИЯ ---
            # Перезапускаем таймер
            asyncio.create_task(update_game_21_timer_message(
                bot, user_id, sent.message_id, game_id, user_id))

        await callback.answer()

@dp.callback_query(F.data.startswith("game_21_stand:"))
async def game_21_stand_handler(callback: CallbackQuery):
    game_id = callback.data.split(":")[1]
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        # Проверяем статус игры
        async with db.execute("SELECT bg.status FROM blackjack_games bg WHERE bg.game_id = ? AND bg.status = 'playing'", (game_id,)) as cursor:
            if not await cursor.fetchone():
                await callback.answer("❌ Игра не активна", show_alert=True)
                return

        # Проверяем, что это ход игрока (не обязательно, но на всякий случай)
        # async with db.execute("SELECT ... FROM blackjack_players WHERE game_id = ? AND user_id = ? AND ...", (game_id, user_id)) as cursor:
        #     if not await cursor.fetchone():
        #          await callback.answer("❌ Это не ваш ход", show_alert=True)
        #          return

        # Устанавливаем флаг "Пас"
        await db.execute("UPDATE blackjack_players SET is_standing = 1 WHERE game_id = ? AND user_id = ?", (game_id, user_id))
        await db.commit()

        await callback.message.edit_text("✋ Вы пасанули.", reply_markup=None)
        await callback.answer("Вы пасанули.")

        # Переход хода к следующему игроку
        await proceed_to_next_player(game_id, user_id, bot)

async def finish_blackjack_game(game_id: str, bot: Bot):
    """Завершает игру 21, определяет победителя и раздает выигрыш."""
    import json

    async with aiosqlite.connect(DB_PATH) as db:
        # Получаем данные игры
        async with db.execute("SELECT bet, creator_id FROM blackjack_games WHERE game_id = ?", (game_id,)) as cursor:
            game_row = await cursor.fetchone()
            if not game_row:
                print(f"[ERROR] Игра {game_id} не найдена при завершении.")
                return
        bet, creator_id = game_row

        # Получаем всех игроков и их счет
        async with db.execute("""
            SELECT user_id, score, hand
            FROM blackjack_players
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
                    msg = f"""🎉 Игра 21 {game_id} завершена!
{results_text}
🏆 Вы выиграли! На ваш баланс начислено {prize_per_winner:.2f} RUB (комиссия {commission_percent}%)."""
                else:
                    if winners:
                        winner_ids_text = ", ".join(
                            [str(w[0]) for w in winners])
                        msg = f"""🎲 Игра 21 {game_id} завершена!
{results_text}
😞 Вы не выиграли в этом раунде.
🏆 Победители: {winner_ids_text}"""
                    else:
                        msg = f"""🎲 Игра 21 {game_id} завершена!
{results_text}
😞 Нет победителей в этом раунде."""

                await bot.send_message(user_id, msg)
            except:
                pass

        # Обновляем статус игры и победителя (если один)
        # Можно доработать для множественных победителей
        winner_id_to_set = winners[0][0] if len(winners) == 1 else None
        await db.execute("UPDATE blackjack_games SET status = 'finished', winner_id = ? WHERE game_id = ?", (winner_id_to_set, game_id))

        # Начисляем выигрыш победителям
        if winners:
            for winner_id, _, _ in winners:
                await pay_win(user_id, prize)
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
                await bot.send_message(-1002534050538, f"""✅ Игра 21 завершена
🆔 ID: {game_id}
🏆 Победители: {winners_list}
💰 Приз каждому: {prize_per_winner:.2f} RUB
🏦 Банк: {total_pot:.2f} RUB
💸 Комиссия: {commission:.2f} RUB ({commission_percent}%)""")
            else:
                await bot.send_message(-1002534050538, f"""✅ Игра 21 завершена
🆔 ID: {game_id}
🏁 Победителей нет
🏦 Банк: {total_pot:.2f} RUB
💸 Комиссия: {commission:.2f} RUB ({commission_percent}%)""")
        except Exception as e:
            print(f"[ERROR] Не удалось отправить лог в админ-чат: {e}")

@dp.callback_query(F.data == "my_games_21")
async def my_games_21_handler(callback: CallbackQuery):
    await callback.message.delete()
    user_id = callback.from_user.id
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
             SELECT game_id, bet, max_players, status
             FROM blackjack_games
             WHERE creator_id = ?
             ORDER BY created_at DESC
         """, (user_id,)) as cursor:
            games = await cursor.fetchall()

    msg = "<b>📋 Ваши лобби (21)</b>\n"
    builder = InlineKeyboardBuilder()
    if not games:
        msg += "У вас нет созданных лобби."
    else:
        for game_id, bet, max_players, status in games:
            status_emoji = "⏳" if status == "waiting" else "🃏" if status == "playing" else "✅"
            builder.button(
                text=f"{status_emoji} {game_id} ({bet} RUB)",
                callback_data=f"game_21_info:{game_id}"
            )
    builder.button(text="🔙 Назад к лобби", callback_data="back_to_21_lobby")
    builder.adjust(*[1] * len(games), 1)

    await callback.message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "back_to_21_lobby")
async def back_to_21_lobby_handler(callback: CallbackQuery):
    await callback.message.delete()
    # Вызываем хендлер меню "21"
    # await start_blackjack(callback.message) # Это может вызвать ошибку из-за типа callback.message
    # Лучше отправить новое сообщение:
    from aiogram.types import Message
    fake_message = Message(chat={"id": callback.message.chat.id}, from_user={
                           "id": callback.from_user.id})
    await start_blackjack(fake_message)

@dp.callback_query(F.data.startswith("join_game_baraka:"))
async def join_game_baraka_handler(callback: CallbackQuery):
    game_id = callback.data.split(":")[1]
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        # Проверка игры
        async with db.execute("""
            SELECT bg.bet, bg.max_players, bg.status
            FROM baraka_games bg
            WHERE bg.game_id = ? AND bg.status = 'waiting'
        """, (game_id,)) as cursor:
            row = await cursor.fetchone()
            if not row:
                await callback.answer("Игра не найдена или уже началась", show_alert=True)
                return
        bet, max_players, status = row

        # Проверка баланса
        async with db.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            if not row or row[0] < bet:
                await callback.answer("❌ Недостаточно средств", show_alert=True)
                return

        # Проверка, не состоит ли уже игрок в этой игре
        async with db.execute("SELECT 1 FROM baraka_players WHERE game_id = ? AND user_id = ?", (game_id, user_id)) as cursor:
            if await cursor.fetchone():
                await callback.answer("Вы уже в игре", show_alert=True)
                # Перенаправляем в лобби или показываем инфо об игре?
                # await start_baraka(callback.message) # Пример перенаправления
                return

        # Проверка, есть ли место
        async with db.execute("SELECT COUNT(*) FROM baraka_players WHERE game_id = ?", (game_id,)) as cursor:
            current_players = (await cursor.fetchone())[0]
            if current_players >= max_players:
                await callback.answer("Лобби заполнено", show_alert=True)
                return

        # 🔴 ПРОВЕРКА: Участие в другой активной игре (Кости или 21 или Баррак)
        async with db.execute("""
            SELECT 1 FROM dice_games dg
            WHERE dg.creator_id = ? AND dg.status IN ('waiting', 'playing')
            UNION
            SELECT 1 FROM dice_players dp WHERE dp.user_id = ? AND dp.game_id IN (SELECT game_id FROM dice_games WHERE status IN ('waiting', 'playing'))
            UNION
            SELECT 1 FROM blackjack_games bg
            WHERE bg.creator_id = ? AND bg.status IN ('waiting', 'playing')
            UNION
            SELECT 1 FROM blackjack_players bp WHERE bp.user_id = ? AND bp.game_id IN (SELECT game_id FROM blackjack_games WHERE status IN ('waiting', 'playing'))
            UNION
            SELECT 1 FROM baraka_games bg2
            WHERE bg2.creator_id = ? AND bg2.status IN ('waiting', 'playing')
            UNION
            SELECT 1 FROM baraka_players bp2 WHERE bp2.user_id = ? AND bp2.game_id IN (SELECT game_id FROM baraka_games WHERE status IN ('waiting', 'playing'))
        """, (user_id, user_id, user_id, user_id, user_id, user_id)) as cursor:
            already_in_game = await cursor.fetchone()
            if already_in_game:
                await callback.answer("❌ Вы уже участвуете в другой игре. Дождитесь её окончания.", show_alert=True)
                return

        # Создаем руку для нового игрока (1 карта)
        hand = [deal_card()]
        score = calculate_score(hand)
        turn_order = current_players + 1
        await db.execute(
            "INSERT INTO baraka_players (game_id, user_id, hand, score, turn_order) VALUES (?, ?, ?, ?, ?)",
            (game_id, user_id, json.dumps(hand), score, turn_order)
        )
        await place_bet(user_id, amount)
        await db.commit()

        # Получаем имя нового игрока для уведомления
        try:
            user_chat = await bot.get_chat(user_id)
            new_player_name = f"@{user_chat.username}" if user_chat.username else f"ID{user_id}"
        except:
            new_player_name = f"ID{user_id}"

        # Уведомляем всех игроков в лобби о новом участнике
        async with db.execute("SELECT user_id FROM baraka_players WHERE game_id = ?", (game_id,)) as cursor:
            all_players = await cursor.fetchall()

        for (pid,) in all_players:
            if pid == user_id:  # Не отправляем уведомление себе
                continue
            try:
                await bot.send_message(pid, f"👤 Игрок {new_player_name} присоединился к игре {game_id}!")
            except:
                pass

        # Проверка на заполнение лобби
        if current_players + 1 == max_players:
            await db.execute("UPDATE baraka_games SET status = 'playing', started_at = ? WHERE game_id = ?", (int(time.time()), game_id))
            await db.commit()

            # Отправляем сообщение с таймером первому игроку
            async with db.execute("""
                SELECT user_id, hand, score
                FROM baraka_players
                WHERE game_id = ?
                ORDER BY turn_order ASC
                LIMIT 1
            """, (game_id,)) as cursor:
                first_player = await cursor.fetchone()
                if first_player:
                    first_pid, hand_json, score = first_player
                    hand = json.loads(hand_json)
                    try:
                        sent = await bot.send_message(
                            first_pid,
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
                            bot, first_pid, sent.message_id, game_id, first_pid))  # Используем существующую функцию таймера
                    except Exception as e:
                        print(
                            f"[ERROR] Не удалось отправить сообщение игроку {first_pid}: {e}")

            # Уведомляем всех, что игра началась
            for (pid,) in all_players:
                try:
                    await bot.send_message(pid, f"▶️ Игра {game_id} началась! Игроки берут карты по очереди.")
                except:
                    pass

            await callback.answer("✅ Вы вступили в игру! Игра началась!", show_alert=True)
        else:
            await callback.answer("✅ Вы вступили в игру!", show_alert=True)

        await callback.message.delete()
        await callback.message.answer(
            f"""Вы вступили в игру {game_id}!
⏳ Ожидайте начала...""",
            reply_markup=InlineKeyboardBuilder().button(
                text="🔙 Назад к лобби", callback_data="back_to_baraka_lobby").as_markup()
        )

@dp.callback_query(F.data.startswith("join_game_jackpot:"))
async def join_game_jackpot_handler(callback: CallbackQuery):
    game_id = callback.data.split(":")[1]
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        # Проверка игры
        async with db.execute("""
            SELECT jg.bet, jg.max_players, jg.status
            FROM jackpot_games jg
            WHERE jg.game_id = ? AND jg.status = 'waiting'
        """, (game_id,)) as cursor:
            row = await cursor.fetchone()
            if not row:
                await callback.answer("Игра не найдена или уже началась", show_alert=True)
                return
        bet, max_players, status = row

        # Проверка баланса
        async with db.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            if not row or row[0] < bet:
                await callback.answer("❌ Недостаточно средств", show_alert=True)
                return

        # Проверка, не состоит ли уже игрок в этой игре
        async with db.execute("SELECT 1 FROM jackpot_players WHERE game_id = ? AND user_id = ?", (game_id, user_id)) as cursor:
            if await cursor.fetchone():
                await callback.answer("Вы уже в игре", show_alert=True)
                return

        # Проверка, есть ли место
        async with db.execute("SELECT COUNT(*) FROM jackpot_players WHERE game_id = ?", (game_id,)) as cursor:
            current_players = (await cursor.fetchone())[0]
            if current_players >= max_players:
                await callback.answer("Лобби заполнено", show_alert=True)
                return

        # 🔴 ПРОВЕРКА: Участие в другой активной игре (Кости или 21 или Баррак)
        async with db.execute("""
            SELECT 1 FROM dice_games dg
            WHERE dg.creator_id = ? AND dg.status IN ('waiting', 'playing')
            UNION
            SELECT 1 FROM dice_players dp WHERE dp.user_id = ? AND dp.game_id IN (SELECT game_id FROM dice_games WHERE status IN ('waiting', 'playing'))
            UNION
            SELECT 1 FROM blackjack_games bg
            WHERE bg.creator_id = ? AND bg.status IN ('waiting', 'playing')
            UNION
            SELECT 1 FROM blackjack_players bp WHERE bp.user_id = ? AND bp.game_id IN (SELECT game_id FROM blackjack_games WHERE status IN ('waiting', 'playing'))
            UNION
            SELECT 1 FROM baraka_games bg2
            WHERE bg2.creator_id = ? AND bg2.status IN ('waiting', 'playing')
            UNION
            SELECT 1 FROM baraka_players bp2 WHERE bp2.user_id = ? AND bp2.game_id IN (SELECT game_id FROM baraka_games WHERE status IN ('waiting', 'playing'))
            UNION
            SELECT 1 FROM jackpot_games jg2
            WHERE jg2.creator_id = ? AND jg2.status IN ('waiting', 'playing')
            UNION
            SELECT 1 FROM jackpot_players jp2 WHERE jp2.user_id = ? AND jp2.game_id IN (SELECT game_id FROM jackpot_games WHERE status IN ('waiting', 'playing'))
        """, (user_id, user_id, user_id, user_id, user_id, user_id, user_id, user_id)) as cursor:
            already_in_game = await cursor.fetchone()
            if already_in_game:
                await callback.answer("❌ Вы уже участвуете в другой игре. Дождитесь её окончания.", show_alert=True)
                return

        # Добавляем игрока
        turn_order = current_players + 1
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("INSERT INTO jackpot_players (game_id, user_id, turn_order) VALUES (?, ?, ?)",
                             (game_id, user_id, turn_order))
            await place_bet(user_id, amount)
            await db.commit()

        # Получаем имя нового игрока для уведомления
        try:
            user_chat = await bot.get_chat(user_id)
            new_player_name = f"@{user_chat.username}" if user_chat.username else f"ID{user_id}"
        except:
            new_player_name = f"ID{user_id}"

        # Уведомляем всех игроков в лобби о новом участнике
        async with db.execute("SELECT user_id FROM jackpot_players WHERE game_id = ?", (game_id,)) as cursor:
            all_players = await cursor.fetchall()

        for (pid,) in all_players:
            if pid == user_id:  # Не отправляем уведомление себе
                continue
            try:
                await bot.send_message(pid, f"👤 Игрок {new_player_name} присоединился к игре {game_id}!")
            except:
                pass

        # Проверка на заполнение лобби
        if current_players + 1 == max_players:
            await db.execute("UPDATE jackpot_games SET status = 'playing' WHERE game_id = ?", (game_id,))
            await db.commit()

            # Запуск игры
            asyncio.create_task(run_jackpot_game(game_id))

            await callback.answer("✅ Вы вступили в игру! Игра началась!", show_alert=True)
        else:
            await callback.answer("✅ Вы вступили в игру!", show_alert=True)

        await callback.message.delete()
        await callback.message.answer(
            f"""Вы вступили в игру {game_id}!
⏳ Ожидайте начала...""",
            reply_markup=InlineKeyboardBuilder().button(
                text="🔙 Назад к лобби", callback_data="back_to_jackpot_lobby").as_markup()
        )

@dp.callback_query(F.data == "admin_stats_24h")
async def admin_stats_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Доступ запрещен", show_alert=True)
        return

    period = callback.data.split("_")[2]  # 24h, 7d, 14d, 30d, all
    if period == "24h":
        time_filter = int(time.time()) - 86400
        period_name = "24 часа"
    elif period == "7d":
        time_filter = int(time.time()) - 604800
        period_name = "7 дней"
    elif period == "14d":
        time_filter = int(time.time()) - 1209600
        period_name = "14 дней"
    elif period == "30d":
        time_filter = int(time.time()) - 2592000
        period_name = "30 дней"
    else:  # all
        time_filter = 0
        period_name = "все время"

    async with aiosqlite.connect(DB_PATH) as db:
        # Активные пользователи (регистрация в период)
        async with db.execute("SELECT COUNT(*) FROM users WHERE reg_time > ?", (time_filter,)) as cursor:
            users_period = (await cursor.fetchone())[0]

        # Всего пользователей
        async with db.execute("SELECT COUNT(*) FROM users") as cursor:
            total_users = (await cursor.fetchone())[0]

        # Статистика игр
        async with db.execute("SELECT COUNT(*) FROM dice_games") as cursor:
            total_dice_games = (await cursor.fetchone())[0]
        async with db.execute("SELECT COUNT(*) FROM blackjack_games") as cursor:
            total_bj_games = (await cursor.fetchone())[0]

        # Статистика финансов
        async with db.execute("SELECT SUM(balance) FROM users") as cursor:
            total_balance_row = await cursor.fetchone()
            total_balance = total_balance_row[0] if total_balance_row[0] else 0.0

        async with db.execute("SELECT SUM(deposit) FROM users") as cursor:
            total_deposit_row = await cursor.fetchone()
            total_deposit = total_deposit_row[0] if total_deposit_row[0] else 0.0

        async with db.execute("SELECT SUM(withdraw) FROM users") as cursor:
            total_withdraw_row = await cursor.fetchone()
            total_withdraw = total_withdraw_row[0] if total_withdraw_row[0] else 0.0

    msg = f"""📊 <b>Статистика за {period_name}</b>
👥 Активные пользователи: {users_period}
👥 Всего пользователей: {total_users}
🎲 Игр в Кости: {total_dice_games}
🃏 Игр в 21: {total_bj_games}
💰 Общий баланс: {total_balance:.2f} RUB
📥 Общий депозит: {total_deposit:.2f} RUB
📤 Общий вывод: {total_withdraw:.2f} RUB"""

    builder = InlineKeyboardBuilder()
    builder.button(text="📊 24ч", callback_data="admin_stats_24h")
    builder.button(text="📊 7д", callback_data="admin_stats_7d")
    builder.button(text="📊 14д", callback_data="admin_stats_14d")
    builder.button(text="📊 30д", callback_data="admin_stats_30d")
    builder.button(text="📊 Все", callback_data="admin_stats_all")
    builder.button(text="🔙 Назад", callback_data="admin")
    builder.adjust(3, 2, 1)

    await callback.message.edit_text(msg, reply_markup=builder.as_markup(), parse_mode="HTML")
