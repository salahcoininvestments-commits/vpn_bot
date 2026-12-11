from typing import Optional
from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


# ---------- Фабрики callback_data ----------

class MenuCB(CallbackData, prefix="menu"):
    action: str  # "trial" | "buy" | "profile" | "back_main"


class AdminCB(CallbackData, prefix="admin"):
    action: str  # "stats" | "broadcast" | "users" | "back"


class PaymentCB(CallbackData, prefix="pay"):
    action: str           # "confirm" | "reject" | "reject_reason"
    request_id: int
    reason: Optional[str] = None


# ---------- Клавиатуры ----------

def get_main_keyboard(
    is_admin: bool = False,
    trial_available: bool = True,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    if trial_available:
        rows.append([
            InlineKeyboardButton(
                text="🚀 Бесплатный тест (3 дня)",
                callback_data=MenuCB(action="trial").pack(),
            )
        ])

    rows.append([
        InlineKeyboardButton(
            text="💳 Купить / Продлить",
            callback_data=MenuCB(action="buy").pack(),
        )
    ])
    rows.append([
        InlineKeyboardButton(
            text="👤 Профиль",
            callback_data=MenuCB(action="profile").pack(),
        )
    ])

    if is_admin:
        rows.append([
            InlineKeyboardButton(
                text="⚙️ Админ-панель",
                callback_data=MenuCB(action="admin_panel").pack(),
            )
        ])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def get_admin_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="📊 Статистика",
            callback_data=AdminCB(action="stats").pack(),
        )],
        [InlineKeyboardButton(
            text="📢 Рассылка",
            callback_data=AdminCB(action="broadcast").pack(),
        )],
        [InlineKeyboardButton(
            text="👥 Управление юзерами",
            callback_data=AdminCB(action="users").pack(),
        )],
        [InlineKeyboardButton(
            text="⬅️ В главное меню",
            callback_data=AdminCB(action="back").pack(),
        )],
    ])


def get_payment_admin_kb(request_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="✅ Подтвердить",
                callback_data=PaymentCB(action="confirm", request_id=request_id).pack(),
            ),
            InlineKeyboardButton(
                text="❌ Отклонить",
                callback_data=PaymentCB(action="reject", request_id=request_id).pack(),
            ),
        ],
    ])


def get_reject_reason_kb(request_id: int) -> InlineKeyboardMarkup:
    """Кнопки причин отказа — юзеру потом уйдёт уведомление."""
    reasons = [
        ("Не видно сумму", "no_amount"),
        ("Чек нечитаемый", "unreadable"),
        ("Не тот получатель", "wrong_recipient"),
    ]
    rows = [
        [InlineKeyboardButton(
            text=text,
            callback_data=PaymentCB(
                action="reject_reason",
                request_id=request_id,
                reason=code,
            ).pack(),
        )]
        for text, code in reasons
    ]
    rows.append([InlineKeyboardButton(
        text="⬅️ Назад",
        callback_data=PaymentCB(action="back", request_id=request_id).pack(),
    )])
    return InlineKeyboardMarkup(inline_keyboard=rows)