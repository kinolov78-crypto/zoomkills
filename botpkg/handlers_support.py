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

@dp.message(lambda msg: msg.text == "📚 Информация")
async def info_handler(message: Message):
    info_text = """DEALER CASINO — это инновационный Телеграмм бот, который предлагает увлекательный опыт азартных игр прямо в вашем мессенджере. Пользователи могут наслаждаться различными играми, включая слоты, покер, рулетку и специальные акции. Этот бот разработан для легкости использования и быстрого доступа к любимым играм.

С помощью бота DEALER CASINO вы можете:
- Играть в игры 🎰
- Участвовать в раздачах 🎡
- Играть в карты ♠️
- Получать бонусы и акционные предложения 🎉
- Проверять свои выигрыши в режиме реального времени 🤑

Бот имеет интуитивно понятный интерфейс, который позволит вам легко находить и запускать игры. Также игроки могут общаться друг с другом в чате и обмениваться результатами."""

    builder = InlineKeyboardBuilder()
    builder.button(text="💬 Тех.Поддержка", callback_data="support_request")
    await message.answer(info_text, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "support_request")
async def support_request_handler(callback: CallbackQuery, state: FSMContext):
    await state.set_state(SupportState.waiting_for_name)
    await callback.message.delete()
    await callback.message.answer("Пожалуйста, введите ваше имя:")

@dp.message(SupportState.waiting_for_name)
async def process_name(message: Message, state: FSMContext):
    await state.update_data(name=message.text)
    await state.set_state(SupportState.waiting_for_question)
    user_id = message.from_user.id
    await message.answer(f"Ваш ID в DEALER CASINO: {user_id}\nПожалуйста, опишите ваш вопрос:")

@dp.message(SupportState.waiting_for_question)
async def process_question(message: Message, state: FSMContext, bot: Bot):
    user_data = await state.get_data()
    name = user_data['name']
    user_id = message.from_user.id
    question = message.text

    # Отправляем сообщение в чат поддержки (замените -1002534050538 на ID вашего чата поддержки)
    support_msg = f"""📬 <b>Новый запрос в поддержку</b>
    
👤 <b>Имя:</b> {name}
🆔 <b>ID пользователя:</b> {user_id}
💬 <b>Вопрос:</b> {question}"""

    try:
        # Предполагается, что у вас есть переменная support_chat_id с ID чата поддержки
        # Если нет, замените -1002534050538 на реальный ID
        support_chat_id = -1002534050538
        await bot.send_message(support_chat_id, support_msg, parse_mode="HTML")

        # Отправляем подтверждение пользователю
        await message.answer("Ваш запрос отправлен в службу поддержки. Мы свяжемся с вами в ближайшее время.")
    except Exception as e:
        await message.answer("Произошла ошибка при отправке запроса. Пожалуйста, попробуйте позже.")
        print(f"Ошибка при отправке запроса в поддержку: {e}")

    await state.clear()
