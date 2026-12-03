---
type: Pattern
title: Activación de un Servin por un Service Manager externo
description: Contrato firmado con EdDSA para crear, activar, actualizar y desactivar un tenant (Servin), con provisioning síncrono, CoreSettings y estado informativo.
tags: [servin, activacion, service-manager, eddsa, jwt, multi-tenant, core-settings, provisioning]
---

# Activación de un Servin

## Actores

| Actor | Rol |
|---|---|
| **Service Manager** | Servidor central que administra licencias y configuración de cada Servin. Firma los tokens. |
| **Servin / Tenant** | Instancia de `<product>` que recibe la configuración. Su nickname es su base de datos. |
| **Administrador** | Crea el Servin en el Service Manager y dispara la activación. |
| **Usuario final** | Inicia sesión en el Servin; la licencia solo se reporta como estado. |
| **Clave pública** | Archivo configurado en el Servin para verificar las firmas EdDSA del Service Manager. |

## Ciclo de vida

```text
Crear        Service Manager genera id, apiKey, licencia y llama POST.
Activar      Servin verifica tokens, guarda CoreSettings y aprovisiona.
Actualizar   Service Manager llama PATCH con un nuevo content_token.
Desactivar   Llega un content_token con isActive=false.
Reactivar    Nuevo content_token con isActive=true.
```

El Servin **no reporta** nada al Service Manager. La verdad de la licencia vive
en el `content_token` firmado que el Service Manager envía.

## Contrato HTTP

### Activación / creación (upsert)

```http
POST /api/v1/core-settings
Authorization: <id_token>          # también acepta "Bearer <id_token>"
X-Servin: <tenant>
Content-Type: application/json

{
  "nickname": "<tenant>",
  "token": "<content_token>"
}
```

Responde `200` con el contenido del `content_token` ya verificado. Si el
tenant ya estaba activado, **actualiza** token/servinId y responde `200`; no se
responde `409`.

### Actualización

```http
PATCH /api/v1/core-settings/{tenant}
Authorization: <id_token>
X-Servin: <tenant>
Content-Type: application/json

{
  "token": "<content_token>"
}
```

Responde `200` con el contenido verificado. Si el tenant no existe, responde
`404 CORE_SETTING_NOT_FOUND`.

### Estado del Servin

```http
GET /api/v1/auths/servin-status
X-Servin: <tenant>
```

```json
{
  "nickname": "<tenant>",
  "isActive": true,
  "isMultiBranch": false,
  "isUsingExpirationDate": true
}
```

## Dos tokens, dos propósitos

| Token | Dónde viaja | Payload | `exp` | Qué prueba |
|---|---|---|---|---|
| **id_token** | `Authorization` | `{ sub, origin, exp }` | **Obligatorio** | Que quien llama es el Service Manager y para qué Servin. |
| **content_token** | Body `token` | `{ name, nickname, ownerName, isMultiBranch, isUsingExpirationDate, isActive, price, telegramChatId? }` | **No tiene** | Que la configuración/licencia es auténtica y pertenece al tenant. |

Reglas:

- Ambos se firman con la **misma** llave privada EdDSA del Service Manager.
- Ambos se verifican con la **misma** llave pública configurada en
  `SERVICE_PUBLIC_KEY_PATH` (o `app/config/service_public_key.pem`).
- El `content_token` **no expira**: describe configuración, no una sesión. No
  se le exige `exp`.
- `id_token`:
  - firma válida,
  - `exp` presente y vigente,
  - `origin == "Service Manager"` (comparación exacta),
  - `sub` no vacío.
- `content_token`:
  - firma válida,
  - campos requeridos presentes,
  - `nickname` coincide con `X-Servin` y con el body/path.

> El header no se compara con el body para autenticar. Se verifican **ambos
> tokens por separado** y luego se cruzan con el tenant del request.

## Verificación con la llave pública

```python
from onion_auth import TokenManager

payload = TokenManager.super_token_verify(
    token, public_key_path=os.getenv("SERVICE_PUBLIC_KEY_PATH")
)
```

`super_token_verify` usa `jwt.decode(..., algorithms=["EdDSA"])`, por lo que
una firma inválida o un `exp` vencido del `id_token` devuelven `None`.

Después de decodificar, valida explícitamente lo que la librería no exige:
`origin`, `sub` y presencia de `exp` en el `id_token`; y la forma del payload
del `content_token`.

## Códigos de error estables

| Código | HTTP | Cuándo |
|---|---|---|
| `TENANT_REQUIRED` | 400 | Falta `X-Servin` |
| `TENANT_INVALID` | 400 | Slug inválido o reservado |
| `ACTIVATION_ID_TOKEN_INVALID` | 401 | Firma, `exp`, `origin` o `sub` inválidos |
| `ACTIVATION_CONTENT_TOKEN_INVALID` | 401 | Firma o campos del content token inválidos |
| `ACTIVATION_TENANT_MISMATCH` | 400 | Nickname del body/path/content no coincide con `X-Servin` |
| `CORE_SETTING_NOT_FOUND` | 404 | PATCH de un tenant no activado |
| `CORE_SETTING_PROVISION_FAILED` | 500 | Falló el provisioning; se puede reintentar |

El cliente decide por `code`, no por el status ni por el texto de `reason`.

## CoreSettings por tenant

Cada base de datos tiene **un** documento `CoreSettings`:

```text
id            string
nickname      string   # = nombre de la DB
token         string   # content_token firmado (fuente de verdad)
servinId      string?  # sub del id_token
provisionedAt int?     # Unix ms; null = provisioning pendiente
createdAt     int
updatedAt     int?
```

- Índice único por `nickname` dentro de cada base de datos.
- `POST` hace **upsert**: crea o actualiza `token`, `servinId` y `updatedAt`.
- `provisionedAt == null` significa que el provisioning falló o quedó a medias;
  el siguiente POST/PATCH lo reintenta.
- Guardar el `content_token` completo permite recalcular el estado
  (`isActive`, `isMultiBranch`, etc.) sin duplicar campos.

## Provisioning al activar

Debe ser **síncrono y rápido** (< 5 s, el timeout típico del Service Manager).

1. Setear el contexto con el nickname del tenant.
2. Crear todos los índices del tenant (en paralelo).
3. Crear el administrador inicial si no existe:
   - `username = ownerName`
   - `fullName = ownerName`
   - `password = DEFAULT_ADMIN_PASSWORD` (default `12345`)
   - `role = "admin"`, `accessLevel = 100`, `isActive = true`
   - usando el repositorio de usuarios (que hashea la contraseña).
4. Crear/actualizar `AppSettings` del tenant:
   - `generalChatId = telegramChatId` si viene; si no, vacío.
   - Es una colección **singleton** por tenant.
5. Marcar `CoreSettings.provisionedAt`.

Todo es idempotente:

- Los índices se pueden recrear.
- El admin se busca por `username` antes de crearlo.
- `AppSettings` se hace upsert sobre el documento singleton.
- `provisionedAt` es solo un timestamp.

Si cualquier paso falla, el endpoint responde
`500 CORE_SETTING_PROVISION_FAILED`; el registro queda con
`provisionedAt = null` y el reintento vuelve a ejecutar el provisioning.

## Telegram y AppSettings

- `AppSettings.generalChatId` es **por tenant** y se lee en cada notificación.
- `TELEGRAM_GENERAL_CHAT_ID` es solo fallback de desarrollo.
- El token del bot sigue siendo global (`TELEGRAM_BOT_TOKEN`).
- `telegramChatId` en el `content_token` es opcional; si llega, se guarda.
- Las notificaciones se envían **después** del commit y son fail-safe: un fallo
  de Telegram nunca revierte una operación de negocio.

## `isActive` es informativo

El Servin **acepta** `isActive=false`. No se rechaza la activación ni se
bloquean rutas globalmente. El estado se reporta en `servin-status` y es el
cliente quien decide cómo mostrarlo o restringir la operación.

Esto evita:

- Que una licencia vencida rompa el login de soporte.
- Que el Service Manager tenga que sincronizar un flag de bloqueo distribuido.
- Que un error de configuración deje el Servin inaccesible.

## Seguridad

| Riesgo | Mitigación |
|---|---|
| Falsificación de tokens | EdDSA + llave pública fuera del repositorio |
| Replay de un `id_token` | `exp` corto (p. ej. 5 min) y TLS obligatorio |
| Token de otro tenant | Comparar `content_token.nickname` con `X-Servin` y body/path |
| Servin equivocado | `sub` del `id_token` se guarda como `servinId`; auditar |
| Origen desconocido | `origin` exacto (`"Service Manager"`) |
| Rotación de llaves | Aceptar un periodo de doble llave o desplegar la nueva pública antes de firmar con la nueva privada |
| Timeout | Provisioning < 5 s; operaciones pesadas fuera del request |
| Doble activación | Upsert idempotente, no `409` |
| Base de datos arbitraria | Slug validado y denylist antes de usarlo como DB |

Nunca se commitea la llave privada. La pública sí puede vivir en
`app/config/service_public_key.pem` o en una ruta montada por secreto.

## Cambios requeridos en el Service Manager

El contrato vive del lado del Service Manager. Para soportar el ciclo completo:

1. **Nuevo `type` en `ServinType`** para el producto que se activa.
2. **`telegramChatId`** opcional en el schema remoto y en el `content_token`.
3. **Timeout explícito** en el cliente HTTP (el default de 5 s es el límite del
   provisioning).
4. **Delete/desactivar**: enviar un `content_token` con `isActive=false` en
   lugar de borrar el Servin.
5. **`apiKey` / `activator`**: definir cómo el Servin consulta su configuración
   pública si además del push se usa un pull.
6. **Reintentos**: si el Servin responde `500 CORE_SETTING_PROVISION_FAILED`,
   reintentar la misma llamada; es idempotente.
7. **Rotación de llaves**: publicar la nueva pública antes de firmar con la
   nueva privada.

## Testing con tokens firmados

- Generar un par Ed25519 **efímero** en la fixture; nunca commitear la privada.
- Escribir la pública en un archivo temporal y apuntar
  `SERVICE_PUBLIC_KEY_PATH` a él.
- Firmar `id_token` y `content_token` con la privada de la fixture.
- Casos mínimos:
  - POST válido → 200 y `CoreSettings` creado.
  - POST repetido → 200, sin duplicados.
  - `isActive=false` → 200 y se reporta `false`.
  - Firma inválida, `origin` incorrecto, `exp` ausente o `sub` vacío →
    `ACTIVATION_ID_TOKEN_INVALID`.
  - `content_token` de otro nickname → `ACTIVATION_TENANT_MISMATCH`.
  - PATCH sin activación → `CORE_SETTING_NOT_FOUND`.
  - Fallo de provisioning → 500 y reintento exitoso.
  - `servin-status` devuelve los campos del `content_token`.

Los tests de API viven en el backend; los de dominio y provisioning, en el
paquete de negocio.

## Anti-patrones

- ❌ Rechazar `isActive=false` o usarlo para bloquear todas las rutas.
- ❌ Responder `409` si el tenant ya existe en lugar de hacer upsert.
- ❌ Exigir `exp` al `content_token`.
- ❌ Comparar el `Authorization` con el body para “validar” la activación.
- ❌ Provisionar en background con un timeout de 5 s: el cliente corta y el
  tenant queda a medias.
- ❌ Guardar la configuración solo en memoria o en variables de entorno
  globales.
- ❌ Aceptar cualquier `nickname` sin validarlo antes de usarlo como DB.
- ❌ Enviar la llave privada al Servin.

## Checklist

- [ ] `X-Servin` obligatorio y validado.
- [ ] `id_token` verifica firma, `exp`, `origin` exacto y `sub`.
- [ ] `content_token` verifica firma, campos y nickname.
- [ ] `POST` es upsert y responde 200.
- [ ] `PATCH` actualiza token y reintenta provisioning si está pendiente.
- [ ] `CoreSettings` incluye `servinId` y `provisionedAt`.
- [ ] Provisioning idempotente y < 5 s.
- [ ] Admin inicial y `AppSettings` por tenant.
- [ ] `servin-status` disponible y `isActive` informativo.
- [ ] Códigos de error estables mapeados en el cliente.

Ver también: [Multi-tenant DB per tenant](multi_tenant_db_per_tenant.md),
[Contrato de Errores](error_contract.md).
