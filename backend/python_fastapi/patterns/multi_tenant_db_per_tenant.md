---
type: Pattern
title: Multi-tenant con una base de datos por tenant (DB per tenant)
description: Resolución del tenant por header, ContextVar por request, MongoDB por base de datos y colecciones base que resuelven la DB de forma perezosa.
tags: [multi-tenant, mongodb, contextvar, middleware, db-per-tenant, python, fastapi]
---

# Multi-tenant con una base de datos por tenant

## Idea central

Cada **tenant** (también llamado *Servin* cuando lo administra un Service
Manager externo) tiene **su propia base de datos MongoDB**. El nombre de la
base de datos **es** el identificador del tenant; no existe una base de control
ni una colección de tenants.

```text
X-Servin: <tenant>  ->  ContextVar  ->  <tenant> es el nombre de la DB
```

Ventajas:

- Aislamiento físico de datos por cliente.
- Un solo proceso puede atender varios tenants.
- El provisioning es crear una base de datos y sus índices.
- No hay `tenantId` en cada documento ni filtros obligatorios en cada query.

El costo es que **todo acceso a datos** debe resolver el tenant a partir de un
contexto por request/tarea. Ese es el contrato que este patrón protege.

## 1. Contexto por request con `ContextVar`

```python
import contextvars
import os
from dataclasses import dataclass

DEFAULT_DATABASE_NAME = "<product>_db"


@dataclass(frozen=True)
class AppContext:
    nickname: str = ""
    branchId: str = ""


_DEFAULT_CONTEXT = AppContext()

appCtx: contextvars.ContextVar[AppContext] = contextvars.ContextVar(
    "appCtx", default=_DEFAULT_CONTEXT
)


def current_tenant() -> str | None:
    return appCtx.get().nickname or None


def current_database() -> str | None:
    # El nickname ES el nombre de la base de datos.
    return current_tenant()


def default_database() -> str:
    return os.getenv("MONGODB_DB_NAME", DEFAULT_DATABASE_NAME)


def resolve_database_direct(nickname: str | None = None) -> str:
    """Explícito -> contexto -> entorno."""
    return nickname or current_database() or default_database()


def set_tenant(nickname: str, branch_id: str = "") -> contextvars.Token:
    return appCtx.set(AppContext(nickname=nickname, branchId=branch_id))


def reset_tenant(token: contextvars.Token) -> None:
    appCtx.reset(token)
```

Reglas:

- El contexto es **inmutable**; se reemplaza con `set` y se restaura con
  `reset`.
- `ContextVar` funciona por tarea de `asyncio`: dos requests concurrentes no
  comparten tenant.
- `branchId` puede viajar en el contexto (`x-branch` / `x-branch-id`) aunque
  los modelos no lo usen todavía; no se agrega a queries por inercia.

## 2. Middleware/dependencia que exige el tenant en HTTP

El tenant se toma de `X-Servin` (alias `X-Tenant-Nickname`). El valor se valida
**antes** de tocar MongoDB porque se usa como nombre de base de datos.

```python
import re
from collections.abc import AsyncIterator

from fastapi import HTTPException, Request, status

TENANT_HEADER = "X-Servin"
TENANT_ALIAS_HEADER = "X-Tenant-Nickname"
TENANT_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{1,62}$")
RESERVED_TENANTS = frozenset({"admin", "local", "config"})


async def require_tenant(request: Request) -> AsyncIterator[None]:
    raw = request.headers.get(TENANT_HEADER) or request.headers.get(
        TENANT_ALIAS_HEADER
    )
    nickname = raw.strip() if raw else ""
    if not nickname:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"TENANT_REQUIRED: missing {TENANT_HEADER} header.",
        )
    if not TENANT_PATTERN.fullmatch(nickname) or nickname in RESERVED_TENANTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="TENANT_INVALID: invalid tenant slug.",
        )

    branch_id = request.headers.get("x-branch") or request.headers.get(
        "x-branch-id", ""
    )
    token = set_tenant(nickname, branch_id.strip())
    request.state.tenant = nickname
    try:
        yield
    finally:
        reset_tenant(token)
```

Se aplica a nivel de router de la versión (`APIRouter(dependencies=[...])`),
**no** como middleware global, para que `/docs`, `/redoc` y `/openapi.json`
sigan accesibles sin tenant:

```python
router_v1 = APIRouter(
    tags=["apiV1"],
    dependencies=[Depends(require_tenant)],
)
```

En HTTP **no hay fallback silencioso** a la DB por defecto. El fallback de
entorno existe solo para procesos internos (scripts, provisioning, tests) que
no tienen request.

## 3. Resolución de la base de datos

Cadena única y explícita:

```text
database_name explícito -> tenant del contexto -> MONGODB_DB_NAME
```

```python
class MongoService:
    def get_collection(
        self,
        collection_name: str,
        database_name: str | None = None,
    ) -> AsyncCollection[dict]:
        target = resolve_database_direct(database_name)
        return self._get_client().get_database(target).get_collection(
            collection_name
        )
```

Nunca se guarda una base de datos global en un atributo del servicio que se
calcule una sola vez al arrancar.

## 4. `BaseMongoCollection` multi-tenant (patrón completo)

El error clásico es cachear la colección en `__init__`:

```python
# ❌ single-tenant: queda atada a la DB del arranque
def __init__(self) -> None:
    self._collection = MongoService().get_collection(self.collection_name)
```

El patrón correcto resuelve la colección **de forma perezosa** y cachea
**instancias por base de datos**, no handles de PyMongo:

```python
from typing import Any, Self

from pymongo.asynchronous.collection import AsyncCollection


class BaseMongoCollection:
    collection_name: str = ""
    _instances: dict[str, Any]

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        # Cada subclase tiene su propio cache; no se comparte el dict.
        cls._instances = {}

    def __init__(self, nickname: str = "") -> None:
        self.nickname = nickname

    @property
    def _collection(self) -> AsyncCollection[dict[str, Any]]:
        target = resolve_database_direct(self.nickname or None)
        return MongoService().get_collection(
            self.collection_name, database_name=target
        )

    @classmethod
    def get_instance(cls, nickname: str | None = None) -> Self:
        target = resolve_database_direct(nickname)

        if not hasattr(cls, "_instances"):
            cls._instances = {}

        if target not in cls._instances:
            cls._instances[target] = cls(nickname=target)

        return cls._instances[target]
```

Puntos críticos:

| Punto | Por qué |
|---|---|
| `__init_subclass__` crea un `_instances` por subclase | Un solo dict global mezclaría colecciones distintas |
| `_collection` es `@property` | La DB se resuelve en cada acceso según el request actual |
| `get_instance(nickname=None)` | Permite target explícito (provisioning/índices) o contexto |
| Se cachea la **instancia**, no el handle | La instancia es barata; el handle depende de la DB |
| `nickname` explícito gana | Provisioning puede crear índices de un tenant sin contexto |

## 5. Índices por tenant

Crear los índices de **todas** las colecciones de una base de datos en
paralelo:

```python
import asyncio


async def create_tenant_indexes(self, nickname: str | None = None) -> None:
    from <product>.services.mongo_collections.v1 import (
        AppSettingsCollection,
        CoreSettingsCollection,
        EntityCollection,
        UsersCollection,
    )

    collections = (
        UsersCollection,
        EntityCollection,
        CoreSettingsCollection,
        AppSettingsCollection,
    )

    await asyncio.gather(
        *(cls.get_instance(nickname).create_indexes() for cls in collections)
    )


async def create_indexes(self) -> None:
    await self.create_tenant_indexes(None)
```

- Cada `create_indexes()` usa `self._collection`, por lo que hereda el target.
- Incluir siempre las colecciones de configuración (`CoreSettings`,
  `AppSettings`) y las de infraestructura (`Users`, `Counters`, API keys).
- Los índices de MongoDB son idempotentes: reintentar el provisioning no falla.
- `asyncio.gather` mantiene el provisioning por debajo del timeout típico de
  un cliente HTTP (≈5 s).

## 6. Aislamiento y tests

Lo que debe probarse sin MongoDB real:

1. **Aislamiento entre tareas**: dos tareas con `set_tenant` distinto ven su
   propio `current_tenant()`.
2. **Resolución de DB**: `resolve_database_direct` respeta explícito > contexto
   > entorno.
3. **Cache por tenant**: `get_instance("a") is get_instance("a")` y
   `get_instance("a") is not get_instance("b")`.
4. **Cache por subclase**: `A._instances is not B._instances`.
5. **Resolución perezosa**: un cambio de contexto cambia el `database_name`
   pedido a `MongoService.get_collection`.
6. **Provisioning idempotente**: repetirlo no duplica el admin ni la
   configuración.
7. **Reset**: al terminar la dependencia, `current_tenant()` vuelve a `None`.

Los tests no requieren MongoDB: se mockea `MongoService.get_collection` para
capturar el `database_name`, o se usan datasources fake.

## 7. Anti-patrones

- ❌ **Cachear la colección en `__init__`.** Solo sirve single-tenant; el
  segundo tenant escribe en la primera base de datos.
- ❌ **Fallback silencioso en HTTP.** Si falta `X-Servin`, responder con la DB
  por defecto mezcla tenants y oculta errores de integración.
- ❌ **Usar el header sin validar.** El nickname se convierte en nombre de
  base de datos; sin regex ni denylist se puede apuntar a bases internas.
- ❌ **Guardar el tenant en un singleton.** El singleton se crea una vez y
  queda contaminado por el primer request.
- ❌ **Poner `tenantId` en los documentos “por si acaso”.** Si la DB ya es del
  tenant, duplicar el campo crea dos fuentes de verdad.
- ❌ **Aplicar el middleware globalmente.** Rompe `/docs`, `/openapi.json` y
  `/redoc`.
- ❌ **Compartir el dict `_instances` entre colecciones.** Mezcla tipos y
  facciones de cache.

## Checklist

- [ ] `ContextVar` inmutable y reset garantizado en `finally`.
- [ ] `X-Servin` validado con regex y denylist antes de usarse como DB.
- [ ] `require_tenant` solo en routers de `/api/v1`, nunca global.
- [ ] `BaseMongoCollection` resuelve `_collection` con `@property`.
- [ ] `_instances` nace por subclase vía `__init_subclass__`.
- [ ] `get_instance(nickname)` acepta target explícito.
- [ ] `create_tenant_indexes(nickname)` cubre todas las colecciones en
      paralelo.
- [ ] Tests de aislamiento, cache por tenant y provisioning idempotente.

Ver también: [Servin Activation](servin_activation.md),
[CRUD en Collection](collection_crud.md).
