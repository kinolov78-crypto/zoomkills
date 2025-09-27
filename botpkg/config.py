# Config
import logging
# Настройка логирования
logging.basicConfig(level=logging.INFO,
                    format='[%(asctime)s] %(levelname)s:%(name)s: %(message)s')
logger = logging.getLogger('bot')

# Токен бота (ЗАМЕНИ НА СВОЙ!)
BOT_TOKEN = "8272534352:AAEt9yuFFg7Yimxnaktt4qejzWUEBN50cZg"

# Администраторы (можно несколько)
ADMIN_IDS = {7471568341}

DB_PATH = 'users.db'
