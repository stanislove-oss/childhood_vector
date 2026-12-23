# Вектор детства

Приложение для родителей детей 4–6 лет. Семья выбирает навык, подбирает игры и места для выходных, отмечает занятия и отслеживает недельные цели.

[Архитектура](docs/architecture.md) · [Схема экранов](docs/path-v4.svg) · [Макет для браузера](app/static/family/demo.html) · [Каталог игр 4.2](app/static/family/catalog.html)

Автономный макет открывается локально с демонстрационными данными. Для сохранения прогресса в PostgreSQL и поиска адресов нужен сервер.

![Экраны пилота](docs/screens/application.png)

| Адрес | Что открывается |
|---|---|
| `/` | Уведомление о запуске, список ожидания, вход в приложение |
| `/app` | Два кольца прогресса, 15 навыков, 600 игр, досуг и профиль |
| `/app#settings` | Район или адрес, возраст, транспорт, бюджет и лимит времени |
| `/app#example` | Отдельный пример из макета с условными площадками, ценами и отзывами |
| `/app#profile` | Профиль семьи, регистрация и вход |
| `/app#forgot` | Восстановление пароля при подключённой почте |
| `/docs` и `/health` | Описание API и проверка готовности приложения |

## Локальный запуск с Docker Compose

Требуется Docker с Compose v2. Для первой сборки нужен доступ к интернету. Команды выполняются из корня проекта.

```bash
docker compose -f compose.dev.yaml up --build --wait
```

Сервис доступен на [главной странице](http://127.0.0.1:3000/) и по адресу [`/app`](http://127.0.0.1:3000/app). В [`/health`](http://127.0.0.1:3000/health) поля `ok`, `database` и `games` должны иметь значения `true`, `postgresql` и `600`. Поле `cards` включает домашние занятия из прежнего каталога.

Остановка с сохранением данных

```bash
docker compose -f compose.dev.yaml stop
```

Порт приложения задаётся переменной `VECTOR_PORT` (по умолчанию `3000`). Для диагностики используйте `docker compose -f compose.dev.yaml logs --tail 50`.

В `compose.dev.yaml` приложение работает с локальным справочником и формулой без ключей API. База доступна через Unix-сокет. Тома проекта `vector-local` отделены от серверной установки. При смене конфигурации остановите локальный экземпляр. Автоматического переноса данных между установками нет.

## Локальный запуск с ключами провайдеров или прежней базой

Команды ниже приведены для Bash. При переходе с `vector.db` сначала выполните [перенос SQLite](docs/deploy.md#переход-с-sqlite).

```bash
cp -n .env.example .env
chmod 600 .env
openssl rand -hex 32
```

В `.env` укажите случайный `POSTGRES_PASSWORD`. Для выгрузки заявок сгенерируйте отдельный `ADMIN_TOKEN` повторным вызовом `openssl rand -hex 32`. Пустой токен отключает выгрузку. Подключение к PostgreSQL настраивает Compose.

```bash
docker compose -f compose.yaml -f compose.local.yaml up -d --build app
curl --fail http://127.0.0.1:3000/health
```

После запуска [`/health`](http://127.0.0.1:3000/health) должен вернуть `"ok":true` и `"database":"postgresql"`. Порт PostgreSQL доступен только в сети Compose.

По умолчанию почта отключена. Для проверки регистрации по коду добавьте `-f compose.mailpit.yaml` перед `up`. Письма появятся в [локальном ящике](http://127.0.0.1:8025/).

## Документация

- [Подтверждение почты, восстановление пароля и уведомление о запуске](docs/mail.md) — Mailpit и Unisender Go.
- [Нейросети и поиск адреса](docs/providers.md) — GigaChat, YandexGPT, DeepSeek, другие совместимые API и DaData.
- [Установка на сервере](docs/deploy.md) — резервные копии, импорт SQLite, журнал заявок и защищённый CSV.
- [Проверка карточек](docs/verified-venues.md) — правила публикации и снятия программ, [московский справочник](data/candidates/README.md).
- [Проверка ограничений и переходов](docs/audit.md), [сравнение моделей](docs/ranking-models.md) и [метрики ранжирования](bench/README.md).
- [Расчёт времени в пути](docs/routing-options.md).

## Разработка и тесты без Docker

Нужны Python 3.12 и доступные базы PostgreSQL 16. В локальном `.env` задайте `DATABASE_URL` для приложения. Для тестов используйте отдельную БД с правом создания схем.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r scripts/requirements-places.txt
python -m uvicorn app.main:app --reload --port 3000
```

Пример запуска в Bash с тестовой базой `vector_test`.

```bash
TEST_DATABASE_URL='postgresql://localhost/vector_test' python -m pytest -q
```

Тесты создают и удаляют временные схемы. Ответы платных сервисов заменены локальными данными.
