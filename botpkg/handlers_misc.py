# Misc
import time
import asyncio
import aiosqlite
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


async def send_hand_card_stickers(bot: Bot, chat_id: int, hand: list[str]):
    """Отправляет стикеры для карт в руке."""
    sticker_ids = []
    for card_str in hand:  # card_str это строка типа 'A♠️'
        sticker_id = CARD_STICKERS.get(card_str)
        if sticker_id:
            sticker_ids.append(sticker_id)
        # else: # Стикер для этой карты не найден, можно залогировать

    if sticker_ids:
        # Отправляем стикеры медиагруппой
        from aiogram.types import InputMediaDocument
        media = [InputMediaDocument(media=sticker_id)
                 for sticker_id in sticker_ids]
        try:
            # Отправляем медиагруппу
            await bot.send_media_group(chat_id, media)
        except Exception as e:
            print(
                f"[ERROR] Не удалось отправить медиагруппу стикеров карт: {e}")
            # Альтернатива: отправить по одному
            for sticker_id in sticker_ids:
                try:
                    await bot.send_sticker(chat_id, sticker_id)
                except Exception as e2:
                    print(
                        f"[ERROR] Не удалось отправить отдельный стикер карты {sticker_id}: {e2}")


def get_reply_keyboard():
    """Создает основную клавиатуру"""
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🎮 Игры")],
            [KeyboardButton(text="👤 Профиль")],
            [KeyboardButton(text="📚 Информация"),
             KeyboardButton(text="🖥 Статистика")],
        ],
        resize_keyboard=True,
        one_time_keyboard=False
    )
    return kb


def get_games_reply_keyboard():
    """Создает клавиатуру для игр"""
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🎲 Кости"), KeyboardButton(text="🃏 21")],
            [KeyboardButton(text="🎰 Джекпот")],
            [KeyboardButton(text="🔙 Назад")],
        ],
        resize_keyboard=True,
        one_time_keyboard=False
    )
    return kb


def get_profile_inline_keyboard():
    """Создает инлайн клавиатуру для профиля"""
    builder = InlineKeyboardBuilder()
    builder.button(text="🔥 Пополнить", callback_data="deposit")
    builder.button(text="📥 Вывести", callback_data="withdraw")
    builder.button(text="📋 Активировать промокод",
                   callback_data="activate_promo")
    builder.button(text="⭐️ Чеки", callback_data="show_checks")
    builder.button(text="👥 Реферальная система", callback_data="ref_system")
    builder.adjust(2, 2, 1)
    return builder.as_markup()


def get_back_to_profile_kb():
    """Создает кнопку возврата в профиль"""
    builder = InlineKeyboardBuilder()
    builder.button(text="🔙 Вернуться в профиль",
                   callback_data="back_to_profile")
    return builder.as_markup()


def get_games_keyboard():
    """Создает инлайн клавиатуру для игр"""
    builder = InlineKeyboardBuilder()
    builder.button(text="🎲 Кости", callback_data="dice_game")
    builder.button(text="🃏 21", callback_data="blackjack_game")
    builder.button(text="🎰 Джекпот", callback_data="jackpot_game")
    builder.adjust(2, 1)
    return builder.as_markup()


@dp.message(Command("start"), F.chat.type.in_({"group", "supergroup"}))
async def cmd_start_group(message: Message):
    """Обработчик команды /start в группах"""
    me = await bot.get_me()
    link = f"https://t.me/{me.username}"
    await message.reply(f"👋 Я активен. Для полного функционала откройте бота в личных сообщениях: {link}")


@dp.message(Command("start"))
async def cmd_start(message: Message):
    """Обработчик команды /start в личных сообщениях"""
    user = message.from_user
    args = message.text.split()
    ref_code = None
    check_code = None

    if len(args) > 1:
        code = args[1].strip()
        if code.startswith("SI"):
            check_code = code
        else:
            ref_code = code

    user_data = await get_user(user.id)
    if user_data and user_data.get("agreed_policy") == 1:
        pass
    else:
        await add_user(user.id, user.username, ref_code, 0)

        # Лог вступления
        try:
            if ref_code:
                await bot.send_message(-1002534050538, f"👋 Новый пользователь ID{user.id} по реф.коду {ref_code}")
            else:
                await bot.send_message(-1002534050538, f"👋 Новый пользователь ID{user.id} без реферала")
        except Exception:
            pass

        await show_policy(message)
        return

    if check_code:
        async with aiosqlite.connect(DB_PATH) as db:
            # Сначала проверяем, существует ли чек и активен ли он
            async with db.execute("SELECT id, creator_id, amount FROM checks WHERE code = ? AND is_active = 1",
                                  (check_code,)) as cursor:
                row = await cursor.fetchone()
                if not row:
                    sent = await message.answer("❌ Чек не найден или уже активирован.")
                    await asyncio.sleep(3)
                    try:
                        await sent.delete()
                    except:
                        pass
                    return

            check_id, creator_id, amount = row

            # Проверяем, не является ли пользователь создателем чека
            if creator_id == user.id:
                sent = await message.answer("❌ Нельзя активировать свой собственный чек.")
                await asyncio.sleep(3)
                try:
                    await sent.delete()
                except:
                    pass
                return

            await db.execute("UPDATE checks SET is_active = 0, activated_by = ?, activated_at = ?",
                             (user.id, int(time.time())))
            await db.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user.id))
            await db.commit()

        # Уведомляем создателя
        try:
            await bot.send_message(creator_id,
                                   f"🎁 Ваш чек на {amount:.2f} RUB был активирован пользователем "
                                   f"<a href='tg://user?id={user.id}'>{user.full_name}</a>",
                                   parse_mode="HTML")
        except:
            pass

        await message.answer(f"🎉 Чек активирован! На ваш баланс зачислено {amount:.2f} RUB.")

    await message.answer(f"""Привет, {user.full_name}! 🎰
Добро пожаловать в наше казино!
Используй меню ниже 👇""", reply_markup=get_reply_keyboard())


async def show_policy(message: Message):
    """Показывает пользовательское соглашение"""
    policy_text = """📜 <b>Пользовательское соглашение</b>

Приветствуем вас в нашем Telegram-казино!

🔹 Играя у нас, вы соглашаетесь с тем, что:
• Вам исполнилось 18 лет
• Вы несете полную ответственность за свои действия
• Бот не несет ответственности за возможные потери
• Все транзакции финальны и не подлежат возврату
• Администрация оставляет за собой право изменять правила

Нажимая «✅ Принимаю», вы подтверждаете, что прочитали и согласны с условиями."""

    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Принимаю", callback_data="accept_policy")
    await message.answer(policy_text, reply_markup=builder.as_markup(), parse_mode="HTML")


@dp.callback_query(F.data == "accept_policy")
async def accept_policy_handler(callback: CallbackQuery):
    """Обработчик принятия пользовательского соглашения"""
    user_id = callback.from_user.id

    # Обновляем статус согласия в базе данных
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET agreed_policy = 1 WHERE user_id = ?", (user_id,))
        await db.commit()

    # Отвечаем на callback
    await callback.answer("Принято ✅", show_alert=False)

    # Пытаемся убрать инлайн-кнопки
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except TelegramBadRequest:
        pass

    # Отправляем главное меню
    await callback.bot.send_message(
        chat_id=callback.from_user.id,
        text="✅ Соглашение принято! Добро пожаловать в казино!",
        reply_markup=get_reply_keyboard(),
        parse_mode="HTML"
    )


@dp.message(lambda msg: msg.text == "💰 Баланс")
async def balance_handler(message: Message):
    """Обработчик показа баланса"""
    user_id = message.from_user.id
    user_data = await get_user(user_id)
    if user_data:
        await message.answer(f"💰 Ваш баланс: {user_data['balance']:.2f} RUB")
    else:
        await message.answer("❌ Профиль не найден.")


@dp.message(lambda m: m.text == "🎮 Игры")
async def games_menu_handler(message: Message):
    """Обработчик меню игр"""
    await message.answer("Выберите игру:", reply_markup=get_games_reply_keyboard())


@dp.message(lambda m: m.text == "🔙 Назад")
async def back_to_main_menu_handler(message: Message):
    """Обработчик возврата в главное меню"""
    await message.answer("Главное меню:", reply_markup=get_reply_keyboard())


@dp.message(lambda m: m.text == "👤 Профиль")
async def profile_handler(message: Message):
    """Обработчик профиля пользователя"""
    print(f"[DEBUG] Profile handler triggered for user {message.from_user.id}")

    user = message.from_user

    # Проверяем, согласился ли пользователь с политикой
    try:
        data = await get_user(user.id)
        print(f"[DEBUG] User data: {data}")
    except Exception as e:
        print(f"[ERROR] Failed to get user data: {e}")
        await message.answer("❌ Ошибка получения данных профиля.")
        return

    if not data:
        print(f"[DEBUG] No user data found for user {user.id}")
        await message.answer("❌ Профиль не найден. Используйте /start для регистрации.")
        return

    if data.get("agreed_policy") != 1:
        await show_policy(message)
        return

    # Вычисляем дни с нами
    days = 0
    try:
        if data.get("reg_time"):
            days = (int(time.time()) - int(data["reg_time"])) // 86400
    except Exception as e:
        print(f"[ERROR] Failed to calculate days: {e}")

    profile_text = (
        "📊 Ваш профиль\n"
        "➖➖➖➖➖➖➖\n"
        f"👤 Имя: {user.full_name}\n"
        f"🆔 ID: {user.id}\n"
        f"💰 Баланс: {data.get('balance', 0):.2f} RUB\n"
        "➖➖➖➖➖➖➖\n"
        f"📥 Депозитов: {data.get('deposit', 0):.2f} RUB (за неделю {data.get('week_deposit', 0):.2f} RUB)\n"
        "➖➖➖➖➖➖➖\n"
        f"💳 Выводов: {data.get('withdraw', 0):.2f} RUB\n"
        f"🎮 Кол-во игр: {data.get('games', 0)}\n"
        f"❤️ Вы с нами: {days} дней"
    )

    print(f"[DEBUG] Profile text prepared, sending message...")

    try:
        # Попробуем отправить с картинкой
        photo = FSInputFile("img/profile.jpg")
        await message.answer_photo(
            photo=photo,
            caption=profile_text,
            reply_markup=get_profile_inline_keyboard(),
            parse_mode="HTML"
        )
        print("[DEBUG] Sent profile with photo")
    except Exception as e:
        print(f"[DEBUG] Failed to send with photo: {e}")
        try:
            # Отправляем без картинки
            await message.answer(
                profile_text,
                reply_markup=get_profile_inline_keyboard(),
                parse_mode="HTML"
            )
            print("[DEBUG] Sent profile without photo")
        except Exception as e2:
            print(f"[ERROR] Failed to send profile message: {e2}")
            await message.answer("❌ Ошибка отправки профиля.")


@dp.callback_query(F.data == "back_to_profile")
async def back_to_profile_handler(callback: CallbackQuery):
    """Обработчик возврата в профиль"""
    await callback.answer()
    # Имитируем нажатие кнопки профиля
    fake_message = callback.message
    fake_message.from_user = callback.from_user
    fake_message.text = "👤 Профиль"
    await profile_handler(fake_message)


@dp.callback_query(F.data == "show_checks")
async def show_checks_handler(callback: CallbackQuery):
    """Обработчик показа чеков"""
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT code, amount FROM checks WHERE creator_id = ? AND is_active = 1",
                              (user_id,)) as cursor:
            active_checks = await cursor.fetchall()

    msg = "<b>⭐️ Ваши активные чеки:</b>\n"
    builder = InlineKeyboardBuilder()

    if not active_checks:
        msg += "У вас нет активных чеков."
    else:
        for code, amount in active_checks:
            builder.button(
                text=f"Чек {code} ({amount:.2f} RUB)",
                callback_data=f"check_detail:{code}"
            )

    builder.button(text="🆕 Создать чек", callback_data="create_check")
    builder.button(text="🔙 Вернуться в профиль",
                   callback_data="back_to_profile")
    builder.adjust(1)

    await callback.message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")


@dp.callback_query(F.data.startswith("check_detail:"))
async def check_detail_handler(callback: CallbackQuery):
    """Обработчик детализации чека"""
    code = callback.data.split(":", 1)[1]
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT amount, creator_id FROM checks WHERE code = ? AND is_active = 1 AND creator_id = ?",
                              (code, user_id)) as cursor:
            row = await cursor.fetchone()
            if not row:
                await callback.answer("Чек не найден или не принадлежит вам", show_alert=True)
                return

        amount, creator_id = row

    msg = f"""<b>Чек {code}</b>
Сумма: {amount:.2f} RUB
Выберите действие:"""

    builder = InlineKeyboardBuilder()
    builder.button(text="📤 Отправить",
                   switch_inline_query=f"Активируй чек в этом казино: https://t.me/{(await bot.get_me()).username}?start={code}")
    builder.button(text="❌ Удалить чек", callback_data=f"delete_check:{code}")
    builder.button(text="🔙 Назад к чекам", callback_data="show_checks")
    builder.adjust(1)

    await callback.message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")


@dp.callback_query(F.data.startswith("delete_check:"))
async def delete_check_handler(callback: CallbackQuery):
    """Обработчик удаления чека"""
    code = callback.data.split(":")[1]
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT amount, creator_id FROM checks WHERE code = ? AND is_active = 1 AND creator_id = ?",
                              (code, user_id)) as cursor:
            row = await cursor.fetchone()
            if not row:
                await callback.answer("Чек не найден или не принадлежит вам", show_alert=True)
                return

        amount, creator_id = row
        await db.execute("UPDATE checks SET is_active = 0 WHERE code = ?", (code,))
        await db.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id))
        await db.commit()

    await callback.message.answer(f"✅ Чек {code} удален. Сумма {amount:.2f} RUB возвращена на баланс.",
                                  reply_markup=get_back_to_profile_kb())


@dp.callback_query(F.data == "ref_system")
async def referrals_handler(callback: CallbackQuery):
    """Обработчик реферальной системы"""
    user_id = callback.from_user.id
    user_data = await get_user(user_id)

    if not user_data:
        await callback.message.answer("❌ Профиль не найден.")
        return

    ref_code = user_data['ref_code']

    # Статистика рефералов
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(*) FROM referrals WHERE referrer_id = ?", (user_id,)) as cursor:
            ref_count = (await cursor.fetchone())[0]

        async with db.execute("SELECT SUM(total_deposit) FROM referrals WHERE referrer_id = ?", (user_id,)) as cursor:
            total_deposit_row = await cursor.fetchone()
            total_deposit = total_deposit_row[0] if total_deposit_row[0] else 0.0

        async with db.execute("""
            SELECT u.username, u.user_id, r.total_deposit
            FROM referrals r
            JOIN users u ON r.referred_id = u.user_id
            WHERE r.referrer_id = ?
            ORDER BY r.total_deposit DESC
            LIMIT 1
        """, (user_id,)) as cursor:
            best_ref = await cursor.fetchone()

    best_ref_msg = "Больше всего доход: нет"
    if best_ref and best_ref[2] > 0:
        username, user_id_ref, deposit = best_ref
        name = f"@{username}" if username else f"ID{user_id_ref}"
        best_ref_msg = f"Больше всего доход: {name} — {deposit:.2f} RUB"

    bot_username = (await bot.get_me()).username
    ref_link = f"https://t.me/{bot_username}?start={ref_code}"

    msg = f"""<b>👥 Реферальная система</b>
🔗 Твоя реф.ссылка:
<code>{ref_link}</code>

👥 Приглашено: {ref_count}
💰 Общий депозит рефералов: {total_deposit:.2f} RUB
{best_ref_msg}

🎁 Твой бонус: 5% от каждого депозита реферала"""

    builder = InlineKeyboardBuilder()
    builder.button(text="📨 Пригласить друга",
                   switch_inline_query=f"Приглашаю тебя залететь в новый казик! {ref_link}")
    builder.button(text="📈 История приглашённых", callback_data="ref_history")
    builder.button(text="🔙 Вернуться в профиль",
                   callback_data="back_to_profile")
    builder.adjust(1)

    await callback.message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")


@dp.callback_query(F.data == "ref_history")
async def ref_history_handler(callback: CallbackQuery):
    """Обработчик истории рефералов"""
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT u.username, u.user_id, r.total_deposit
            FROM referrals r
            JOIN users u ON r.referred_id = u.user_id
            WHERE r.referrer_id = ?
            ORDER BY r.total_deposit DESC
        """, (user_id,)) as cursor:
            referrals = await cursor.fetchall()

    msg = "<b>📈 История приглашённых:</b>\n"
    if not referrals:
        msg += "У вас пока нет рефералов."
    else:
        for username, user_id_ref, deposit in referrals:
            name = f"@{username}" if username else f"ID{user_id_ref}"
            msg += f"• {name} — {deposit:.2f} RUB\n"

    builder = InlineKeyboardBuilder()
    builder.button(text="🔙 Назад", callback_data="ref_system")
    await callback.message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")


@dp.callback_query(F.data == "cancel_game_creation")
async def cancel_game_creation(callback: CallbackQuery, state: FSMContext):
    """Обработчик отмены создания игры"""
    await state.clear()
    await callback.message.answer("Создание игры отменено.", reply_markup=get_games_keyboard())


@dp.callback_query(F.data == "cancel_game_21_creation")
async def cancel_game_21_creation(callback: CallbackQuery, state: FSMContext):
    """Обработчик отмены создания игры в 21"""
    await state.clear()
    await callback.message.answer("Создание игры отменено.", reply_markup=get_games_keyboard())

# Обработчики для информации и статистики


@dp.message(lambda m: m.text == "📚 Информация")
async def info_handler(message: Message):
    """Обработчик информации"""
    info_text = """📚 <b>Информация о боте</b>

🎰 Добро пожаловать в наше казино!
Здесь вы можете играть в различные азартные игры.

🎮 <b>Доступные игры:</b>
• 🎲 Кости - игра на удачу
• 🃏 21 - классический блэкджек
• 🎰 Джекпот - крутите барабаны!

💰 <b>Финансы:</b>
• Пополнение и вывод средств
• Система чеков для передачи средств
• Реферальная программа (5% от депозитов)

❓ По всем вопросам обращайтесь к администрации."""

    await message.answer(info_text, parse_mode="HTML")


@dp.message(lambda m: m.text == "🖥 Статистика")
async def stats_handler(message: Message):
    """Обработчик статистики"""
    try:
        async with aiosqlite.connect(DB_PATH) as db:
            # Общее количество пользователей
            async with db.execute("SELECT COUNT(*) FROM users") as cursor:
                total_users = (await cursor.fetchone())[0]

            # Активных пользователей (играли в последние 7 дней)
            week_ago = int(time.time()) - 7 * 24 * 60 * 60
            async with db.execute("SELECT COUNT(DISTINCT user_id) FROM games WHERE created_at > ?", (week_ago,)) as cursor:
                active_users = (await cursor.fetchone())[0]

            # Общая сумма депозитов
            async with db.execute("SELECT SUM(deposit) FROM users") as cursor:
                total_deposits = (await cursor.fetchone())[0] or 0

            # Общее количество игр
            async with db.execute("SELECT COUNT(*) FROM games") as cursor:
                total_games = (await cursor.fetchone())[0]

        stats_text = f"""🖥 <b>Статистика бота</b>

👥 Всего пользователей: {total_users}
🔥 Активных за неделю: {active_users}
💰 Общая сумма депозитов: {total_deposits:.2f} RUB
🎮 Всего игр сыграно: {total_games}

📊 Статистика обновляется в реальном времени."""

        await message.answer(stats_text, parse_mode="HTML")
    except Exception as e:
        print(f"[ERROR] Failed to get stats: {e}")
        await message.answer("❌ Ошибка получения статистики.")

# Список известных текстовых кнопок
KNOWN_TEXT_BUTTONS = {
    "🎮 Игры", "👤 Профиль", "📚 Информация", "🖥 Статистика",
    "🎲 Кости", "🃏 21", "🎰 Джекпот", "🔙 Назад"
}


@dp.message()
async def fallback_unknown(message: Message):
    """Обработчик неизвестных сообщений"""
    if message.text and message.text in KNOWN_TEXT_BUTTONS:
        return
    await message.answer("Не понял. Используйте меню ниже 👇", reply_markup=get_reply_keyboard())
