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

@dp.callback_query(F.data == "withdraw")
async def withdraw_handler(callback: CallbackQuery, state: FSMContext):
    await state.set_state(WithdrawState.waiting_for_amount)
    await callback.message.delete()
    msg = "📤 <b>Вывод средств</b>\nВведите сумму для вывода:"
    builder = InlineKeyboardBuilder()
    builder.button(text="❌ Отменить", callback_data="cancel_withdraw")
    await callback.message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "cancel_withdraw")
async def cancel_withdraw_handler(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.delete()
    await callback.message.answer("❌ Вывод отменен.", reply_markup=get_reply_keyboard())

@dp.message(WithdrawState.waiting_for_amount)
async def handle_withdraw_amount(message: Message, state: FSMContext):
    try:
        value_text = message.text.strip()
        if not value_text.replace('.', '', 1).isdigit():
            await message.answer("❌ Ошибка. Введите корректную сумму (например, 100.50).")
            return
        value = float(value_text)

        if value < 100:
            await message.answer("❌ Минимальная сумма вывода 100 RUB.")
            return

        user_id = message.from_user.id
        user_data = await get_user(user_id)
        if not user_data or user_data['balance'] < value:
            await message.answer("❌ Недостаточно средств на балансе.")
            await state.clear()
            return

        await state.update_data(withdraw_amount=value)
        await state.set_state(WithdrawState.waiting_for_method)

        msg = f"📤 <b>Вывод средств</b>\nСумма: {value:.2f} RUB\n\nВыберите метод выплаты:"
        builder = InlineKeyboardBuilder()
        builder.button(text="💳 Карта", callback_data="withdraw_method:Карта")
        builder.button(text="📱 СПБ", callback_data="withdraw_method:СПБ")
        builder.button(text="❌ Отменить", callback_data="cancel_withdraw")
        builder.adjust(2, 1)
        await message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")

    except ValueError:
        await message.answer("❌ Ошибка. Введите корректную сумму (например, 100.50).")

@dp.callback_query(F.data.startswith("withdraw_method:"))
async def withdraw_method_handler(callback: CallbackQuery, state: FSMContext):
    method = callback.data.split(":")[1]
    await state.update_data(withdraw_method=method)
    await state.set_state(WithdrawState.waiting_for_details)

    if method == "Карта":
        msg = "💳 Введите номер карты (16 цифр):"
    else:  # СПБ
        msg = "📱 Введите номер телефона в формате +7XXXXXXXXXX:"

    builder = InlineKeyboardBuilder()
    builder.button(text="❌ Отменить", callback_data="cancel_withdraw")
    await callback.message.delete()
    await callback.message.answer(msg, reply_markup=builder.as_markup())

@dp.message(WithdrawState.waiting_for_details)
async def handle_withdraw_details(message: Message, state: FSMContext):
    user_data = await state.get_data()
    amount = user_data.get("withdraw_amount")
    method = user_data.get("withdraw_method")

    if not amount or not method:
        await message.answer("Ошибка: данные устарели.", reply_markup=get_back_to_profile_kb())
        await state.clear()
        return

    details = message.text.strip()

    # Валидация (упрощенная)
    if method == "Карта" and (not details.isdigit() or len(details) != 16):
        await message.answer("❌ Неверный формат номера карты. Введите 16 цифр.")
        return
    elif method == "СПБ" and not (details.startswith('+7') and details[1:].isdigit() and len(details) == 12):
        await message.answer("❌ Неверный формат номера телефона. Введите в формате +7XXXXXXXXXX.")
        return

    await state.update_data(withdraw_details=details)

    # Расчет комиссии и финальной суммы
    fee = amount * 0.05  # 5% комиссия
    final_amount = amount - fee

    msg = f"""📋 <b>Заказ выплаты</b>
💰 Сумма для вывода: {amount:.2f} RUB
💳 Метод выплаты: {method}"""
    if details:
        msg += f"\n🔢 Реквизиты: {details}"
    msg += f"""
⚠️ Комиссия 5%: {fee:.2f} RUB
✅ Сумма к выплате: {final_amount:.2f} RUB

Подтвердите создание заявки:"""

    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Да, отправить заявку",
                   callback_data="confirm_withdraw:yes")
    builder.button(text="❌ Отменить", callback_data="cancel_withdraw")
    builder.adjust(1, 1)

    await message.answer(msg, reply_markup=builder.as_markup(), parse_mode="HTML")
