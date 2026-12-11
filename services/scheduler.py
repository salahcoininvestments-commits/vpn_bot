import asyncio
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramBadRequest
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select, update
from sqlalchemy.orm import selectinload

from bot.db.session import AsyncSessionLocal
from bot.db.models import Subscription, User

logger = logging.getLogger(__name__)

NOTIFY_BEFORE_DAYS = 3
MSK = ZoneInfo("Europe/Moscow")


def _format_days_left(delta: timedelta) -> str:
    if delta.days >= 1:
        return f"{delta.days} дн."
    hours = max(1, int(delta.total_seconds() // 3600))
    return f"{hours} ч."


async def check_subscriptions_job(bot: Bot) -> None:
    now = datetime.now(timezone.utc)
    threshold = now + timedelta(days=NOTIFY_BEFORE_DAYS)

    async with AsyncSessionLocal() as session:
        stmt = (
            select(Subscription)
            .options(selectinload(Subscription.user))
            .join(User, User.id == Subscription.user_id)
            .where(
                Subscription.is_active.is_(True),
                Subscription.notified_at.is_(None),
                Subscription.end_date > now,
                Subscription.end_date <= threshold,
            )
        )
        result = await session.execute(stmt)
        subs = result.scalars().all()

        sent = 0
        for sub in subs:
            if sub.user is None:
                sub.notified_at = now
                continue

            days_left = _format_days_left(sub.end_date - now)
            try:
                await bot.send_message(
                    chat_id=sub.user.telegram_id,
                    text=(
                        f"⚠️ Ваша VPN-подписка истекает через {days_left}\n"
                        f"Продлите доступ, чтобы не потерять соединение."
                    ),
                )
                sub.notified_at = now
                sent += 1
            except TelegramForbiddenError:
                sub.notified_at = now  # не долбить каждый день
                logger.info("User %s blocked bot", sub.user_id)
            except TelegramBadRequest as e:
                logger.warning("Bad request for sub %s: %s", sub.id, e)
                sub.notified_at = now
            except Exception:
                logger.exception("Failed to notify sub %s", sub.id)
            finally:
                await asyncio.sleep(0.05)  # ~20 msg/sec

        await session.commit()
        logger.info("Subscription notify job: sent %d/%d", sent, len(subs))


async def deactivate_expired_job() -> None:
    now = datetime.now(timezone.utc)
    async with AsyncSessionLocal() as session:
        await session.execute(
            update(Subscription)
            .where(
                Subscription.is_active.is_(True),
                Subscription.end_date <= now,
            )
            .values(is_active=False)
        )
        await session.commit()


def setup_scheduler(bot: Bot) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=MSK)
    scheduler.add_job(
        check_subscriptions_job, "cron",
        hour=12, minute=0,
        args=[bot],
        misfire_grace_time=3600,
        coalesce=True,
        max_instances=1,
    )
    scheduler.add_job(
        deactivate_expired_job, "cron",
        hour=0, minute=5,
        misfire_grace_time=3600,
        coalesce=True,
        max_instances=1,
    )
    return scheduler

