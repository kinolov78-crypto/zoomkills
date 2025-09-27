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

@dp.callback_query(F.data == "create_check")
async def create_check_handler(callback: CallbackQuery, state: FSMContext):
    await state.set_state(DiceGameState.waiting_for_check_amount)
    await callback.message.delete()
    msg = "⭐️ <b>Создание чека</b>\nВведите сумму для чека:"
    builder = InlineKeyboardBuilder()
    builder.button(text="❌ Отменить", callback_data="show_checks")
    await callback.message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.message(DiceGameState.waiting_for_check_amount)
async def handle_check_amount(message: Message, state: FSMContext):
    try:
        value_text = message.text.strip()
        # Проверка, что ввод является числом (целым или с плавающей точкой)
        if not value_text.replace('.', '', 1).isdigit():
            sent = await message.answer(
                "❌ Ошибка. Введите корректную сумму (например, 100.50).",
                reply_markup=InlineKeyboardBuilder().button(text="🔙 Назад к чекам", callback_data="show_checks").as_markup())
            await asyncio.sleep(5)
            await sent.delete()
            # Игнорируем, если в другом состоянии (например, создание игры)
            return

        value = float(value_text)

        if value < 1:
            sent = await message.answer(
                "❌ Минимальная сумма чека 1 RUB.",
                reply_markup=InlineKeyboardBuilder().button(text="🔙 Назад к чекам", callback_data="show_checks").as_markup())
            await asyncio.sleep(5)
            await sent.delete()
            # Игнорируем, если в другом состоянии (например, создание игры)
            return

        user_id = message.from_user.id
        user_data = await get_user(user_id)
        if not user_data or user_data['balance'] < value:
            sent = await message.answer(
                "❌ Недостаточно средств на балансе.",
                reply_markup=InlineKeyboardBuilder().button(text="🔙 Назад к чекам", callback_data="show_checks").as_markup())
            await asyncio.sleep(5)
            await sent.delete()
            await state.clear()
            return

        # Создание чека
        code = generate_check_code()
        async with aiosqlite.connect(DB_PATH) as db:
            # Проверка на уникальность кода
            while True:
                async with db.execute("SELECT 1 FROM checks WHERE code = ?", (code,)) as cursor:
                    if not await cursor.fetchone():
                        break
                code = generate_check_code()

            await place_bet(user_id, amount)
            await db.execute("INSERT INTO checks (code, creator_id, amount, created_at) VALUES (?, ?, ?, ?)",
                             (code, user_id, value, int(time.time())))
            await db.commit()

        await state.clear()
        msg = f"""✅ Чек создан!
🆔 Код: {code}
💰 Сумма: {value:.2f} RUB

Выберите действие:"""
        builder = InlineKeyboardBuilder()
        builder.button(text="📤 Отправить", switch_inline_query=f"Активируй чек в этом казино: https://t.me/{(await bot.get_me()).username}?start={code}")
        builder.button(text="❌ Удалить чек",
                       callback_data=f"delete_check:{code}")
        builder.button(text="🔙 Назад к чекам", callback_data="show_checks")
        builder.adjust(1, 1, 1)

        await message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")

    except ValueError:
        sent = await message.answer(
            "❌ Ошибка. Введите корректную сумму (например, 100.50).",
            reply_markup=InlineKeyboardBuilder().button(text="🔙 Назад к чекам", callback_data="show_checks").as_markup())
        await asyncio.sleep(5)
        await sent.delete()
        return  # Игнорируем, если в другом состоянии (например, создание игры)

    # Если не в состоянии — не активируем промо. Игнорируем как сумму для чеков/другие сценарии.
    return

@dp.message(lambda msg: msg.text == "🎲 Кости")
async def start_dice_game(message: Message):
    user_id = message.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT dg.game_id, dg.bet, dg.max_players, COUNT(dp.user_id) as current_players
            FROM dice_games dg
            LEFT JOIN dice_players dp ON dg.game_id = dp.game_id
            WHERE dg.status = 'waiting'
            GROUP BY dg.game_id
            HAVING current_players < dg.max_players
            ORDER BY dg.created_at DESC
        """) as cursor:
            games = await cursor.fetchall()

    msg = "<b>🎲 Лобби игры \"Кости\"</b>\n"
    msg += "\n<b>📋 Правила игры:</b>\n"
    msg += "• Игроки делают ставки\n"
    msg += "• Бросается кубик\n"
    msg += "• Побеждает игрок с наибольшим результатом\n"
    msg += "• Игра только между игроками\n"

    builder = InlineKeyboardBuilder()
    builder.button(text="➕ Создать игру", callback_data="create_game_dice")

    if games:
        msg += "\n<b>Доступные лобби:</b>\n"
        for game_id, bet, max_players, current_players in games:
            builder.button(
                text=f"{game_id} ({current_players}/{max_players}) {bet:.0f} RUB",
                callback_data=f"dice_game_info:{game_id}"
            )
    else:
        msg += "\nНет доступных лобби. Создайте своё!"

    builder.button(text="📋 Мои лобби", callback_data="my_games_dice")
    builder.button(text="🔙 Назад", callback_data="back_to_games")
    builder.adjust(1, *[1] * len(games), 1, 1)

    # --- ИЗМЕНЕНО ---
    # Вместо await message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")
    # Используйте отправку фото с подписью:
    try:
        # Замените на путь к вашему файлу
        photo_file = FSInputFile("img/dice_lobby.jpg")
        await message.answer_photo(
            photo=photo_file,
            caption=msg,  # Текст лобби будет подписью к фото
            reply_markup=builder.as_markup(),
            parse_mode="HTML"
        )
    except FileNotFoundError:
        logger.warning(
            "Файл изображения лобби кости не найден: img/dice_lobby.jpg")
        await message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")
    except Exception as e:
        logger.error(f"Ошибка при отправке изображения лобби кости: {e}")
        await message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "create_game_dice")
async def create_game_dice_handler(callback: CallbackQuery, state: FSMContext):
    await state.set_state(DiceGameState.waiting_for_bet)
    await callback.message.delete()
    current_min_bet = await get_setting("min_bet", "20")
    msg = f"Введите ставку на игрока (минимум {current_min_bet} RUB):"
    builder = InlineKeyboardBuilder()
    builder.button(text="❌ Отменить", callback_data="cancel_game_creation")
    builder.button(text="🔙 Назад", callback_data="back_to_dice_lobby")
    await callback.message.answer(msg, reply_markup=builder.as_markup())

@dp.message(DiceGameState.waiting_for_bet)
async def handle_dice_bet_amount(message: Message, state: FSMContext):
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
        await state.set_state(DiceGameState.waiting_for_players)

        msg = "Выберите количество игроков (от 2 до 6):"
        builder = InlineKeyboardBuilder()
        for i in range(2, 7):
            builder.button(text=str(i), callback_data=f"select_players:{i}")
        builder.button(text="❌ Отменить", callback_data="cancel_game_creation")
        builder.adjust(3, 2, 1)
        await message.answer(msg, reply_markup=builder.as_markup())

    except ValueError:
        await message.answer("Введите целое число, например 20")

@dp.callback_query(F.data.startswith("select_players:"))
async def select_players_handler(callback: CallbackQuery, state: FSMContext):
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
                FROM dice_games
                WHERE creator_id = ? AND status = 'waiting'
            """, (user_id,)) as cursor:
                active_games_count = (await cursor.fetchone())[0]
                if active_games_count >= 3:
                    await callback.message.delete()
                    await callback.message.answer(
                        "❌ Вы не можете создать больше 3 активных лобби одновременно. Завершите или дождитесь начала одной из ваших игр.",
                        reply_markup=InlineKeyboardBuilder().button(text="🎲 Вернуться к лобби",
                                                                    callback_data="back_to_dice_lobby").as_markup()
                    )
                    await state.clear()
                    return

        # Создание игры
        game_id = generate_game_id()
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                "INSERT INTO dice_games (game_id, creator_id, bet, max_players, created_at) VALUES (?, ?, ?, ?, ?)",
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
                text="🔙 Назад к лобби", callback_data="back_to_dice_lobby").as_markup()
        )

        # Лог в админ-чат
        try:
            user_chat = await bot.get_chat(user_id)
            username = f"@{user_chat.username}" if user_chat.username else f"ID{user_id}"
        except:
            username = f"ID{user_id}"

        try:
            await bot.send_message(-1002534050538, f"""🆕 Создано лобби Кости!
🆔 ID: {game_id}
👤 Создатель: {username} (ID: {user_id})
💰 Ставка: {bet} RUB
👥 Макс игроков: {players}""")
        except Exception:
            pass

    except Exception as e:
        print(f"[ERROR] Ошибка при создании игры Кости: {e}")
        await callback.answer("❌ Произошла ошибка при создании игры.", show_alert=True)
        await state.clear()

@dp.callback_query(F.data.startswith("dice_game_info:"))
async def dice_game_info_handler(callback: CallbackQuery):
    game_id = callback.data.split(":")[1]
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT dg.bet, dg.max_players, dg.status, dg.creator_id, dg.created_at, dg.winner_id, COUNT(dp.user_id) as current_players
            FROM dice_games dg
            LEFT JOIN dice_players dp ON dg.game_id = dp.game_id
            WHERE dg.game_id = ?
            GROUP BY dg.game_id
        """, (game_id,)) as cursor:
            row = await cursor.fetchone()
            if not row:
                await callback.answer("Игра не найдена", show_alert=True)
                return

        bet, max_players, status, creator_id, created_at, winner_id, current_players = row

        # Проверка, участвует ли пользователь
        async with db.execute("SELECT 1 FROM dice_players WHERE game_id = ? AND user_id = ?", (game_id, user_id)) as cursor:
            is_participant = await cursor.fetchone()

        # Получение информации об игроках для отображения
        players_info = ""
        if status in ["playing", "finished"]:
            async with db.execute("""
                SELECT u.user_id, u.username, dp.dice_value, dp.turn_order
                FROM dice_players dp
                JOIN users u ON dp.user_id = u.user_id
                WHERE dp.game_id = ?
                ORDER BY dp.turn_order
            """, (game_id,)) as cursor:
                players = await cursor.fetchall()
                for p_user_id, p_username, dice_value, turn_order in players:
                    try:
                        name = f"@{p_username}" if p_username else f"ID{p_user_id}"
                    except:
                        name = f"ID{p_user_id}"
                    players_info += f"• {name} (порядок: {turn_order})"
                    if dice_value is not None:
                        players_info += f" - результат: {dice_value}"
                    players_info += "\n"

        info_text = f"""<b>🔍 ИНФОРМАЦИЯ ОБ ИГРЕ</b>
🎮 Тип: Кости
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
                           callback_data=f"join_game:{game_id}")
        builder.button(text="🔙 Назад", callback_data="back_to_dice_lobby")

        await callback.message.delete()
        await callback.message.answer(info_text, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "my_games_dice")
async def my_games_dice_handler(callback: CallbackQuery):
    await callback.message.delete()
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT game_id, bet, max_players, status
            FROM dice_games
            WHERE creator_id = ?
            ORDER BY created_at DESC
        """, (user_id,)) as cursor:
            games = await cursor.fetchall()

    msg = "<b>📋 Ваши лобби (Кости)</b>\n"
    builder = InlineKeyboardBuilder()
    if not games:
        msg += "У вас нет созданных лобби."
    else:
        for game_id, bet, max_players, status in games:
            status_emoji = "⏳" if status == "waiting" else "🎲" if status == "playing" else "✅"
            builder.button(
                text=f"{status_emoji} {game_id} ({bet} RUB)",
                callback_data=f"dice_game_info:{game_id}"
            )
    builder.button(text="🔙 Назад к лобби", callback_data="back_to_dice_lobby")
    builder.adjust(*[1] * len(games), 1)

    await callback.message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "back_to_dice_lobby")
async def back_to_dice_lobby_handler(callback: CallbackQuery):
    await callback.message.delete()
    # Вызываем хендлер меню "Кости"
    # await start_dice_game(callback.message) # Это может вызвать ошибку из-за типа callback.message
    # Лучше отправить новое сообщение:
    from aiogram.types import Message
    fake_message = Message(chat={"id": callback.message.chat.id}, from_user={
                           "id": callback.from_user.id})
    await start_dice_game(fake_message)
