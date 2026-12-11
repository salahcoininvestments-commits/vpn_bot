import logging
from datetime import datetime, timedelta, timezone
from html import escape

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import User, Subscription
from bot.services.vpn import ThreeXUIService
from bot.keyboards.inline import get_main_keyboard

logger = logging.getLogger(__name__)
router = Router()
vpn_service = ThreeXUIService()

TRIAL_DAYS = 3


@router.callback_query(F.data == "trial")
async def process_trial(
    callback: CallbackQuery,
    state: FSMContext,
    db_user: User,
    db_session: AsyncSession,
):
    if callback.message is None or callback.from_user is None:
        await callback.answer()
        return

    if db_user.trial_used:
        await callback.answer("❌ Вы уже использовали пробный период!", show_alert=True)
        return

    await state.clear()

    # 1. Создаём ключ во внешнем сервисе
    try:
        vpn_id, link = await vpn_service.create_user(db_user.telegram_id, days=TRIAL_DAYS)
    except Exception:
        logger.exception("3x-ui create_user failed for %s", db_user.telegram_id)
        await callback.answer("⚠️ Сервис временно недоступен, попробуйте позже.", show_alert=True)
        return

    # 2. Пишем в БД, при ошибке — откатываем ключ
    sub = Subscription(
        user_id=db_user.id,
        plan="trial",
        end_date=datetime.now(timezone.utc) + timedelta(days=TRIAL_DAYS),
        vpn_user_id=vpn_id,
    )
    db_user.trial_used = True
    db_session.add(sub)

    try:
        await db_session.commit()
    except Exception:
        await db_session.rollback()
        logger.exception("DB commit failed for trial user %s", db_user.telegram_id)
        try:
            await vpn_service.delete_user(vpn_id)
        except Exception:
            logger.exception("Failed to rollback VPN user %s", vpn_id)
        await callback.answer("⚠️ Ошибка, попробуйте позже.", show_alert=True)
        return

    # 3. Отвечаем юзеру
    await callback.message.answer(
        f"🎉 Пробный период на {TRIAL_DAYS} дня активирован!\n\n"
        f"Ссылка для подключения:\n<code>{escape(link)}</code>",
        parse_mode="HTML",
    )
    await callback.answer()