import aiosqlite
import time
from .config import DB_PATH
from .utils import generate_ref_code

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                balance REAL DEFAULT 0.0,
                deposit REAL DEFAULT 0.0,
                games INTEGER DEFAULT 0,
                withdraw REAL DEFAULT 0.0,
                status TEXT DEFAULT 'нет',
                reg_time INTEGER,
                ref_code TEXT UNIQUE,
                agreed_policy INTEGER DEFAULT 0
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS referrals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                referrer_id INTEGER NOT NULL,
                referred_id INTEGER NOT NULL UNIQUE,
                total_deposit REAL DEFAULT 0.0,
                FOREIGN KEY (referrer_id) REFERENCES users(user_id),
                FOREIGN KEY (referred_id) REFERENCES users(user_id)
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS promocodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                amount REAL NOT NULL,
                creator_id INTEGER NOT NULL,
                total_uses INTEGER NOT NULL,
                uses_left INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                FOREIGN KEY (creator_id) REFERENCES users(user_id)
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                creator_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                is_active INTEGER DEFAULT 1,
                created_at INTEGER NOT NULL,
                activated_by INTEGER,
                activated_at INTEGER,
                FOREIGN KEY (creator_id) REFERENCES users(user_id),
                FOREIGN KEY (activated_by) REFERENCES users(user_id)
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS withdraw_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                method TEXT NOT NULL,
                details TEXT,
                status TEXT DEFAULT 'pending',
                created_at INTEGER NOT NULL,
                processed_at INTEGER,
                processed_by INTEGER,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS dice_games (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game_id TEXT UNIQUE NOT NULL,
                creator_id INTEGER NOT NULL,
                bet REAL NOT NULL,
                max_players INTEGER NOT NULL,
                status TEXT DEFAULT 'waiting',
                created_at INTEGER NOT NULL,
                started_at INTEGER,
                winner_id INTEGER,
                FOREIGN KEY (creator_id) REFERENCES users(user_id),
                FOREIGN KEY (winner_id) REFERENCES users(user_id)
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS dice_players (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                dice_value INTEGER,
                turn_order INTEGER,
                FOREIGN KEY (game_id) REFERENCES dice_games(game_id),
                FOREIGN KEY (user_id) REFERENCES users(user_id),
                UNIQUE(game_id, user_id)
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS blackjack_games (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game_id TEXT UNIQUE NOT NULL,
                creator_id INTEGER NOT NULL,
                bet REAL NOT NULL,
                max_players INTEGER NOT NULL,
                status TEXT DEFAULT 'waiting',
                created_at INTEGER NOT NULL,
                started_at INTEGER,
                winner_id INTEGER,
                FOREIGN KEY (creator_id) REFERENCES users(user_id),
                FOREIGN KEY (winner_id) REFERENCES users(user_id)
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS blackjack_players (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                hand TEXT NOT NULL DEFAULT '[]',
                score INTEGER DEFAULT 0,
                is_standing BOOLEAN DEFAULT 0,
                turn_order INTEGER,
                last_turn_time INTEGER,
                FOREIGN KEY (game_id) REFERENCES blackjack_games(game_id),
                FOREIGN KEY (user_id) REFERENCES users(user_id),
                UNIQUE(game_id, user_id)
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS jackpot_games (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game_id TEXT UNIQUE NOT NULL,
                creator_id INTEGER NOT NULL,
                bet REAL NOT NULL,
                max_players INTEGER NOT NULL,
                status TEXT DEFAULT 'waiting',
                created_at INTEGER NOT NULL,
                winner_id INTEGER,
                FOREIGN KEY (creator_id) REFERENCES users(user_id),
                FOREIGN KEY (winner_id) REFERENCES users(user_id)
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS jackpot_players (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                turn_order INTEGER,
                FOREIGN KEY (game_id) REFERENCES jackpot_games(game_id),
                FOREIGN KEY (user_id) REFERENCES users(user_id),
                UNIQUE(game_id, user_id)
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS baraka_games (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game_id TEXT UNIQUE NOT NULL,
                creator_id INTEGER NOT NULL,
                bet REAL NOT NULL,
                max_players INTEGER NOT NULL,
                status TEXT DEFAULT 'waiting',
                created_at INTEGER NOT NULL,
                started_at INTEGER,
                winner_id INTEGER,
                FOREIGN KEY (creator_id) REFERENCES users(user_id),
                FOREIGN KEY (winner_id) REFERENCES users(user_id)
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS baraka_players (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                hand TEXT NOT NULL DEFAULT '[]',
                score INTEGER DEFAULT 0,
                is_standing BOOLEAN DEFAULT 0,
                turn_order INTEGER,
                last_turn_time INTEGER,
                FOREIGN KEY (game_id) REFERENCES baraka_games(game_id),
                FOREIGN KEY (user_id) REFERENCES users(user_id),
                UNIQUE(game_id, user_id)
            )
        """)

        await db.commit()

async def get_user(user_id: int) -> dict:
    """Получает данные пользователя из БД."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
                "SELECT user_id, username, balance, deposit, games, withdraw, status, reg_time, ref_code, agreed_policy FROM users WHERE user_id = ?",
                (user_id,)) as cursor:
            row = await cursor.fetchone()
            if row:
                return {
                    "user_id": row[0],
                    "username": row[1],
                    "balance": row[2],
                    "deposit": row[3],
                    "games": row[4],
                    "withdraw": row[5],
                    "status": row[6],
                    "reg_time": row[7],
                    "ref_code": row[8],
                    "agreed_policy": row[9]
                }
    return None

async def add_user(user_id: int, username: str, ref_code: str = None, balance: float = 0.0):
    """Добавляет нового пользователя в БД."""
    if not ref_code:
        ref_code = generate_ref_code()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO users (user_id, username, balance, reg_time, ref_code) VALUES (?, ?, ?, ?, ?)",
            (user_id, username, balance, int(time.time()), ref_code)
        )
        await db.commit()

async def get_setting(key: str, default: str = None) -> str:
    """Получает значение настройки из БД."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT value FROM settings WHERE key = ?", (key,)) as cursor:
            row = await cursor.fetchone()
            if row:
                return row[0]
    return default

async def set_setting(key: str, value: str):
    """Устанавливает значение настройки в БД."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))
        await db.commit()

async def run_dice_game(game_id: str):
    """Запускает игру Кости."""
    async with aiosqlite.connect(DB_PATH) as db:
        # Получаем данные игры
        async with db.execute("SELECT bet, creator_id FROM dice_games WHERE game_id = ?", (game_id,)) as cursor:
            game_row = await cursor.fetchone()
            if not game_row:
                print(f"[ERROR] Игра {game_id} не найдена при запуске.")
                return
        bet, creator_id = game_row

        # Получаем всех игроков
        async with db.execute("SELECT user_id FROM dice_players WHERE game_id = ?", (game_id,)) as cursor:
            players = await cursor.fetchall()

        if not players:
            print(f"[ERROR] Нет игроков в игре {game_id} при запуске.")
            return

        # Бросаем кости для каждого игрока
        results = []
        for (user_id,) in players:
            dice_value = random.randint(1, 6)
            results.append((user_id, dice_value))
            await db.execute("UPDATE dice_players SET dice_value = ? WHERE game_id = ? AND user_id = ?",
                             (dice_value, game_id, user_id))
        await db.commit()

        # Определяем победителя
        winner_id = max(results, key=lambda x: x[1])[0] if results else None

        # Рассчитываем выигрыш
        total_pot = bet * len(players)
        commission_percent = float(await get_setting("game_commission", "5"))
        commission = total_pot * (commission_percent / 100)
        prize = total_pot - commission

        # Формируем текст результатов
        results_text = "\n📊 <b>Результаты:</b>\n"
        for pid, value in results:
            try:
                user_chat = await bot.get_chat(pid)
                name = f"@{user_chat.username}" if user_chat.username else f"ID{pid}"
            except:
                name = f"ID{pid}"
            results_text += f"{name} ({pid}) — {value}\n"

        # Отправляем итог всем игрокам
        for pid, _ in results:
            try:
                if pid == winner_id:
                    msg = f"""🎉 Игра Dice {game_id} завершена!
Сумма выигрыша: {total_pot:.2f} RUB
{results_text}
🏆 Вы выиграли! На ваш баланс начислено {prize:.2f} RUB (комиссия {commission_percent}%)."""
                else:
                    msg = f"""🎲 Игра Dice {game_id} завершена!
{results_text}
🏆 Победитель: ID{winner_id}"""
                await bot.send_message(pid, msg)
            except:
                pass

        # Обновляем статус игры и победителя
        await db.execute("UPDATE dice_games SET status = 'finished', winner_id = ? WHERE game_id = ?", (winner_id, game_id))

        # Начисляем выигрыш победителю
        if winner_id:
            await db.execute("UPDATE users SET balance = balance + ?, games = games + 1 WHERE user_id = ?", (prize, winner_id))
        else:
            # Если нет победителя, можно начислить создателю или распределить иначе
            # Пока просто увеличиваем счетчик игр у всех
            user_ids = [p[0] for p in players]
            if user_ids:
                placeholders = ','.join('?' * len(user_ids))
                await db.execute(f"UPDATE users SET games = games + 1 WHERE user_id IN ({placeholders})", *user_ids)

        await db.commit()

        # Лог в админ-чат
        try:
            if winner_id:
                await bot.send_message(-1002534050538, f"""✅ Игра Кости завершена
ID: {game_id}
Победитель: ID{winner_id}
Приз: {prize:.2f} RUB
Банк: {total_pot:.2f} RUB""")
            else:
                await bot.send_message(-1002534050538, f"""✅ Игра Кости завершена
ID: {game_id}
🏁 Победителей нет
Банк: {total_pot:.2f} RUB""")
        except Exception:
            pass

async def run_jackpot_game(game_id: str):
    """Запускает игру Джекпот."""
    async with aiosqlite.connect(DB_PATH) as db:
        # Получаем данные игры
        async with db.execute("SELECT bet, creator_id FROM jackpot_games WHERE game_id = ?", (game_id,)) as cursor:
            game_row = await cursor.fetchone()
            if not game_row:
                print(f"[ERROR] Игра {game_id} не найдена при запуске.")
                return
        bet, creator_id = game_row

        # Получаем всех игроков
        async with db.execute("SELECT user_id FROM jackpot_players WHERE game_id = ?", (game_id,)) as cursor:
            players = await cursor.fetchall()

        if not players:
            print(f"[ERROR] Нет игроков в игре {game_id} при запуске.")
            return

        # Определяем победителя случайным образом
        winner_id = random.choice(players)[0] if players else None

        # Рассчитываем выигрыш
        total_pot = bet * len(players)
        commission_percent = float(await get_setting("game_commission", "5"))
        commission = total_pot * (commission_percent / 100)
        prize = total_pot - commission

        # Формируем текст результатов
        results_text = "\n📊 <b>Результаты:</b>\n"
        for (pid,) in players:
            try:
                user_chat = await bot.get_chat(pid)
                name = f"@{user_chat.username}" if user_chat.username else f"ID{pid}"
            except:
                name = f"ID{pid}"
            results_text += f"{name} ({pid})\n"

        # Отправляем итог всем игрокам
        for (pid,) in players:
            try:
                if pid == winner_id:
                    msg = f"""🎉 Игра Джекпот {game_id} завершена!
{results_text}
🏆 Вы выиграли! На ваш баланс начислено {prize:.2f} RUB (комиссия {commission_percent}%)."""
                else:
                    msg = f"""🎰 Игра Джекпот {game_id} завершена!
{results_text}
🏆 Победитель: ID{winner_id}"""
                await bot.send_message(pid, msg)
            except:
                pass

        # Обновляем статус игры и победителя
        await db.execute("UPDATE jackpot_games SET status = 'finished', winner_id = ? WHERE game_id = ?", (winner_id, game_id))

        # Начисляем выигрыш победителю
        if winner_id:
            await db.execute("UPDATE users SET balance = balance + ?, games = games + 1 WHERE user_id = ?", (prize, winner_id))
        else:
            # Если нет победителя, можно начислить создателю или распределить иначе
            # Пока просто увеличиваем счетчик игр у всех
            user_ids = [p[0] for p in players]
            if user_ids:
                placeholders = ','.join('?' * len(user_ids))
                await db.execute(f"UPDATE users SET games = games + 1 WHERE user_id IN ({placeholders})", *user_ids)

        await db.commit()

        # Лог в админ-чат
        try:
            if winner_id:
                await bot.send_message(-1002534050538, f"""✅ Игра Джекпот завершена
ID: {game_id}
Победитель: ID{winner_id}
Приз: {prize:.2f} RUB
Банк: {total_pot:.2f} RUB""")
            else:
                await bot.send_message(-1002534050538, f"""✅ Игра Джекпот завершена
ID: {game_id}
🏁 Победителей нет
Банк: {total_pot:.2f} RUB""")
        except Exception:
            pass
