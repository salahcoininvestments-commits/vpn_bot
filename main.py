import asyncio
import logging
from aiogram import Bot, Dispatcher
from aiogram.fsmz.storage.memory import MemoryStorageФ # хаменить
from aiogram.types import ErrorEvent
from bot.config import config
from bot.db.session import init_db
from bot.middlewares.auth import AuthMiddleware
from bot.middlewares.throttling import ThrottlingMiddleware
from bot.handlers import start, trial, payment, admin
from bot.services.scheduler import setup_scheduler
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)
async def main() -> None:
    try:
        await init_db()
    except Exception:
        logger.exception("DB init failed, exiting")
        return
    bot = Bot(token=config.BOT_TOKEN.get_secret_value())
    dp = Dispatcher(storage=MemoryStorage())

    # --- Middlewares ---
    auth = AuthMiddleware()
    throttle = ThrottlingMiddleware()

    dp.message.outer_middleware(auth)
    dp.callback_query.outer_middleware(auth)

    dp.message.middleware(throttle)
    dp.callback_query.middleware(throttle)   # если хотите троттлить и кнопки

    # --- Routers ---
    dp.include_routers(
        start.router,
        trial.router,
        payment.router,
        admin.router,
    )

    # --- Global error handler ---
    @dp.error()
    async def on_error(event: ErrorEvent):
        logger.exception("Unhandled exception: %s", event.exception)

    # --- Scheduler ---
    scheduler = setup_scheduler(bot)

    @dp.startup()
    async def on_startup():
        scheduler.start()

    @dp.shutdown()
    async def on_shutdown():
        scheduler.shutdown(wait=False)

    try:
        await dp.start_polling(bot, drop_pending_updates=True)
    finally:
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())