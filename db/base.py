from sqlalchemy.orm import DeclarativeBase, AsyncAttrs


class Base(AsyncAttrs, DeclarativeBase):
    """Базовый класс для всех ORM-моделей."""
    pass

