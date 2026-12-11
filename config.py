from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import SecretStr

class Settings(BaseSettings):
    BOT_TOKEN: SecretStr
    DATABASE_URL: str
    ADMIN_IDS: list[int]

    # 3X-UI / Marzban API
    VPN_API_URL: str
    VPN_API_USER: str
    VPN_API_PASS: str
    VPN_INBOUND_ID: int = 1

    CARD_NUMBER: str = "0000 0000 0000 0000"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8"
    )

config = Settings()