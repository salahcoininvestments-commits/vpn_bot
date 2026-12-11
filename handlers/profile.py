import logging
from datetime import datetime, timezone
from html import escape

from aiogram import Router, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import User, Subscription
from bot.services.vpn import ThreeXUIService

logger = logging.getLogger(__name__)
router = Router()
vpn_service = ThreeXUIService()

PLAN_LABELS = {
    "trial": "Пробный период",
    "1_month": "1 месяц",
    "3_month": "3 месяца",
}


def _fmt_traffic(used_bytes: int, limit_bytes: int = 0) -> str:
    used_gb = used_bytes / (1024 ** 3)
    if limit_bytes:
        limit_gb = limit_bytes / (1024 ** 3)
        return f"{used_gb:.2f} / {limit_gb:.2f} GB"
    if used_gb >= 1:
        return f"{used_gb:.2f} GB"
    return f"{used_bytes / (1024 ** 2):.2f} MB"


async def _safe_edit(callback: CallbackQuery, text: str) -> None:
    if callback.message is None:
        return
    try:
        await callback.message.edit_text(text, parse_mode="HTML")
    except TelegramBadRequest:
        await callback.message.answer(text, parse_mode="HTML")


@router.callback_query(F.data == "profile")
async def show_profile(
    callback: CallbackQuery,
    db_user: User,
    db_session: AsyncSession,
):
    stmt = (
        select(Subscription)
        .where(
            Subscription.user_id == db_user.id,
            Subscription.is_active.is_(True),
        )
        .order_by(Subscription.end_date.desc())
        .limit(1)
    )
    sub = (await db_session.execute(stmt)).scalars().first()

    if sub is None:
        await _safe_edit(
            callback,
            f"👤 <b>Профиль</b>\n\n"
            f"ID: <code>{db_user.telegram_id}</code>\n"
            f"Статус: у вас нет активной подписки ❌",
        )
        await callback.answer()
        return

    now = datetime.now(timezone.utc)
    is_active = sub.end_date > now

    if is_active:
        days_left = (sub.end_date - now).days
        status_str = f"Активна ✅ (осталось {days_left} дн.)"
    else:
        status_str = "Истекла ❌"

    traffic_str = "нет данных"
    if sub.vpn_user_id:
        try:
            usage = await vpn_service.get_user_usage(sub.vpn_user_id) or {}
            used = int(usage.get("up", 0)) + int(usage.get("down", 0))
            limit = int(usage.get("total", 0))
            traffic_str = _fmt_traffic(used, limit)
        except Exception:
            logger.exception("get_user_usage failed for sub=%s", sub.id)

    plan_label = PLAN_LABELS.get(sub.plan, sub.plan)

    text = (
        f"👤 <b>Профиль</b>\n\n"
        f"ID: <code>{db_user.telegram_id}</code>\n"
        f"Тариф: {escape(plan_label)}\n"
        f"Статус: {status_str}\n"
        f"Истекает: <code>{sub.end_date.strftime('%Y-%m-%d %H:%M')}</code> UTC\n"
        f"Трафик: <code>{traffic_str}</code>"
    )

    await _safe_edit(callback, text)
    await callback.answer()