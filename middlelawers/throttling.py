import time
from typing import Any, Awaitable, Callable, Dict
from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Message


class ThrottlingMiddleware(BaseMiddleware):
    def __init__(self, limit: float = 0.5, cleanup_interval: float = 300.0):
        self.limit = limit
        self.cleanup_interval = cleanup_interval
        self.user_timestamps: Dict[int, float] = {}
        self._last_cleanup = time.monotonic()
        # Запоминаем, кому уже отправили предупреждение, чтобы не спамить ответом
        self._notified: Dict[int, float] = {}

    def _cleanup(self, now: float) -> None:
        if now - self._last_cleanup < self.cleanup_interval:
            return
        threshold = now - self.cleanup_interval
        self.user_timestamps = {
            uid: ts for uid, ts in self.user_timestamps.items() if ts > threshold
        }
        self._notified = {
            uid: ts for uid, ts in self._notified.items() if ts > threshold
        }
        self._last_cleanup = now

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        if isinstance(event, Message) and event.from_user:
            user_id = event.from_user.id
            now = time.monotonic()

            self._cleanup(now)

            last_time = self.user_timestamps.get(user_id, 0.0)
            if now - last_time < self.limit:
                # Отправляем предупреждение не чаще, чем раз в limit секунд
                last_warn = self._notified.get(user_id, 0.0)
                if now - last_warn >= self.limit:
                    self._notified[user_id] = now
                    await event.answer("⚠️ Не спамьте! Подождите немного.")
                return None

            self.user_timestamps[user_id] = now
            self._notified.pop(user_id, None)

        return await handler(event, data)