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

@dp.message(lambda msg: msg.text == "🎰 Джекпот")
async def start_jackpot(message: Message):
    user_id = message.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT jg.game_id, jg.bet, jg.max_players, COUNT(jp.user_id) as current_players
            FROM jackpot_games jg
            LEFT JOIN jackpot_players jp ON jg.game_id = jp.game_id
            WHERE jg.status = 'waiting'
            GROUP BY jg.game_id
            HAVING current_players < jg.max_players
            ORDER BY jg.created_at DESC
        """) as cursor:
            games = await cursor.fetchall()

    msg = "<b>🎰 Лобби игры \"Джекпот\"</b>\n"
    msg += "\n<b>📋 Правила игры:</b>\n"
    msg += "• Игроки делают ставки\n"
    msg += "• Все ставки формируют общий банк\n"
    msg += "• Победитель определяется случайным образом\n"
    msg += "• Победитель получает весь банк (минус комиссия)\n"

    builder = InlineKeyboardBuilder()
    builder.button(text="➕ Создать игру", callback_data="create_game_jackpot")

    if games:
        msg += "\n<b>Доступные лобби:</b>\n"
        for game_id, bet, max_players, current_players in games:
            builder.button(
                text=f"{game_id} ({current_players}/{max_players}) {bet:.0f} RUB",
                callback_data=f"jackpot_game_info:{game_id}"
            )
    else:
        msg += "\nНет доступных лобби. Создайте своё!"

    builder.button(text="📋 Мои лобби", callback_data="my_games_jackpot")
    builder.button(text="🔙 Назад", callback_data="back_to_games")
    builder.adjust(1, *[1] * len(games), 1, 1)

    # --- ИЗМЕНЕНО ---
    # Вместо await message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")
    # Используйте отправку фото с подписью:
    try:
        # Замените на путь к вашему файлу
        photo_file = FSInputFile("img/jackpot_lobby.jpg")
        await message.answer_photo(
            photo=photo_file,
            caption=msg,  # Текст лобби будет подписью к фото
            reply_markup=builder.as_markup(),
            parse_mode="HTML"
        )
    except FileNotFoundError:
        logger.warning(
            "Файл изображения лобби Джекпот не найден: img/jackpot_lobby.jpg")
        await message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")
    except Exception as e:
        logger.error(f"Ошибка при отправке изображения лобби Джекпот: {e}")
        await message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "create_game_jackpot")
async def create_game_jackpot_handler(callback: CallbackQuery, state: FSMContext):
    await state.set_state(JackpotGameState.waiting_for_bet)
    await callback.message.delete()
    current_min_bet = await get_setting("min_bet", "20")
    msg = f"Введите ставку на игрока (минимум {current_min_bet} RUB):"
    builder = InlineKeyboardBuilder()
    builder.button(text="❌ Отменить",
                   callback_data="cancel_game_jackpot_creation")
    builder.button(text="🔙 Назад", callback_data="back_to_jackpot_lobby")
    await callback.message.answer(msg, reply_markup=builder.as_markup())

@dp.callback_query(F.data == "cancel_game_jackpot_creation")
async def cancel_game_jackpot_creation(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.delete()
    await callback.message.answer("Создание игры отменено.", reply_markup=get_games_keyboard())

@dp.message(JackpotGameState.waiting_for_bet)
async def handle_jackpot_bet_amount(message: Message, state: FSMContext):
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

        user_id = message.from_user.id
        user_data = await get_user(user_id)
        if not user_data or user_data['balance'] < value:
            await message.answer("❌ Недостаточно средств")
            await state.clear()
            return

        # 🔴 ПРОВЕРКА: Максимум 3 активных лобби у одного создателя
        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute("""
                SELECT COUNT(*)
                FROM jackpot_games
                WHERE creator_id = ? AND status = 'waiting'
            """, (user_id,)) as cursor:
                active_games_count = (await cursor.fetchone())[0]
                if active_games_count >= 3:
                    await message.answer(
                        "❌ Вы не можете создать больше 3 активных лобби одновременно. Завершите или дождитесь начала одной из ваших игр.",
                        reply_markup=InlineKeyboardBuilder().button(text="🎰 Вернуться к лобби",
                                                                    callback_data="back_to_jackpot_lobby").as_markup()
                    )
                    await state.clear()
                    return

        # Создание игры
        game_id = generate_game_id()
        players = 6  # Фиксированное количество игроков
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                "INSERT INTO jackpot_games (game_id, creator_id, bet, max_players, created_at) VALUES (?, ?, ?, ?, ?)",
                (game_id, user_id, value, players, int(time.time()))
            )
            await place_bet(user_id, amount)
            await db.execute("INSERT INTO jackpot_players (game_id, user_id, turn_order) VALUES (?, ?, ?)",
                             (game_id, user_id, 1))  # Создатель всегда первый
            await db.commit()

        await state.clear()
        await message.answer(
            f"""✅ Лобби создано!
🆔 ID: {game_id}
💰 Ставка: {value} RUB
👥 Игроков: 1/{players}
⏳ Ожидаем других игроков...""",
            reply_markup=InlineKeyboardBuilder().button(
                text="🔙 Назад к лобби", callback_data="back_to_jackpot_lobby").as_markup()
        )

        # Лог в админ-чат
        try:
            user_chat = await bot.get_chat(user_id)
            username = f"@{user_chat.username}" if user_chat.username else f"ID{user_id}"
        except:
            username = f"ID{user_id}"

        try:
            await bot.send_message(-1002534050538, f"""🆕 Создано лобби Джекпот!
🆔 ID: {game_id}
👤 Создатель: {username} (ID: {user_id})
💰 Ставка: {value} RUB
👥 Макс игроков: {players}""")
        except Exception:
            pass

    except ValueError:
        await message.answer("Введите целое число, например 20")
    except Exception as e:
        print(f"[ERROR] Ошибка при создании игры Джекпот: {e}")
        await message.answer("❌ Произошла ошибка при создании игры.")
        await state.clear()

@dp.callback_query(F.data.startswith("jackpot_game_info:"))
async def jackpot_game_info_handler(callback: CallbackQuery):
    game_id = callback.data.split(":")[1]
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT jg.bet, jg.max_players, jg.status, jg.creator_id, jg.created_at, jg.winner_id, COUNT(jp.user_id) as current_players
            FROM jackpot_games jg
            LEFT JOIN jackpot_players jp ON jg.game_id = jp.game_id
            WHERE jg.game_id = ?
            GROUP BY jg.game_id
        """, (game_id,)) as cursor:
            row = await cursor.fetchone()
            if not row:
                await callback.answer("Игра не найдена", show_alert=True)
                return

        bet, max_players, status, creator_id, created_at, winner_id, current_players = row

        # Проверка, участвует ли пользователь
        async with db.execute("SELECT 1 FROM jackpot_players WHERE game_id = ? AND user_id = ?", (game_id, user_id)) as cursor:
            is_participant = await cursor.fetchone()

        # Получение информации об игроках для отображения
        players_info = ""
        if status in ["playing", "finished"]:
            async with db.execute("""
                SELECT u.user_id, u.username, jp.turn_order
                FROM jackpot_players jp
                JOIN users u ON jp.user_id = u.user_id
                WHERE jp.game_id = ?
                ORDER BY jp.turn_order
            """, (game_id,)) as cursor:
                players = await cursor.fetchall()
                for p_user_id, p_username, turn_order in players:
                    try:
                        name = f"@{p_username}" if p_username else f"ID{p_user_id}"
                    except:
                        name = f"ID{p_user_id}"
                    players_info += f"• {name} (порядок: {turn_order})\n"

        info_text = f"""<b>🔍 ИНФОРМАЦИЯ ОБ ИГРЕ</b>
🎮 Тип: Джекпот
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
                           callback_data=f"join_game_jackpot:{game_id}")
        builder.button(text="🔙 Назад", callback_data="back_to_jackpot_lobby")

        await callback.message.delete()
        await callback.message.answer(info_text, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "my_games_jackpot")
async def my_games_jackpot_handler(callback: CallbackQuery):
    await callback.message.delete()
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT game_id, bet, max_players, status
            FROM jackpot_games
            WHERE creator_id = ?
            ORDER BY created_at DESC
        """, (user_id,)) as cursor:
            games = await cursor.fetchall()

    msg = "<b>📋 Ваши лобби (Джекпот)</b>\n"
    builder = InlineKeyboardBuilder()
    if not games:
        msg += "У вас нет созданных лобби."
    else:
        for game_id, bet, max_players, status in games:
            status_emoji = "⏳" if status == "waiting" else "🎰" if status == "playing" else "✅"
            builder.button(
                text=f"{status_emoji} {game_id} ({bet} RUB)",
                callback_data=f"jackpot_game_info:{game_id}"
            )
    builder.button(text="🔙 Назад к лобби",
                   callback_data="back_to_jackpot_lobby")
    builder.adjust(*[1] * len(games), 1)

    await callback.message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "back_to_jackpot_lobby")
async def back_to_jackpot_lobby_handler(callback: CallbackQuery):
    await callback.message.delete()
    from aiogram.types import Message
    fake_message = Message(chat={"id": callback.message.chat.id}, from_user={
                           "id": callback.from_user.id})
    await start_jackpot(fake_message)
