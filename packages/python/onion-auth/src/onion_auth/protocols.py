from collections.abc import Callable, Sequence
from typing import Any, Protocol


class CounterValueProtocol(Protocol):
    """Resultado mínimo devuelto al incrementar un contador."""

    value: int


class CountersRepositoryProtocol(Protocol):
    """Contrato mínimo del repositorio de contadores atómicos."""

    async def increment_counter(
        self, counter_name: str, session: Any = None
    ) -> CounterValueProtocol: ...


class AuthUserProtocol(Protocol):
    """Usuario autenticable cuyo `id` proviene de CounterManager ('0001', '0002', ...)."""

    id: str
    username: str
    password: str
    role: str
    accessLevel: int
    isActive: bool
    isDeleted: bool

    def model_dump(self, *, exclude: set[str] | None = None) -> dict[str, Any]: ...


class UsersRepositoryProtocol(Protocol):
    """Contrato de lectura de usuarios requerido por AuthController."""

    async def get_user_by_username(
        self, username: str
    ) -> AuthUserProtocol | None: ...

    async def get_user_by_email(self, email: str) -> AuthUserProtocol | None: ...

    async def get_user_by_phone(self, phone: str) -> AuthUserProtocol | None: ...

    async def get_user_by_id(self, user_id: str) -> AuthUserProtocol | None: ...


class CoreSettingRecordProtocol(Protocol):
    """Registro almacenado de configuración/licencia firmada."""

    token: str


class CoreSettingsRepositoryProtocol(Protocol):
    """Contrato opcional para consultar el estado de licencia/servicio."""

    async def get_all_core_settings(
        self,
    ) -> Sequence[CoreSettingRecordProtocol]: ...


TenantResolver = Callable[[], str | None]
