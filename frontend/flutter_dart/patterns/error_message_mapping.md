---
type: Pattern
title: Mapeo de Errores a Mensajes en el Cliente
description: ApiError + ErrorMessageMixin para convertir códigos de error del backend en mensajes de usuario, sin usar el HTTP status ni mostrar detail crudo.
tags: [flutter, dart, errores, excepciones, mapping, mixin, api_error, code]
---

# Mapeo de Errores a Mensajes en el Cliente

El cliente no debe mostrar `error.toString()` ni el `detail` crudo del
servidor. Debe recibir un `code` estable y traducirlo a un mensaje de negocio.

## El problema

```dart
// Anti-patrón
catch (error) {
  emit(ReadUserError(error.toString()));
}
```

Problemas:

- La UI muestra `HttpServiceException: APPOINTMENT_OVERLAP: ...`.
- El texto depende del backend y puede cambiar.
- El mismo status HTTP cubre varios errores de negocio.
- Los estados de error quedan acoplados al transporte.

## ApiError

`ApiError` normaliza el error y **no incluye status HTTP**:

```dart
class ApiError {
  final String code;
  final String? reason;
  final String? detail;

  const ApiError({
    required this.code,
    this.reason,
    this.detail,
  });
}
```

`ApiError.fromException`:

1. Si es `HttpServiceException`, lee `body`.
2. `code`: `body['code']`; si no, parsea `body['detail']`:
   ```text
   ^([A-Z][A-Z0-9_]+):\s*(.*)$
   ```
3. Si no hay código, usa fallback por tipo de excepción:
   - `NO_INTERNET`
   - `UNAUTHORIZED`
   - `FORBIDDEN`
   - `SERVER_ERROR`
   - `CLIENT_ERROR`
   - `INTERNAL_ERROR`
   - `UNKNOWN_ERROR`
4. `reason`: `body['reason']` o la parte humana del `detail` parseado.
5. `detail`: solo si `body['detail']` es string. Las listas de validación 422 se
   ignoran para no mostrar cuerpos crudos.

## ErrorMessageMixin

El mapa vive en un solo lugar y el mixin resuelve el mensaje:

```dart
const Map<String, String> defaultErrorMessages = {
  'APPOINTMENT_OVERLAP':
      'Ya existe una cita que se cruza con ese horario.',
  'INVALID_TIME_RANGE':
      'La hora de fin debe ser posterior a la hora de inicio.',
  'REQUEST_NOT_PENDING': 'La solicitud ya fue procesada.',
  'UNAUTHORIZED': 'Tu sesión expiró o no has iniciado sesión.',
  // ...
};

mixin ErrorMessageMixin {
  Map<String, String> get errorMessages => defaultErrorMessages;

  ApiError get error;

  String get message =>
      errorMessages[error.code] ??
      error.reason ??
      error.detail ??
      'Ocurrió un error inesperado.';
}
```

Prioridad:

```text
mapa code → mensaje
  ↓ si no existe
reason del backend
  ↓ si no existe
detail
  ↓ si no existe
mensaje genérico
```

La UI nunca decide por status. Si el backend agrega un código nuevo, se muestra
`reason` hasta que se agregue al mapa.

## Aplicación a estados

```dart
final class ReadUserError extends ReadUserState with ErrorMessageMixin {
  ReadUserError(this.error);

  @override
  final ApiError error;
}
```

En el cubit:

```dart
} catch (error) {
  emit(ReadUserError(ApiError.fromException(error)));
}
```

Aplicar a:

- `ReadUserError` / `WriteUserError`
- `ReadClientError` / `WriteClientError`
- `ReadAppointmentError` / `WriteAppointmentError`
- `ReadAppointmentRequestError` / `WriteAppointmentRequestError`
- errores de `approve` / `reject`

## Mantenimiento del mapa

- Cada `code` nuevo del backend debe agregarse a `defaultErrorMessages`.
- El mapa es de mensajes de usuario, no de logs.
- `reason` se conserva para diagnóstico y fallback.
- Si un estado necesita textos propios, puede sobrescribir `errorMessages`.
- No traducir códigos a mensajes en widgets o pantallas.

## Testing

- Código conocido → mensaje del mapa.
- Código desconocido → `reason`.
- Sin `reason` → `detail`.
- Sin nada → mensaje genérico.
- `detail` con prefijo `CODE: reason`.
- `detail` tipo lista (422) → `CLIENT_ERROR`.
- Fallbacks por tipo: `NO_INTERNET`, `UNAUTHORIZED`, `FORBIDDEN`,
  `SERVER_ERROR`, `CLIENT_ERROR`, `INTERNAL_ERROR`.
- Un cubit con `APPOINTMENT_OVERLAP` emite el mensaje amigable.

## Anti-patrones

- `emit(ReadXError(error.toString()))`.
- `if (statusCode == 400) ...` para decidir el mensaje.
- Indexar el mapa por `detail` o por texto.
- Copiar el texto del backend en cada pantalla.
- Mostrar listas de validación 422 crudas.

## Referencia

- Implementación Dart: `packages/dart/appointment_business/lib/src/core/errors/`.
- Contrato backend: [Contrato de Errores de Dominio](../../../backend/python_fastapi/patterns/error_contract.md).
- Excepciones HTTP: [Manejo de Excepciones Flutter](exception_handling_flutter.md).
- Estados: [Estados de Lectura](cubit_states_read.md) y [Estados de Escritura](cubit_states_write.md).
