# Utils
from .config import DB_PATH
import asyncio
import logging
import random
import string
import time
from datetime import datetime
import json
from .config import ADMIN_IDS
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, FSInputFile
from aiogram.utils.keyboard import InlineKeyboardBuilder
import aiosqlite
from aiogram import Bot


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def generate_ref_code(length=7):
    chars = string.ascii_letters + string.digits
    return ''.join(random.choice(chars) for _ in range(length))


def generate_check_code():
    chars = string.ascii_letters + string.digits
    return "SI" + ''.join(random.choice(chars) for _ in range(6))


def generate_game_id():
    chars = string.ascii_letters + string.digits
    return "#" + ''.join(random.choice(chars) for _ in range(16))


def calculate_score(hand: list) -> int:
    """Рассчитывает сумму очков в руке. Туз всегда считается как 11."""
    score = 0
    for card in hand:
        # Извлекаем значение карты, убирая масть
        # Масти могут быть разной длины, поэтому ищем первое вхождение масти
        value = card
        for suit in SUITS:
            if suit in card:
                value = card.replace(suit, '')
                break
        score += DECK[value]
    return score


def deal_card() -> str:
    """Выдает случайную карту в формате 'ЗначениеМасть', например 'A♠️'."""
    value = random.choice(list(DECK.keys()))
    suit = random.choice(SUITS)
    return f"{value}{suit}"


def hand_to_str(hand: list) -> str:
    """Преобразует список карт в строку для отображения."""
    return ' '.join(hand)


def get_reg_days(reg_time: int) -> int:
    """Возвращает количество дней с момента регистрации."""
    if reg_time == 0:
        return 0
    return (int(time.time()) - reg_time) // 86400


# --- Standardized betting helpers ---


async def can_place_bet(user_id: int, amount: float, *, min_bet: float = 1.0, max_bet: float = 1000000.0) -> tuple[bool, str]:
    if amount is None:
        return False, "Сумма не указана."
    if amount <= 0:
        return False, "Ставка должна быть больше 0."
    if amount < min_bet:
        return False, f"Минимальная ставка: {min_bet:.2f} RUB."
    if amount > max_bet:
        return False, f"Максимальная ставка: {max_bet:.2f} RUB."
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
        if not row:
            return False, "Пользователь не найден."
        balance = float(row[0] or 0)
        if balance < amount:
            return False, f"Недостаточно средств. Баланс: {balance:.2f} RUB."
    return True, ""


async def place_bet(user_id: int, amount: float) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET balance = balance - ?, games = games + 1 WHERE user_id = ?", (amount, user_id))
        await db.commit()


async def pay_win(user_id: int, amount: float) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id))
        await db.commit()


async def record_game(user_id: int, game: str, bet: float, win: float, result: str = "") -> None:
    # Заглушка: если есть таблица games_log, можно писать туда; если нет — можно не делать ничего.
    try:
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("""CREATE TABLE IF NOT EXISTS games_log(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                game TEXT,
                bet REAL,
                win REAL,
                result TEXT,
                ts INTEGER
            )""")
            await db.execute(
                "INSERT INTO games_log (user_id, game, bet, win, result, ts) VALUES (?, ?, ?, ?, ?, strftime('%s','now'))",
                (user_id, game, bet, win, result)
            )
            await db.commit()
    except Exception:
        pass
