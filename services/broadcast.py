import asyncio
import logging
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Optional

from aiogram import Bot
from aiogram.exceptions import (
    TelegramForbiddenError,
    TelegramRetryAfter,
    TelegramBadRequest,
)
from aiogram.types import Message
from sqlalchemy import func, select, update

from bot.db.session import AsyncSessionLocal
from bot.db.models import User

logger = logging.getLogger(__name__)

# ---------- Настройки ----------
BATCH_SIZE = 500
DELAY = 0.05
MAX_RETRIES_ON_FLOOD = 3

ProgressCallback = Callable[[int, int], Awaitable[None]]


@dataclass
class BroadcastResult:
    success: int = 0
    failed: int = 0
    blocked: int = 0
    retried: int = 0
    blocked_ids: list[int] = field(default_factory=list)


# ---------- Ядро ----------
async def send_broadcast(
    bot: Bot,
    text: str,
    *,
    parse_mode: Optional[str] = "HTML",
    progress_cb: Optional[ProgressCallback] = None,
) -> BroadcastResult:
    """Отправляет сообщение всем незаблокированным юзерам."""
    res = BroadcastResult()

    async with AsyncSessionLocal() as session:
        total = await session.scalar(
            select(func.count()).select_from(User).where(User.is_blocked.is_(False))
        ) or 0

    last_id = 0
    while True:
        async with AsyncSessionLocal() as session:
            rows = (await session.execute(
                select(User.id, User.telegram_id)
                .where(
                    User.is_blocked.is_(False),
                    User.id > last_id,
                )
                .order_by(User.id)
                .limit(BATCH_SIZE)
            )).all()

        if not rows:
            break

        for _, tg_id in rows:
            await _send_one(bot, tg_id, text, parse_mode, res)
            if progress_cb and (res.success + res.failed) % 50 == 0:
                await progress_cb(res.success + res.failed, total)
            await asyncio.sleep(DELAY)

        last_id = rows[-1][0]

        if res.blocked_ids:
            await _mark_blocked(res.blocked_ids)
            res.blocked_ids.clear()

    if res.blocked_ids:
        await _mark_blocked(res.blocked_ids)
        res.blocked_ids.clear()

    if progress_cb:
        await progress_cb(res.success + res.failed, total)

    logger.info(
        "Broadcast finished: ok=%d failed=%d blocked=%d retried=%d total=%d",
        res.success, res.failed, res.blocked, res.retried, total,
    )
    return res


async def _send_one(
    bot: Bot,
    tg_id: int,
    text: str,
    parse_mode: Optional[str],
    res: BroadcastResult,
) -> None:
    for _ in range(MAX_RETRIES_ON_FLOOD):
        try:
            await bot.send_message(
                chat_id=tg_id,
                text=text,
                parse_mode=parse_mode,
                request_timeout=10,
            )
            res.success += 1
            return
        except TelegramRetryAfter as e:
            res.retried += 1
            wait = e.retry_after + 1
            logger.warning("Flood control: sleeping %ss", wait)
            await asyncio.sleep(wait)
            continue
        except TelegramForbiddenError:
            res.blocked += 1
            res.blocked_ids.append(tg_id)
            return
        except TelegramBadRequest as e:
            res.failed += 1
            logger.warning("Bad request for %s: %s", tg_id, e)
            return
        except Exception:
            res.failed += 1
            logger.exception("Unexpected error sending to %s", tg_id)
            return

    res.failed += 1


async def _mark_blocked(tg_ids: list[int]) -> None:
    if not tg_ids:
        return
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(
                update(User)
                .where(User.telegram_id.in_(tg_ids))
                .values(is_blocked=True)
            )
            await session.commit()
    except Exception:
        logger.exception("Failed to mark %d users as blocked", len(tg_ids))


# ---------- Хелпер для вызова из хендлера ----------
async def run_broadcast(
    bot: Bot,
    text: str,
    status_message: Message,
    *,
    parse_mode: Optional[str] = "HTML",
) -> BroadcastResult:
    """
    Обёртка: сама обновляет status_message прогрессом,
    а в конце пишет итоговую статистику.
    """
    async def on_progress(done: int, total: int) -> None:
        if total == 0:
            return
        # не дёргаем Telegram слишком часто
        if done % 200 != 0 and done != total:
            return
        try:
            await status_message.edit_text(f"📤 Отправлено: {done}/{total}")
        except TelegramBadRequest:
            pass

    result = await send_broadcast(
        bot, text,
        parse_mode=parse_mode,
        progress_cb=on_progress,
    )

    try:
        await status_message.edit_text(
            f"✅ Рассылка завершена\n\n"
            f"Доставлено: {result.success}\n"
            f"Заблокировали бота: {result.blocked}\n"
            f"Ошибок: {result.failed}\n"
            f"Ретраев (flood): {result.retried}"
        )
    except TelegramBadRequest:
        pass

    return result