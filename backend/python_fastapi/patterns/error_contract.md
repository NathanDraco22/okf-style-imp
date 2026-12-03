---
type: Pattern
title: Contrato de Errores de Dominio
description: Contrato estable de error para FastAPI con detail, code y reason; códigos de dominio para mapeo en clientes sin depender del HTTP status.
tags: [fastapi, python, errores, excepciones, contrato, code, reason, policy]
---

# Contrato de Errores de Dominio

Los errores de negocio no deben depender del HTTP status ni del texto humano
para que un cliente decida qué mostrar. El status describe la semántica HTTP;
el `code` describe la regla de negocio.

## El problema

Un mismo status puede representar errores distintos:

```text
400 → APPOINTMENT_OVERLAP
400 → INVALID_TIME_RANGE
400 → REQUEST_NOT_PENDING
400 → INVALID_RRULE
```

Si el cliente mapea por status, todos terminan en “solicitud inválida”.
Si mapea por `detail`, cualquier cambio de redacción o traducción rompe el
mapping.

## Contrato

Toda excepción de dominio debe responder:

```json
{
  "detail": "APPOINTMENT_OVERLAP: El usuario asignado ya tiene una cita...",
  "code": "APPOINTMENT_OVERLAP",
  "reason": "El usuario asignado ya tiene una cita..."
}
```

| Campo | Tipo | Uso |
|---|---|---|
| `detail` | `string` | Compatibilidad y logs; mantiene `"CODE: reason"` |
| `code` | `string` | Identificador estable para el cliente |
| `reason` | `string \| null` | Explicación humana del backend |

Reglas:

- `code` es obligatorio, estable y en `UPPER_SNAKE_CASE`.
- `code` no cambia cuando cambia el texto de `reason`.
- `detail` se mantiene para clientes antiguos.
- El cliente **no** debe mapear por HTTP status.
- El cliente **no** debe mapear por el texto libre de `reason`.

## Implementación

```python
# backend/app/register_exception_handlers.py
def _app_exception_response(
    exc: AppException,
    status_code: int,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "detail": str(exc),   # "CODE: reason"
            "code": exc.code,
            "reason": exc.reason,
        },
    )
```

Cada subclase mantiene su status HTTP:

| Excepción | Status |
|---|---|
| `NotFoundException` | `404` |
| `DuplicateException` | `409` |
| `UnauthorizedException` | `401` |
| `BusinessRuleException` | `400` |
| `AppException` | `400` |

## HTTPException

Las dependencias de auth siguen usando `HTTPException`. El handler global le
asigna un código estable para que el cliente no necesite el status:

| Status | `code` |
|---|---|
| `401` | `UNAUTHORIZED` |
| `403` | `FORBIDDEN` |
| otros | `HTTP_ERROR` |

```python
@app.exception_handler(HTTPException)
async def http_exception_handler(request, exc):
    code = {
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
    }.get(exc.status_code, "HTTP_ERROR")

    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": exc.detail,
            "code": code,
            "reason": exc.detail if isinstance(exc.detail, str) else None,
        },
        headers=exc.headers,
    )
```

## Policy Objects

Las policies no lanzan HTTPException. Devuelven `PolicyDecision` y el
Repository/PipelineStep traduce el rechazo:

```python
decision = AppointmentPolicy(...).validate_time_range(start, end)
if not decision.allowed:
    raise BusinessRuleException(
        decision.code or "INVALID_TIME_RANGE",
        decision.reason,
    )
```

Ese `decision.code` es exactamente el `code` que recibe el cliente.

## Nombres de código

- `UPPER_SNAKE_CASE`.
- Descriptivos del negocio, no del transporte:
  - `APPOINTMENT_OVERLAP`
  - `REQUEST_NOT_PENDING`
  - `INVALID_TIME_RANGE`
  - `USER_INACTIVE`
- No usar `BAD_REQUEST`, `ERROR_400` ni textos.
- No reutilizar un código para dos reglas distintas.

## Testing

- El handler devuelve `detail`, `code` y `reason`.
- `reason` puede ser `null`.
- `HTTPException 401` conserva headers (`WWW-Authenticate`).
- `HTTPException` desconocido usa `HTTP_ERROR`.
- Cada nuevo código de negocio tiene test en backend y entrada en el mapa del
  cliente.

## Anti-patrones

- Mapear mensajes por status HTTP.
- Mostrar `detail` crudo al usuario.
- Cambiar el `code` porque cambió el texto.
- Lanzar `HTTPException` desde policies o repositories.
- Devolver `{"detail": "algo salió mal"}` sin código.

## Referencia

- Implementación backend: `backend/app/register_exception_handlers.py`.
- Mapeo en cliente: [Mapeo de Errores a Mensajes](../../../frontend/flutter_dart/patterns/error_message_mapping.md).
- Excepciones: [Manejo de Excepciones](exception_handling.md).
- Policies: [Policy Object](policy_object.md).
