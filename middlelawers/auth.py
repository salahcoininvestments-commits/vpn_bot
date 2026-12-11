import time
from typing import Any, Awaitable, Callable, Dict, Optional

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, User as TgUser
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from bot.db.session import AsyncSessionLocal
from bot.db.models import User


class AuthMiddleware(BaseMiddleware):
    def __init__(self, cache_ttl: float = 30.0, auto_register: bool = True):
        self.cache_ttl = cache_ttl
        self.auto_register = auto_register
        # user_id -> (db_user_snapshot, expires_at)
        self._cache: Dict[int, tuple[Optional[User], float]] = {}

    def _get_cached(self, user_id: int) -> Optional[User]:
        entry = self._cache.get(user_id)
        if not entry:
            return None
        db_user, expires = entry
        if time.monotonic() > expires:
            self._cache.pop(user_id, None)
            return None
        return db_user

    def _set_cached(self, user_id: int, db_user: Optional[User]) -> None:
        self._cache[user_id] = (db_user, time.monotonic() + self.cache_ttl)

    def invalidate(self, user_id: int) -> None:
        """Вызывать вручную после изменения/бана пользователя."""
        self._cache.pop(user_id, None)

    async def _get_or_create(self, session, event_user: TgUser) -> Optional[User]:
        result = await session.execute(
            select(User).where(User.telegram_id == event_user.id)
        )
        db_user = result.scalar_one_or_none()

        if db_user is None and self.auto_register:
            db_user = User(
                telegram_id=event_user.id,
                username=event_user.username,
                first_name=event_user.first_name,
            )
            session.add(db_user)
            try:
                await session.flush()
            except IntegrityError:
                # Гонка: кто-то уже создал — читаем ещё раз
                await session.rollback()
                result = await session.execute(
                    select(User).where(User.telegram_id == event_user.id)
                )
                db_user = result.scalar_one_or_none()

        return db_user

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        event_user: Optional[TgUser] = data.get("event_from_user")
        if not event_user:
            return await handler(event, data)

        db_user = self._get_cached(event_user.id)

        if db_user is None:
            async with AsyncSessionLocal() as session:
                db_user = await self._get_or_create(session, event_user)
                await session.commit()
                self._set_cached(event_user.id, db_user)

        if db_user and db_user.is_blocked:
            # При желании — лог/метрика
            return None

        # Сессию отдаём хендлеру отдельно — она живёт ровно на время его работы
        async with AsyncSessionLocal() as session:
            data["db_user"] = db_user
            data["db_session"] = session
            data["auth_middleware"] = self  # для invalidate()
            result = await handler(event, data)
            await session.commit()
            return result