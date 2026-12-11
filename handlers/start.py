from aiogram import Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import User
from bot.keyboards.inline import get_main_keyboard
from bot.config import config

router = Router()


@router.message(Command("start"))
async def cmd_start(
    message: Message,
    state: FSMContext,
    db_user: User,
    db_session: AsyncSession,
):
    if not message.from_user:
        return

    # Сбрасываем возможное «зависшее» состояние
    await state.clear()

    # Синхронизируем админку на случай, если юзера добавили в ADMIN_IDS позже
    should_be_admin = message.from_user.id in config.ADMIN_IDS
    if db_user.is_admin != should_be_admin:
        db_user.is_admin = should_be_admin
        await db_session.commit()

    await message.answer(
        f"Привет, {message.from_user.first_name}! 👋\n"
        f"Выберите нужный раздел в меню ниже:",
        reply_markup=get_main_keyboard(
            is_admin=db_user.is_admin,
            trial_available=not getattr(db_user, "trial_used", False),
        ),
    )