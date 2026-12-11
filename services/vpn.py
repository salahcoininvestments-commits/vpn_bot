import abc
import uuid
import aiohttp
from typing import Dict, Any, Tuple
from config import config  # <-- исправлен импорт (config в корне)


class BaseVPNService(abc.ABC):
    @abc.abstractmethod
    async def create_user(self, telegram_id: int, days: int) -> Tuple[str, str]:
        """Возвращает (vpn_user_id, client_link)"""
        pass

    @abc.abstractmethod
    async def enable_disable_user(self, vpn_user_id: str, enable: bool) -> bool:
        pass

    @abc.abstractmethod
    async def get_user_usage(self, vpn_user_id: str) -> Dict[str, int]:
        pass


class ThreeXUIService(BaseVPNService):
    def __init__(self):
        self.base_url = config.VPN_API_URL.rstrip('/')
        self.username = config.VPN_API_USER
        self.password = config.VPN_API_PASS
        self.session: aiohttp.ClientSession | None = None
        self.cookie = None

    async def _login(self):
        if not self.session:
            self.session = aiohttp.ClientSession()
        async with self.session.post(
                f"{self.base_url}/login",
                data={"username": self.username, "password": self.password}
        ) as resp:
            if resp.status == 200:
                self.cookie = resp.cookies

    async def create_user(self, telegram_id: int, days: int) -> Tuple[str, str]:
        await self._login()
        user_uuid = str(uuid.uuid4())
        email = f"user_{telegram_id}"

        # Пример структуры вызова 3X-UI API для добавления клиента
        payload = {
            "id": config.VPN_INBOUND_ID,
            "settings": f'{{"clients": [{{"id": "{user_uuid}", "email": "{email}", "enable": true}}]}}'
        }
        async with self.session.post(
                f"{self.base_url}/panel/api/inbounds/addClient",
                json=payload,
                cookies=self.cookie
        ) as resp:
            # Генерация VLESS/VMess ссылки
            link = f"vless://{user_uuid}@your-server.com:443?type=tcp&security=reality#{email}"
            return email, link

    async def enable_disable_user(self, vpn_user_id: str, enable: bool) -> bool:
        await self._login()
        # Вызов API на изменение состояния enable/disable
        return True

    async def get_user_usage(self, vpn_user_id: str) -> Dict[str, int]:
        await self._login()
        # В реальной интеграции парсится трафик из клиентской статистики 3X-UI
        return {"upload": 1024 * 1024 * 500, "download": 1024 * 1024 * 2000, "total": 1024 * 1024 * 2500}

    async def close(self):
        """Закрыть HTTP-сессию при завершении бота"""
        if self.session:
            await self.session.close()