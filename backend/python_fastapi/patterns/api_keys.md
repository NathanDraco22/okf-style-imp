---
type: Pattern
title: API Keys
description: Generación con prefijo y token seguro, almacenamiento exclusivo por hash SHA-256, separación ApiKeyInDb vs ApiKeyPublic, scopes, expiración, IDs secuenciales con CounterManager y dependencia FastAPI.
tags: [fastapi, seguridad, api-key, sha256, scopes, counter-manager, onion-auth, patron]
---

# API Keys

Patrón para emitir, administrar y validar llaves de acceso máquina-a-máquina (`Power BI`, integraciones externas, webhooks o sincronizadores) sin exponer secretos en base de datos ni en listados.

> **Paquete reusable:** la implementación completa vive en `packages/python/onion-auth/` (`ApiKeyManager`, `ApiKeysController`, `create_api_keys_router`, `create_api_key_dependency`).

## Cuándo usarlo

- Integraciones externas o procesos desatendidos que no usan sesión de usuario (JWT).
- Necesidad de permisos granulares por `scopes`, expiración (`expiresAt`) y revocación inmediata (`toggle` / `delete`).

## Reglas de seguridad

1. **Nunca guardar la llave en texto plano:** al generar `rawKey` (`{prefix}_{env}_{secrets.token_urlsafe(32)}`), se calcula su `keyHash` con **SHA-256** (`ApiKeyManager.hash_key`) y solo `keyHash` + `maskedKey` (`srm_live_k9X...4hJ1`) se persisten en MongoDB (con índice único sobre `keyHash`).
2. **Mostrar `rawKey` una sola vez:** únicamente `CreatedApiKeyResponse` incluye `rawKey` en la respuesta del `POST`.
3. **Separar modelos de BD y de respuesta:** `ApiKeyInDb` contiene `keyHash`; `ApiKeyPublic` lo excluye (`record.to_public()`). El `GET` devuelve `list[ApiKeyPublic]`.
4. **Validar `scopes` y `expiresAt` en la dependencia:** responder `401` si falta el header, la llave no existe, está inactiva, eliminada (`isDeleted`) o expirada; responder `403` si no cumple los `required_scopes`.
5. **IDs legibles con `CounterManager`:** generar `"KEY-0001"`, `"KEY-0002"`, ... con `counter_manager.next_number("apiKeyId", prefix="KEY-", width=4)`.

## Estructura de modelos

```python
class BaseApiKey(BaseModel):
    name: str
    serviceType: str = "custom"
    scopes: list[str] = Field(default_factory=list)
    branchId: str | None = None
    expiresAt: int | None = None  # Unix ms opcional

class ApiKeyPublic(BaseApiKey):
    id: str                       # KEY-0001
    maskedKey: str                # onk_live_k9X...4hJ1
    isActive: bool = True
    createdAt: int
    updatedAt: int | None = None
    lastUsedAt: int | None = None
    createdBy: str | None = None
    isDeleted: bool = False

class ApiKeyInDb(ApiKeyPublic):
    keyHash: str                  # Solo BD; nunca se serializa en respuestas públicas

class CreatedApiKeyResponse(ApiKeyPublic):
    rawKey: str                   # Devuelto únicamente al crear
```

## Validación en FastAPI

La dependencia acepta `X-API-KEY` o `Authorization: Api-Key <token>`:

```python
from fastapi import Depends
from onion_auth import create_api_key_dependency

require_bi_read = create_api_key_dependency(
    api_keys_controller,
    required_scopes=["bi:read"],
)

@router.get("/bi/summary", dependencies=[Depends(require_bi_read)])
async def bi_summary():
    ...
```

## Anti-patrones

- **Guardar `key` o `rawKey` en claro en MongoDB:** compromete todas las llaves si hay fuga de BD y vuelve inútil el enmascarado.
- **Devolver `ApiKeyInDb` en `GET /api-keys`:** expone el secreto o el hash al cliente.
- **Autenticar sin verificar `scopes`:** permite que una llave de solo lectura (`bi:read`) ejecute endpoints de escritura.
- **Usar `.replace("Api-Key ", "")`:** usar `removeprefix("Api-Key ").strip()` para no alterar el contenido del token.
