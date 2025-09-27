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

@dp.callback_query(F.data.startswith("confirm_withdraw:"))
async def confirm_withdraw_handler(callback: CallbackQuery, state: FSMContext):
    action = callback.data.split(":")[1]
    if action != "yes":
        await state.clear()
        await callback.message.delete()
        await callback.message.answer("❌ Вывод отменен.", reply_markup=get_reply_keyboard())
        return

    user_data = await state.get_data()
    user_id = callback.from_user.id
    amount = user_data.get("withdraw_amount")
    method = user_data.get("withdraw_method")
    details = user_data.get("withdraw_details")

    if not amount or not method:
        await callback.answer("Ошибка: данные устарели", show_alert=True)
        await state.clear()
        return

    # Расчет комиссии и финальной суммы
    fee = amount * 0.05  # 5% комиссия
    final_amount = amount - fee

    # Списание средств
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET balance = balance - ?, withdraw = withdraw + ? WHERE user_id = ?",
                         (amount, amount, user_id))
        # Создание заявки
        cursor = await db.execute(
            "INSERT INTO withdraw_requests (user_id, amount, method, details, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, method, details, int(time.time()))
        )
        request_id = cursor.lastrowid
        await db.commit()

    await state.clear()
    await callback.message.delete()
    await callback.message.answer("✅ Заявка на вывод создана! Ожидайте подтверждения администратора.",
                                  reply_markup=get_reply_keyboard())

    # Лог в админ-чат
    try:
        user = await bot.get_chat(user_id)
        full_name = user.full_name
        username = f"@{user.username}" if user.username else "нет"
    except:
        full_name = f"ID{user_id}"
        username = "нет"

    admin_msg = f"""🆕 <b>Новая заявка на вывод #{request_id}</b>
👤 Пользователь: {full_name} ({username})
🆔 ID: {user_id}
💰 Сумма: {amount:.2f} RUB
💳 Метод: {method}"""
    if details:
        admin_msg += f"\n🔢 Реквизиты: {details}"
    admin_msg += f"""
⚠️ Комиссия: {fee:.2f} RUB
✅ К выплате: {final_amount:.2f} RUB
⏰ Создана: {datetime.fromtimestamp(int(time.time())).strftime('%d.%m.%Y %H:%M:%S')}"""

    admin_builder = InlineKeyboardBuilder()
    admin_builder.button(text="✅ Выплачено",
                         callback_data=f"admin_approve:{request_id}")
    admin_builder.button(
        text="❌ Отказ", callback_data=f"admin_reject:{request_id}")
    admin_builder.adjust(1, 1)

    try:
        await bot.send_message(-1002534050538, admin_msg, reply_markup=admin_builder.as_markup(), parse_mode="HTML")
    except Exception as e:
        print(f"[ERROR] Не удалось отправить лог в админ-чат: {e}")

@dp.message(Command("admin"))
async def admin_panel(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("❌ Доступ запрещен")
        return

    msg = "<b>🔧 Админ-панель</b>"
    builder = InlineKeyboardBuilder()
    builder.button(text="📊 Статистика", callback_data="admin_stats_24h")
    builder.button(text="💰 Выдать баланс", callback_data="admin_give_balance")
    builder.button(text="🎫 Создать промокод",
                   callback_data="admin_create_promocode")
    builder.button(text="📋 Список промокодов",
                   callback_data="admin_list_promocodes")
    builder.button(text="❌ Удалить промокод",
                   callback_data="admin_delete_promocode")
    builder.button(text="📢 Рассылка", callback_data="admin_broadcast")
    builder.button(text="📸 Рассылка с фото",
                   callback_data="admin_broadcast_photo")
    builder.button(text="⚙️ Настройки", callback_data="admin_settings")
    builder.button(text="📋 Заявки на вывод",
                   callback_data="admin_withdraw_requests")
    builder.adjust(2, 2, 2, 2, 1, 1)

    await message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "admin_give_balance")
async def admin_give_balance_handler(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Доступ запрещен", show_alert=True)
        return

    await state.set_state(AdminState.waiting_for_user_id)
    await callback.message.delete()
    await callback.message.answer("Введите ID пользователя:")

@dp.message(AdminState.waiting_for_user_id)
async def handle_admin_user_id_input(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return

    try:
        user_id = int(message.text.strip())
        await state.update_data(target_user_id=user_id)
        # Переиспользуем состояние для суммы
        await state.set_state(AdminState.waiting_for_setting_value)
        await message.answer("Введите сумму для выдачи:")
    except ValueError:
        await message.answer("❌ Неверный ID. Введите целое число.")

@dp.message(AdminState.waiting_for_setting_value)
async def handle_admin_give_balance_amount(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return

    try:
        data = await state.get_data()
        user_id = data.get("target_user_id")
        amount = float(message.text.strip())

        if amount <= 0:
            raise ValueError("Сумма должна быть положительной")

        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id))
            await db.commit()

        await message.answer(f"✅ Баланс пользователя ID{user_id} пополнен на {amount:.2f} RUB.")
        await state.clear()

        # Уведомляем пользователя
        try:
            await bot.send_message(user_id, f"💰 Ваш баланс пополнен на {amount:.2f} RUB администратором.")
        except:
            pass

    except ValueError as e:
        await message.answer(f"❌ Ошибка: {e}. Введите корректную сумму.")
    except Exception as e:
        await message.answer(f"❌ Ошибка при выдаче баланса: {e}")
        await state.clear()

@dp.callback_query(F.data == "admin_create_promocode")
async def admin_create_promocode_handler(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Доступ запрещен", show_alert=True)
        return

    await state.set_state(AdminState.waiting_for_promocode_data)
    await callback.message.delete()
    await callback.message.answer("🎫 Введите данные промокода в формате:\n<code>КОД СУММА КОЛИЧЕСТВО</code>\nПример: <code>BONUS100 100 50</code>")

@dp.message(AdminState.waiting_for_promocode_data)
async def handle_promocode_data_input(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return

    try:
        parts = message.text.strip().split()
        if len(parts) != 3:
            raise ValueError("Неверный формат")

        code = parts[0]
        amount = float(parts[1])
        total_uses = int(parts[2])

        if amount <= 0 or total_uses <= 0:
            raise ValueError("Сумма и количество должны быть положительными")

        async with aiosqlite.connect(DB_PATH) as db:
            try:
                await db.execute("INSERT INTO promocodes (code, amount, creator_id, total_uses, uses_left, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                                 (code, amount, message.from_user.id, total_uses, total_uses, int(time.time())))
                await db.commit()
                await message.answer(f"✅ Промокод '{code}' создан!\nСумма: {amount:.2f} RUB\nКоличество использований: {total_uses}")
            except aiosqlite.IntegrityError:
                await message.answer(f"❌ Промокод '{code}' уже существует.")

        await state.clear()

    except ValueError as e:
        await message.answer(f"❌ Ошибка: {e}\nВведите данные в формате: <code>КОД СУММА КОЛИЧЕСТВО</code>", parse_mode="HTML")
    except Exception as e:
        await message.answer(f"❌ Ошибка при создании промокода: {e}")
        await state.clear()

@dp.callback_query(F.data == "admin_list_promocodes")
async def admin_list_promocodes_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Доступ запрещен", show_alert=True)
        return

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT code, amount, total_uses, uses_left, created_at
            FROM promocodes
            ORDER BY created_at DESC
        """) as cursor:
            promocodes = await cursor.fetchall()

    if not promocodes:
        promocodes_text = "❌ Промокодов нет."
    else:
        promocodes_text = "<b>🎫 СПИСОК ПРОМОКОДОВ</b>\n"
        for code, amount, total_uses, uses_left, created_at in promocodes:
            created_date = datetime.fromtimestamp(
                created_at).strftime('%d.%m.%Y %H:%M')
            promocodes_text += f"\n<b>{code}</b>\n"
            promocodes_text += f"💰 Сумма: {amount:.2f} RUB\n"
            promocodes_text += f"📊 Использований: {total_uses - uses_left}/{total_uses}\n"
            promocodes_text += f"📅 Создан: {created_date}\n"

    builder = InlineKeyboardBuilder()
    builder.button(text="🔙 Назад", callback_data="admin_promocodes")
    await callback.message.edit_text(promocodes_text, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "admin_delete_promocode")
async def admin_delete_promocode_handler(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Доступ запрещен", show_alert=True)
        return

    await state.set_state(AdminState.waiting_for_promo_delete_code)
    await callback.message.delete()
    await callback.message.answer("Введите код промокода для удаления:")

@dp.message(AdminState.waiting_for_promo_delete_code)
async def handle_promo_delete_code_input(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return

    code = message.text.strip()

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("DELETE FROM promocodes WHERE code = ?", (code,)) as cursor:
            if cursor.rowcount > 0:
                await message.answer(f"✅ Промокод '{code}' удален.")
            else:
                await message.answer(f"❌ Промокод '{code}' не найден.")

    await state.clear()

@dp.callback_query(F.data == "admin_broadcast")
async def admin_broadcast_handler(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Доступ запрещен", show_alert=True)
        return

    await state.set_state(AdminState.waiting_for_broadcast_text)
    await callback.message.delete()
    await callback.message.answer("Введите текст рассылки:")

@dp.message(AdminState.waiting_for_broadcast_text)
async def handle_broadcast_text_input(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return

    await state.update_data(broadcast_text=message.text)
    # Переиспользуем состояние
    await state.set_state(AdminState.waiting_for_broadcast_photo)
    builder = InlineKeyboardBuilder()
    # "no" означает без фото
    builder.button(
        text="✅ Да", callback_data="admin_send_broadcast_with_photo:no")
    # "yes" означает с фото
    builder.button(
        text="❌ Нет", callback_data="admin_send_broadcast_with_photo:yes")
    await message.answer("Добавить фото к рассылке?", reply_markup=builder.as_markup())

@dp.callback_query(F.data.startswith("admin_send_broadcast_with_photo:"))
async def admin_send_broadcast_with_photo_handler(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Доступ запрещен", show_alert=True)
        return

    with_photo = callback.data.split(":")[1] == "yes"
    data = await state.get_data()
    text = data.get("broadcast_text")

    if with_photo:
        await state.set_state(AdminState.waiting_for_broadcast_photo)
        await callback.message.delete()
        await callback.message.answer("Отправьте фото для рассылки:")
    else:
        await state.clear()
        # Начинаем рассылку
        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute("SELECT user_id FROM users") as cursor:
                users = await cursor.fetchall()

        sent_count = 0
        failed_count = 0
        await callback.message.edit_text("📢 Рассылка началась...")

        for (user_id,) in users:
            try:
                await bot.send_message(user_id, text, parse_mode="HTML")
                sent_count += 1
            except Exception as e:
                failed_count += 1
                print(
                    f"[ERROR] Не удалось отправить сообщение пользователю {user_id}: {e}")

        await callback.message.edit_text(f"✅ Рассылка завершена!\nОтправлено: {sent_count}\nОшибок: {failed_count}")

@dp.message(AdminState.waiting_for_broadcast_photo)
async def handle_broadcast_photo_input(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return

    if not message.photo:
        await message.answer("❌ Пожалуйста, отправьте фото.")
        return

    photo_id = message.photo[-1].file_id
    data = await state.get_data()
    text = data.get("broadcast_text")

    await state.clear()

    # Начинаем рассылку с фото
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT user_id FROM users") as cursor:
            users = await cursor.fetchall()

    sent_count = 0
    failed_count = 0
    status_msg = await message.answer("📢 Рассылка с фото началась...")

    for (user_id,) in users:
        try:
            await bot.send_photo(user_id, photo_id, caption=text, parse_mode="HTML")
            sent_count += 1
        except Exception as e:
            failed_count += 1
            print(
                f"[ERROR] Не удалось отправить фото пользователю {user_id}: {e}")

    await status_msg.edit_text(f"✅ Рассылка с фото завершена!\nОтправлено: {sent_count}\nОшибок: {failed_count}")

@dp.callback_query(F.data == "admin_settings")
async def admin_settings_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Доступ запрещен", show_alert=True)
        return

    msg = "<b>⚙️ Настройки</b>\n"
    msg += f"Минимальная ставка: {await get_setting('min_bet', '20')} RUB\n"
    msg += f"Комиссия игр: {await get_setting('game_commission', '5')} %\n"

    builder = InlineKeyboardBuilder()
    builder.button(text="💰 Мин. ставка", callback_data="admin_set_min_bet")
    builder.button(text="💸 Комиссия",
                   callback_data="admin_set_game_commission")
    builder.button(text="🔙 Назад", callback_data="admin")
    builder.adjust(2, 1)

    await callback.message.edit_text(msg, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data.startswith("admin_set_"))
async def admin_set_setting_handler(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Доступ запрещен", show_alert=True)
        return

    setting_key = callback.data.split("_")[2]
    await state.update_data(setting_key=setting_key)

    if setting_key == "min_bet":
        msg = "Введите новую минимальную ставку:"
    elif setting_key == "game_commission":
        msg = "Введите новую комиссию (в процентах):"
    else:
        await callback.answer("❌ Неизвестная настройка", show_alert=True)
        return

    await state.set_state(AdminState.waiting_for_setting_value)
    await callback.message.delete()
    await callback.message.answer(msg)

@dp.message(AdminState.waiting_for_setting_value)
async def handle_setting_value_input(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return

    data = await state.get_data()
    setting_key = data.get("setting_key")

    try:
        value_text = message.text.strip()
        if setting_key == "min_bet":
            if not value_text.isdigit():
                raise ValueError("Введите целое число")
            value = int(value_text)
            if value < 1:
                raise ValueError("Минимальная ставка должна быть >= 1")
        elif setting_key == "game_commission":
            if not value_text.replace('.', '', 1).isdigit():
                raise ValueError("Введите число")
            value = float(value_text)
            if value < 0 or value > 100:
                raise ValueError("Комиссия должна быть от 0 до 100")
        else:
            await message.answer("❌ Ошибка: данные устарели.")
            await state.clear()
            return

        await set_setting(setting_key, str(value))
        await state.clear()
        await message.answer("✅ Сохранено")

    except ValueError as e:
        await message.answer(f"❌ Ошибка: {e}")

@dp.callback_query(F.data == "admin_withdraw_requests")
async def admin_withdraw_requests_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Доступ запрещен", show_alert=True)
        return

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT wr.id, wr.user_id, wr.amount, wr.method, wr.details, wr.created_at, u.username
            FROM withdraw_requests wr
            JOIN users u ON wr.user_id = u.user_id
            WHERE wr.status = 'pending'
            ORDER BY wr.created_at ASC
        """) as cursor:
            requests = await cursor.fetchall()

    if not requests:
        msg = "📭 Нет заявок на вывод."
        builder = InlineKeyboardBuilder()
        builder.button(text="🔙 Назад", callback_data="admin")
        await callback.message.edit_text(msg, reply_markup=builder.as_markup())
        return

    for req_id, user_id, amount, method, details, created_at, username in requests:
        name = f"@{username}" if username else f"ID{user_id}"
        date = datetime.fromtimestamp(created_at).strftime('%d.%m.%Y %H:%M')
        msg = f"""📬 <b>Заявка на вывод #{req_id}</b>
👤 Пользователь: {name} (ID: {user_id})
💰 Сумма: {amount:.2f} RUB
💳 Метод: {method}"""
        if details:
            msg += f"\n🔢 Реквизиты: {details}"
        msg += f"\n📅 Создана: {date}"

        builder = InlineKeyboardBuilder()
        builder.button(text="✅ Выплачено",
                       callback_data=f"admin_approve:{req_id}")
        builder.button(text="❌ Отказ", callback_data=f"admin_reject:{req_id}")
        builder.adjust(2)

        try:
            await callback.message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")
        except Exception as e:
            print(f"[ERROR] Не удалось отправить заявку {req_id}: {e}")

    builder = InlineKeyboardBuilder()
    builder.button(text="🔄 Обновить", callback_data="admin_withdraw_requests")
    builder.button(text="🔙 Назад", callback_data="admin")
    builder.adjust(1, 1)
    await callback.message.answer("👆 Заявки на вывод выше.", reply_markup=builder.as_markup())

@dp.callback_query(F.data.startswith("admin_approve:"))
async def admin_approve_withdraw_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Доступ запрещен", show_alert=True)
        return

    try:
        request_id = int(callback.data.split(":")[1])

        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute("""
                SELECT wr.user_id, wr.amount, wr.method, wr.details
                FROM withdraw_requests wr
                WHERE wr.id = ? AND wr.status = 'pending'
            """, (request_id,)) as cursor:
                row = await cursor.fetchone()
                if not row:
                    await callback.answer("❌ Заявка не найдена или уже обработана", show_alert=True)
                    return

            user_id, amount, method, details = row

            # Для других методов сразу одобряем
            await db.execute("UPDATE withdraw_requests SET status = 'approved', processed_at = ?, processed_by = ? WHERE id = ?",
                             (int(time.time()), callback.from_user.id, request_id))
            await db.commit()

            # Уведомляем пользователя
            try:
                await bot.send_message(user_id,
                                       f"""✅ Ваша заявка на вывод #{request_id} ОДОБРЕНА!
💰 Сумма: {amount:.2f} RUB
💳 Метод: {method}""" + (f"\n🔢 Реквизиты: {details}" if details else "") +
                    "\nСпасибо за использование нашего сервиса!",
                    parse_mode="HTML")
            except Exception as e:
                print(
                    f"[ERROR] Не удалось уведомить пользователя {user_id}: {e}")

        await callback.answer("✅ Заявка одобрена", show_alert=True)

    except Exception as e:
        await callback.answer(f"❌ Ошибка: {e}", show_alert=True)

@dp.callback_query(F.data.startswith("admin_reject:"))
async def admin_reject_withdraw_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Доступ запрещен", show_alert=True)
        return

    try:
        request_id = int(callback.data.split(":")[1])

        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute("""
                SELECT wr.user_id, wr.amount
                FROM withdraw_requests wr
                WHERE wr.id = ? AND wr.status = 'pending'
            """, (request_id,)) as cursor:
                row = await cursor.fetchone()
                if not row:
                    await callback.answer("❌ Заявка не найдена или уже обработана", show_alert=True)
                    return

            user_id, amount = row

            # Возвращаем средства пользователю
            await db.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id))
            await db.execute("UPDATE withdraw_requests SET status = 'rejected', processed_at = ?, processed_by = ? WHERE id = ?",
                             (int(time.time()), callback.from_user.id, request_id))
            await db.commit()

            # Уведомляем пользователя
            try:
                await bot.send_message(user_id,
                                       f"""❌ Ваша заявка на вывод #{request_id} ОТКЛОНЕНА.
💰 Сумма {amount:.2f} RUB возвращена на баланс.
Свяжитесь с администратором для уточнения причин.""",
                                       parse_mode="HTML")
            except Exception as e:
                print(
                    f"[ERROR] Не удалось уведомить пользователя {user_id}: {e}")

        await callback.answer("✅ Заявка отклонена", show_alert=True)

    except Exception as e:
        await callback.answer(f"❌ Ошибка: {e}", show_alert=True)
