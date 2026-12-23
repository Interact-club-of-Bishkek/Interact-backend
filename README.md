# Interact Club of Bishkek — Backend

Сервер для сайта [interact-club.kg](https://interact-club.kg) и внутренней CRM клуба: волонтёры, команды, баллы за активность, наборы, проекты и Telegram-бот.

**Стек:** Python 3.11 · Django 5.1 · Django REST Framework · JWT · PostgreSQL 14 · Docker · Nginx

---

## Содержание

- [Возможности](#возможности)
- [Структура проекта](#структура-проекта)
- [Быстрый старт (Docker)](#быстрый-старт-docker)
- [Локальная разработка без Docker](#локальная-разработка-без-docker)
- [Переменные окружения](#переменные-окружения)
- [Тесты и проверки](#тесты-и-проверки)
- [Роли и права](#роли-и-права)
- [API](#api)
- [Деплой](#деплой)

---

## Возможности

- **Волонтёры:** регистрация, вход по JWT, личный кабинет, выбор желаемых направлений.
- **Баллы и активность:** волонтёры отправляют отчёты, кураторы и тимлидеры их проверяют, баллы пересчитываются автоматически. Есть штрафы и жёлтые карточки.
- **Команды и направления:** заявки в команды с анкетами и файлами, распределение волонтёров по направлениям, мини-команды, задачи по спонсорам.
- **Наборы:** анкеты набора, канбан заявок, выгрузка списков в PDF и Excel.
- **Публичный сайт:** проекты, архив, команда, FAQ, партнёры, sitemap.
- **Приложение на телефон (PWA):** волонтёры и кураторы ставят кабинет на экран «Домой» (`interact/pwa.py`, `static/js/pwa.js`, `templates/pwa/`). На публичных страницах установка не предлагается. Страницы и ответы API на телефоне не сохраняются.
- **ИИ-помощник** (`/api/chat/`): отвечает на вопросы по `rules.pdf`, актуальным проектам и составу команды. Работает через Groq и ограничен по частоте запросов.
- **Журнал действий** в админке и **Telegram-бот** (мафия, крокодил, заявки волонтёров).

## Структура проекта

```text
.
├── interact/          # Настройки Django, корневые URL, общие permissions
├── users/             # Волонтёры, авторизация, баллы, наборы, ИИ-чат, PDF/Excel
├── commands/          # Команды и заявки в них
├── directions/        # Направления волонтёров и проектов
├── projects/          # Проекты, страницы сайта, команда, FAQ, партнёры
├── teatre/            # Бронирование мест на спектакль
├── logs/              # Журнал действий в админке
├── custom_admin/      # Кастомные страницы админки
├── telegram_bot/      # Telegram-бот (отдельный контейнер)
├── templates/         # HTML-шаблоны сайта и панелей
├── static/            # CSS, JS, картинки
├── nginx/             # Конфиги Nginx (default.conf — локально, prod.conf — с SSL)
├── Dockerfile
├── docker-compose.yml
└── entrypoint.sh      # Ждёт базу, применяет миграции, собирает статику, запускает Gunicorn
```

## Быстрый старт (Docker)

```bash
git clone https://github.com/Interact-club-of-Bishkek/Interact-backend.git
cd Interact-backend
cp .env.example .env        # и заполните значения
docker compose up -d --build
```

Сайт откроется на http://localhost. Миграции и `collectstatic` контейнер выполнит сам при старте.

Создать администратора:

```bash
docker compose exec backend python manage.py createsuperuser
```

Контейнеры: `db` (PostgreSQL), `backend` (Django + Gunicorn), `nginx`. Бот закомментирован в `docker-compose.yml` и включается отдельно.

## Локальная разработка без Docker

Понадобятся Python 3.11 и запущенный PostgreSQL.

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env              # DB_HOST=localhost, DEBUG=True
python manage.py migrate
python manage.py runserver
```

## Переменные окружения

Все настройки читаются из `.env`. Шаблон лежит в [`.env.example`](.env.example).

| Переменная | Обязательна | Описание |
| --- | --- | --- |
| `SECRET_KEY` | да | Секретный ключ Django |
| `DEBUG` | нет | `True` для разработки, по умолчанию `False` |
| `DJANGO_ALLOWED_HOSTS` | нет | Домены через запятую. По умолчанию домены interact-club.kg и localhost |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD` | да | Доступ к PostgreSQL. Те же значения использует контейнер `db` |
| `DB_HOST`, `DB_PORT` | да | `db` и `5432` в Docker |
| `GROQ_API_KEY` | для ИИ-чата | Ключ Groq |
| `AI_CHAT_RATE` | нет | Лимит ИИ-чата с одного IP, по умолчанию `30/hour` |
| `BOT_TOKEN` | для бота | Токен Telegram-бота |
| `BOT_API_TOKEN` | для бота | Общий секрет, с которым бот создаёт проекты через API (заголовок `X-Bot-Token`) |
| `DJANGO_API_BASE_URL` | для бота | Адрес API для бота, по умолчанию `http://backend:8000/api` |

## Тесты и проверки

Тесты работают на SQLite в памяти, так что PostgreSQL для них не нужен:

```bash
python manage.py test --settings=interact.settings_test
python manage.py check
```

Тестами покрыты права доступа: самоодобрение баллов, удаление чужих профилей, создание проектов и направлений, лимиты ИИ-чата. Также проверяются регистрация, вход и заявки в команды.

## Как считаются баллы

Баллы волонтёра хранятся в `Volunteer.point`. Это сумма **принятых** отчётов (`ActivitySubmission`):
`points_awarded`, если куратор вписал баллы вручную, иначе `баллы задания × количество`.
Штрафы и ручные корректировки тоже записываются как принятые отчёты (с минусом или плюсом).

Сумма пересчитывается автоматически при любом изменении отчёта, включая массовые операции.
Пересчитать всех волонтёров вручную:

```bash
docker compose exec backend python manage.py recalc_points
```

## Роли и права

| Роль | Что может |
| --- | --- |
| `volunteer` | Свой профиль, свои отчёты (статус и баллы менять не может), заявки в команды |
| `curator` | Проверка отчётов своего направления, журнал посещаемости |
| `teamlead` / лидер команды | Заявки и участники своей команды, проверка отчётов команды, штрафы |
| `bailiff_activity`, `bailiff_base`, `equity_officer` | Свои панели: активность, распределение по базам, эквити |
| `admin`, `president` | Всё: наборы, выгрузки, удаление волонтёров, направления, проекты |

Общие проверки ролей собраны в `interact/permissions.py`.

## API

Интерактивная документация доступна, когда сервер запущен:

- Swagger: `/swagger/`
- ReDoc: `/redoc/`

Авторизация: `POST /api/login/` возвращает `access` и `refresh`. Дальше передавайте заголовок `Authorization: Bearer <access>`.

## Деплой

1. На сервере в `docker-compose.yml` подключите `nginx/prod.conf` вместо `default.conf`. SSL-сертификаты берутся из `/etc/letsencrypt`.
2. `git pull && docker compose up -d --build`.
3. Миграции и статика применятся автоматически при старте контейнера `backend`.
