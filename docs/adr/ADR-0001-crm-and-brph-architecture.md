# ADR-0001: Архитектура BrickRunner CRM (localhost → Telegram Mini App) и модуля BrickRunner Product Hunter (BRPH)

- **Статус:** Accepted
- **Дата:** 2026-12-16
- **Контекст:** Репозиторий `BrickRunner-CRM` содержит рабочий Telegram-бот на `aiogram 3` с SQLite-базой (`database/brickrunner.sqlite3`) для поиска расцветок кроссовок, очистки изображений (`rembg`/OpenCV) и генерации коллажей. Требуется поэтапно преобразовать проект в полноценную CRM (сначала на `localhost`, затем как Telegram Mini App), начав с первого модуля — **BrickRunner Product Hunter (BRPH)**.

## Решение

1. **Изоляция от legacy-бота на старте:**
   - Существующие `bot/`, `services/`, `database/brickrunner.sqlite3` не удаляются и не переписываются ломающим образом.
   - Новый функционал CRM/BRPH разрабатывается в модульном пакете `brph/` (и далее `crm_api/` + `web/`), взаимодействуя с существующими возможностями обработки фото/хэшей и базой магазина через явный интеграционный слой.

2. **Технологический стек:**
   - **Backend:** Python + FastAPI + Pydantic v2 (единый язык с текущим проектом, строгие контракты, `Decimal` для финансов и экономики, WebSocket/SSE для live-мониторинга).
   - **БД BRPH:** PostgreSQL + SQLAlchemy 2.0 (async) + Alembic (UUID PK, `JSONB`, UTC-даты, конкурентная работа воркеров).
   - **Очередь задач:** Redis + Dramatiq (приоритеты `P0–P3`, восстановление задач, лимит `max_parallel_sessions: 1`).
   - **Browser Agent Adapter:** абстрактный контракт `BrowserAgentAdapter` + конкретная реализация `AsideCLIAdapter` поверх установленного `/Users/macbookairdmitri/.local/bin/aside` (`aside exec`, `aside session resume|stop`, `--permission guard`, `--profile`).
   - **Frontend (следующие этапы):** React + TypeScript + Vite + Tailwind CSS + `@telegram-apps/sdk-react` (запуск на `localhost`, затем обёртка в Telegram Mini App с валидацией `initData`).

3. **Категории и тематика:**
   - Вместо жёсткой фиксации одной категории поддерживаются выбираемые пользователем категории: `shoes` (обувь), `clothing` (одежда), `accessories` (аксессуары) и `theme` (пользовательская тематика/ниша) с индивидуальными порогами маржи и правилами `Compliance Engine`.

4. **Безопасность и политика по CAPTCHA:**
   - Вся информация со страниц Avito, 1688 и Taobao обрабатывается как недоверенные данные (изоляция от системных инструкций).
   - Внедряется проверка URL/доменов (allowlist маркетплейсов + блок SSRF на локальные/приватные сети) и редактирование секретов в логах.
   - Автоматический обход или решение CAPTCHA **запрещены**. При появлении CAPTCHA/блокировки/запроса верификации `AsideCLIAdapter` переводит задачу в статус `NEEDS_HUMAN_INTERVENTION`, сохраняет `session_id` и скриншот, уведомляет владельца для ручного прохождения в браузере, после чего задача возобновляется через `aside session resume <session_id>`.

## Последствия

- Позволяет безопасно развивать CRM и BRPH поэтапно (Phase 0 → Phase 7) с полной покрываемостью тестами и приёмкой каждого релиза.
- Требует наличия PostgreSQL и Redis для запуска полной очереди и хранилища на этапе Phase 1+.
