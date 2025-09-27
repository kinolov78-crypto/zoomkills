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

@dp.callback_query(F.data == "active_promo")
async def promo_handler(callback: CallbackQuery, state: FSMContext):
    await state.set_state(PromoState.waiting_for_code)
    await callback.message.delete()
    msg = "🎁 Введите промокод:"
    builder = InlineKeyboardBuilder()
    builder.button(text="🔙 Отменить", callback_data="back_to_profile")
    await callback.message.answer(msg, reply_markup=builder.as_markup())

@dp.message(PromoState.waiting_for_code)
async def handle_promo_code(message: Message, state: FSMContext):
    code = message.text.strip()
    user_id = message.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
                "SELECT id, amount, creator_id, uses_left FROM promocodes WHERE code = ? AND uses_left > 0",
                (code,)) as cursor:
            row = await cursor.fetchone()
            if not row:
                await message.answer("❌ Промокод не найден или лимит активаций исчерпан.")
                return

        promo_id, amount, creator_id, uses_left = row

        await db.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id))
        await db.execute("UPDATE promocodes SET uses_left = ? WHERE id = ?", (uses_left - 1, promo_id))
        await db.commit()

    # Уведомляем создателя
    try:
        await bot.send_message(creator_id,
                               f"🎁 Ваш промокод {code} на {amount:.2f} RUB был активирован пользователем "
                               f"<a href='tg://user?id={user_id}'>{message.from_user.full_name}</a>",
                               parse_mode="HTML")
    except:
        pass

    await message.answer(f"🎉 Промокод активирован! На ваш баланс зачислено {amount:.2f} RUB.")
    await state.clear()
