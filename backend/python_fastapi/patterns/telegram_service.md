---
type: Pattern
title: Telegram Service
description: Envío asíncrono de alertas y reportes mediante Telegram Bot API con httpx, diseño fail-safe y separación entre AppNotifier (negocio) y TelegramService (infraestructura).
tags: [fastapi, telegram, notificaciones, httpx, singleton, infraestructura, patron]
---

# Telegram Service

El `TelegramService` encapsula la comunicación HTTP con la API de bots de Telegram (`sendMessage`) como servicio de infraestructura asíncrono y tolerante a fallos, manteniendo la lógica de qué notificar y cómo formatear el mensaje fuera del cliente HTTP.

## Cuándo usarlo

- Alertas operativas en tiempo real (ajustes de inventario, errores críticos, aprobaciones).
- Resúmenes periódicos (cierre diario, reporte ejecutivo) enviados a grupos o canales configurados por tenant/negocio.

## Estructura y flujo

```text
app/
├── core/app_notifier/
│   └── app_notifier.py       # Orquestador de negocio: valida isActive, elige canal y formatea el mensaje
└── services/
    ├── __init__.py
    └── telegram_service.py   # Cliente HTTP puro (Singleton + httpx.AsyncClient)
```

```text
Caso de uso / Controller
  → AppNotifier.notify_adjustments(...)
      ├── consulta configuración (telegram.isActive, adjustmentId / reportId)
      ├── formatea mensaje Markdown
      └── TelegramService().send_message(chat_id, text)
            └── POST https://api.telegram.org/bot<TOKEN>/sendMessage
```

## Implementación (`telegram_service.py`)

```python
import asyncio
import logging
import os
from typing import Self

import httpx

logger = logging.getLogger(__name__)


class TelegramService:
    _instance: Self | None = None

    def __new__(cls) -> Self:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self) -> None:
        self.__tlg_token = os.getenv("TELEGRAM_BOT_TOKEN")

    async def send_message(self, chat_id: str, text: str) -> None:
        if not self.__tlg_token or not chat_id:
            return

        url = f"https://api.telegram.org/bot{self.__tlg_token}/sendMessage"
        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "Markdown",
            "disable_web_page_preview": True,
        }

        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(url, json=payload, timeout=2.0)
                if response.status_code != 200:
                    logger.warning(
                        "Error al enviar alerta a Telegram: %s - %s",
                        response.status_code,
                        response.text,
                    )
        except httpx.HTTPError as exc:
            logger.warning("Fallo de red al enviar alerta a Telegram: %s", exc)


async def _test_run() -> None:
    group_id = os.getenv("TELEGRAM_CHAT_ID", "")
    if group_id:
        await TelegramService().send_message(
            group_id, "Esto es una *prueba* de _Telegram_"
        )


if __name__ == "__main__":
    asyncio.run(_test_run())
```

## Orquestador de negocio (`AppNotifier`)

`TelegramService` **no** consulta base de datos ni conoce canales por tipo de evento. Eso vive en `AppNotifier`:

```python
class AppNotifier:
    _instance: Self | None = None

    def __new__(cls) -> Self:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    async def notify_adjustments(
        self, branch_name: str, document: str, adj_type: str, author: str
    ) -> None:
        integration = await IntegrationTool().get_current_integration()
        telegram = integration.telegram

        if not telegram.isActive:
            return

        message = (
            f"⚠️ *Ajuste de Inventario* ⚠️\n\n"
            f"📦 *{branch_name}*\n"
            f"📄 documento: *{document}*\n"
            f"Autor: *{author}*"
        )
        await TelegramService().send_message(telegram.adjustmentId, message)
```

## Variables de entorno

| Variable | Propósito | Obligatoria |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | Token del bot emitido por `@BotFather` | No (si falta, `send_message` hace no-op) |
| `TELEGRAM_CHAT_ID` | Chat/grupo de prueba para ejecución directa (`__main__`) | Solo para pruebas locales |

## Reglas y anti-patrones

- **Fail-safe obligatorio:** una caída o timeout de Telegram **nunca** debe abortar la operación de negocio principal; usar timeout corto (`2.0s`), capturar `httpx.HTTPError` y registrar con `logger.warning`.
- **Sin formato de negocio en `TelegramService`:** el servicio solo recibe `chat_id` y `text`.
- **No-op limpio sin credenciales:** si `TELEGRAM_BOT_TOKEN` o `chat_id` están vacíos (por ejemplo en desarrollo o CI), retorna sin lanzar excepción.
- **Evitar `print()`:** usar `logging` para integrarse con los logs estructurados del servidor.
