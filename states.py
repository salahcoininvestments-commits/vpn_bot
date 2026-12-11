from aiogram.fsm.state import State, StatesGroup


class PaymentStates(StatesGroup):
    waiting_for_amount = State()
    waiting_for_screenshot = State()
    confirming = State()
    waiting_for_reject_reason = State()


class BroadcastStates(StatesGroup):
    waiting_for_message = State()
    waiting_for_buttons = State()
    confirming = State()
    editing = State()