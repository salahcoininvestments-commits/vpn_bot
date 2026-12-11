import logging
from datetime import datetime, timedelta, timezone
from html import escape
from aiogram import Router, F
from aiogram.types import CallbackQuery
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from bot.db.models import (
    PaymentRequest, PaymentStatus, Subscription, User,
)
from bot.services.vpn import ThreeXUIService
logger = logging.getLogger(__name__)
router = Router()
vpn_service = ThreeXUIService()

PLAN_DAYS = {
    "1_month": 30,
    "3_month": 90,
}
@router.callback_query(F.data.startswith("confirm_pay:"))
async def confirm_payment(
    callback: CallbackQuery,
    db_user: User,           # из AuthMiddleware
    db_session: AsyncSession,
):
    if not db_user.is_admin:
        await callback.answer("Нет доступа", show_alert=True)
        return

    try:
        req_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный запрос", show_alert=True)
        return

    # 1. Атомарно переводим PENDING → PROCESSING (защита от гонок)
    result = await db_session.execute(
        update(PaymentRequest)
        .where(
            PaymentRequest.id == req_id,
            PaymentRequest.status == PaymentStatus.PENDING,
        )
        .values(status=PaymentStatus.PROCESSING)
        .returning(PaymentRequest)
    )
    req = result.scalar_one_or_none()
    await db_session.commit()

    if req is None:
        await callback.answer("Платёж уже обработан или не найден.", show_alert=True)
        return

    # 2. Тянем юзера
    user = await db_session.get(User, req.user_id)
    if user is None:
        req.status = PaymentStatus.FAILED
        await db_session.commit()
        await callback.answer("Пользователь не найден", show_alert=True)
        return

    days = PLAN_DAYS.get(req.plan, 30)

    # 3. Создаём ключ во внешнем сервисе
    try:
        vpn_id, link = await vpn_service.create_user(user.telegram_id, days=days)
    except Exception:
        logger.exception("3x-ui create_user failed for req=%s", req_id)
        req.status = PaymentStatus.PENDING  # откатываем, чтобы админ мог повторить
        await db_session.commit()
        await callback.answer("VPN-сервис недоступен, попробуйте позже.", show_alert=True)
        return

    # 4. Пишем подписку
    sub = Subscription(
        user_id=user.id,
        plan=req.plan,
        end_date=datetime.now(timezone.utc) + timedelta(days=days),
        vpn_user_id=vpn_id,
    )
    db_session.add(sub)
    req.status = PaymentStatus.CONFIRMED

    try:
        await db_session.commit()
    except Exception:
        await db_session.rollback()
        logger.exception("DB commit failed for req=%s", req_id)
        # ключ уже создан — пытаемся откатить
        try:
            await vpn_service.delete_user(vpn_id)
        except Exception:
            logger.exception("Failed to rollback VPN user %s", vpn_id)
        req.status = PaymentStatus.PENDING
        await db_session.commit()
        await callback.answer("Ошибка сохранения, попробуйте позже.", show_alert=True)
        return

    # 5. Уведомляем юзера
    try:
        await callback.bot.send_message(
            chat_id=user.telegram_id,
            text=(
                f"✅ Ваш платёж подтверждён! Доступ выдан на {days} дней.\n\n"
                f"Ссылка для подключения:\n<code>{escape(link)}</code>"
            ),
            parse_mode="HTML",
        )
    except Exception:
        logger.exception("Failed to notify user %s", user.telegram_id)

    # 6. Обновляем сообщение админа
    if callback.message and callback.message.caption:
        new_caption = callback.message.caption + "\n\n✅ ПОДТВЕРЖДЕНО"
        try:
            await callback.message.edit_caption(caption=new_caption)
        except Exception:
            logger.exception("Failed to edit caption for req=%s", req_id)

    await callback.answer("Подтверждено")