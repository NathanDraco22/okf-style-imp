# Patrones — Python / FastAPI

Patrones de diseño y técnicas usados en proyectos FastAPI con arquitectura Onion.

> **Generado por Onion CLI:** El CLI `onion` genera el scaffolding completo de cada patrón: estructura de archivos, clases del CRUD, barrel files, y registro automático en el router maestro. El desarrollador completa los campos de los modelos, la lógica de negocio en repositorios y los endpoints custom. Ver [cli_commands.md](cli_commands.md) para la referencia de comandos.
>
> **Regla #1 — Prioridad CLI:** toda estructura nueva se genera con Onion CLI (`onion ...`), **nunca a mano**. El CLI ya hace buen trabajo: estructura, capas y registro en routers consistentes. Crear archivos manualmente rompe el patrón.

## Flujo y arquitectura

- [Flujo Onion](onion_flow.md) — Router → Controller → Repository → DataSource → Collection → MongoDB
- [Versionado](versioning.md) — Organización v1/v2 en api, repos y collections

## Orquestación de procesos

- [Pipeline-Steps](pipeline_steps.md) — Contexto compartido, pasos independientes, transacción y resultado final (lógica de orquestación; el CLI no genera los steps)

## Decisiones de negocio

- [Policy Object](policy_object.md) — Decisiones y validaciones puras en `core/policies/` con retornos tipados (`bool`, `Enum`, `T | None`, objeto compuesto o `PolicyDecision`)

## Errores

- [Contrato de Errores de Dominio](error_contract.md) — `detail`/`code`/`reason` y códigos estables para clientes, sin mapeo por HTTP status

## Capas

- [Patrón Router](router_pattern.md) — 5 endpoints CRUD por entidad
- [Patrón Controller](controller_pattern.md) — DI del Repository y manejo de 404
- [CRUD en Repository](repository_crud.md) — Create/Read/Update/Delete estándar
- [Capa DataSource](datasource_layer.md) — Capa delgada dict-to-dict
- [CRUD en Collection](collection_crud.md) — MongoDB CRUD con soft delete

## Modelos y respuestas

- [Patrón de Modelos](model_pattern.md) — Base/Create/Update/InDb
- [ListResponse](list_response.md) — Respuesta genérica de listas con count

## Persistencia

- [Multi-tenant DB per tenant](multi_tenant_db_per_tenant.md) — ContextVar, middleware `X-Servin`, resolución de DB y `BaseMongoCollection` con cache por tenant
- [Activación de un Servin](servin_activation.md) — Contrato EdDSA del Service Manager, CoreSettings, provisioning idempotente y `servin-status`
- [Soft Delete](soft_delete.md) — isDeleted en todas las entidades
- [Timestamps](timestamps.md) — createdAt/updatedAt como Unix ms
- [Búsqueda por Texto](search_pattern.md) — searchPrefixes + $text index
- [Transacciones MongoDB](mongo_transactions.md) — Atomicidad con session.start_transaction()
- [Counter Manager](counter_manager.md) — Correlativos atómicos con $inc + upsert

## Infraestructura

- [API Keys](api_keys.md) — Generación con prefijo, almacenamiento por hash SHA-256, scopes, expiración y dependencia FastAPI
- [Singleton](singleton.md) — Singleton en DataSources y Collections
- [Cableado de Dependencias](di_wiring.md) — DI manual por constructor
- [Manejo de Excepciones](exception_handling.md) — Jerarquía de excepciones + handler global
- [Telegram Service](telegram_service.md) — Envío asíncrono de alertas con httpx, fail-safe y separación AppNotifier → TelegramService

## CLI

- [Comandos Onion CLI para Python/FastAPI](cli_commands.md) — Referencia de comandos onion para backend
- [Comandos Onion CLI para Flutter/Dart](../../../frontend/flutter_dart/patterns/cli_commands_flutter.md) — Referencia de comandos onion para frontend
