# States
from aiogram.fsm.state import State, StatesGroup

class DiceGameState(StatesGroup):
    waiting_for_bet = State()  # Ожидание ввода ставки
    waiting_for_players = State()  # Ожидание выбора количества игроков
    waiting_for_check_amount = State()  # Ожидание суммы для чека

class BlackjackGameState(StatesGroup):
    waiting_for_bet = State()  # Ожидание ввода ставки
    waiting_for_players = State()  # Ожидание выбора количества игроков

class JackpotGameState(StatesGroup):
    waiting_for_bet = State()  # Ожидание ввода ставки

class WithdrawState(StatesGroup):
    waiting_for_amount = State()  # Ожидание ввода суммы
    waiting_for_method = State()  # Ожидание выбора метода
    waiting_for_details = State()  # Ожидание реквизитов

class PromoState(StatesGroup):
    waiting_for_code = State()  # Ожидание ввода промокода

class AdminState(StatesGroup):
    waiting_for_user_id = State()  # Ожидание ID пользователя для выдачи баланса
    waiting_for_promocode_data = State()  # Ожидание данных для создания промокода
    waiting_for_broadcast_text = State()  # Ожидание текста рассылки
    waiting_for_broadcast_photo = State()  # Ожидание фото для рассылки
    waiting_for_promo_delete_code = State()  # Ожидание кода промокода для удаления
    waiting_for_setting_key = State()  # Ожидание ключа настройки
    waiting_for_setting_value = State()  # Ожидание значения настройки

class SupportState(StatesGroup):
    waiting_for_name = State()
    waiting_for_question = State()

class BarakaGameState(StatesGroup):
    waiting_for_bet = State()
