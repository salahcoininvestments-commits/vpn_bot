import logging
import time
from decimal import Decimal, InvalidOperation
from html import escape
from aiogram import Router, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    Message, CallbackQuery,
    InlineKeyboardMarkup, InlineKeyboardButton,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from bot.states import PaymentStates
from bot.db.models import User, PaymentRequest, PaymentStatus
from bot.keyboards.inline import get_payment_admin_kb
from bot.config import config
logger = logging.getLogger(__name__)
router = Router()
PAYMENT_TTL = 3600  # секунд
def _plans_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="1 Month — 300 ₽", callback_data="pay_plan:1_month:300")],
        [InlineKeyboardButton(text="3 Months — 800 ₽", callback_data="pay_plan:3_month:800")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_payment")],
    ])
@router.callback_query(F.data == "buy")
async def buy_start(callback: CallbackQuery, state: FSMContext):
    if callback.message is None:
        await callback.answer()
        return
    try:
        await callback.message.edit_text("Выберите тариф:", reply_markup=_plans_kb())
    except TelegramBadRequest:
        await callback.message.answer("Выберите тариф:", reply_markup=_plans_kb())
    await callback.answer()


@router.callback_query(F.data.startswith("pay_plan:"))
async def process_plan_selection(callback: CallbackQuery, state: FSMContext):
    if callback.message is None:
        await callback.answer()
        return

    try:
        _, plan, amount_str = callback.data.split(":")
        amount = Decimal(amount_str)
    except (ValueError, InvalidOperation):
        await callback.answer("Некорректный тариф", show_alert=True)
        return

    await state.update_data(plan=plan, amount=str(amount), created_at=time.time())
    await state.set_state(PaymentStates.waiting_for_screenshot)

    await callback.message.answer(
        f"Для оплаты переведите <b>{amount} RUB</b> на карту:\n"
        f"<code>{escape(config.CARD_NUMBER)}</code>\n\n"
        "После оплаты <b>отправьте скриншот чека</b> в ответе на это сообщение.",
        parse_mode="HTML",
    )
    await callback.answer()
@router.callback_query(F.data == "cancel_payment")
async def cancel_payment(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    if callback.message:
        await callback.message.edit_text("❌ Оплата отменена.")
    await callback.answer()
@router.message(PaymentStates.waiting_for_screenshot, F.photo)
async def process_screenshot(
    message: Message,
    state: FSMContext,
    db_user: User,
    db_session: AsyncSession,
):
    if message.from_user is None:
        return

    data = await state.get_data()
    if "amount" not in data or "plan" not in data:
        await state.clear()
        await message.answer("Сессия оплаты истекла, начните заново: /start")
        return

    if time.time() - data.get("created_at", 0) > PAYMENT_TTL:
        await state.clear()
        await message.answer("Время ожидания истекло, начните оплату заново: /start")
        return

    # Дедупликация
    existing = await db_session.scalar(
        select(PaymentRequest).where(
            PaymentRequest.user_id == db_user.id,
            PaymentRequest.status == PaymentStatus.PENDING,
        )
    )
    if existing:
        await message.answer("⏳ У вас уже есть заявка на проверке. Дождитесь ответа администратора.")
        return

    photo_file_id = message.photo[-1].file_id
    pay_req = PaymentRequest(
        user_id=db_user.id,
        amount=Decimal(data["amount"]),
        screenshot_file_id=photo_file_id,
        status=PaymentStatus.PENDING,
    )
    db_session.add(pay_req)

    try:
        await db_session.commit()
    except Exception:
        await db_session.rollback()
        logger.exception("Failed to save PaymentRequest for user %s", db_user.id)
        await message.answer("⚠️ Не удалось сохранить заявку, попробуйте ещё раз.")
        return

    await state.clear()
    await message.answer("✅ Чек отправлен на проверку. Ожидайте подтверждения.")

    username = message.from_user.username or message.from_user.full_name
    caption = (
        f"💳 Новый платёж\n"
        f"От: @{username} (<code>{message.from_user.id}</code>)\n"
        f"Сумма: <b>{pay_req.amount} RUB</b>\n"
        f"Заявка: #{pay_req.id}"
    )

    for admin_id in config.ADMIN_IDS:
        try:
            await message.bot.send_photo(
                chat_id=admin_id,
                photo=photo_file_id,
                caption=caption,
                parse_mode="HTML",
                reply_markup=get_payment_admin_kb(pay_req.id),
            )
        except Exception:
            logger.exception("Failed to notify admin %s", admin_id)