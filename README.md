# HollyShop Price Monitor

Система мониторинга цен конкурентов для [hollyshop.ru](https://hollyshop.ru) — ритейлера косметики.

## Возможности

- 🔍 Парсинг цен с goldapple.ru и letu.ru
- 🔗 Матчинг товаров конкурентов со своим каталогом (по URL, артикулу или нечёткому совпадению)
- 📈 История цен с графиками
- 🔔 Telegram-уведомления при изменении цены
- 🕐 Гибкое расписание: раз в час / раз в 4 часа / раз в день
- 🏗 Расширяемая архитектура — новый источник = один файл-адаптер
- 👥 Мультипользовательский режим (admin / viewer)

## Стек

| Слой | Технология |
|---|---|
| Парсинг | Python + Playwright |
| Планировщик | APScheduler |
| БД | PostgreSQL 16 |
| Бэкенд | FastAPI |
| Telegram бот | aiogram 3.x |
| Деплой | Docker Compose |

## Быстрый старт

```bash
git clone https://github.com/vlli81/Parser.git
cd Parser
cp .env.example .env
# Заполни .env (см. раздел Конфигурация)
docker compose up -d
```

API будет доступен на `http://localhost:8000/docs`

## Конфигурация (.env)

```env
# База данных
DATABASE_URL=postgresql+asyncpg://postgres:YOUR_PASSWORD@db:5432/hollyshop
POSTGRES_PASSWORD=YOUR_PASSWORD

# Telegram бот (получить у @BotFather)
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id

# Антикапча (capmonster.cloud)
CAPMONSTER_API_KEY=your_key

# Парсинг защищённых сайтов (для goldapple.ru)
# ZenRows: https://www.zenrows.com (нужен платный план с JS rendering)
ZENROWS_KEY=your_key

# Безопасность
SECRET_KEY=generate_with_openssl_rand_hex_32
```

## Структура проекта

```
hollyshop-parser/
├── scraper/
│   ├── core.py              # Планировщик, оркестрация
│   └── adapters/
│       ├── base.py          # Абстрактный адаптер
│       ├── goldapple.py     # Адаптер goldapple.ru
│       └── letu.py          # Адаптер letu.ru
├── matcher/
│   └── fuzzy.py             # Нечёткий матчинг (rapidfuzz)
├── db/
│   ├── database.py          # Async SQLAlchemy engine
│   └── models.py            # Модели БД
├── api/
│   ├── main.py              # FastAPI приложение
│   └── routes/              # Эндпоинты
├── bot/
│   └── alerts.py            # Telegram-бот для алертов
├── docker-compose.yml
├── Dockerfile
└── .env.example
```

## API

После запуска Swagger UI доступен на `http://localhost:8000/docs`

Основные эндпоинты:

| Метод | Путь | Описание |
|---|---|---|
| POST | `/api/competitors/` | Добавить конкурента |
| POST | `/api/competitors/{id}/products` | Добавить товар конкурента |
| POST | `/api/products/` | Добавить свой товар |
| POST | `/api/matches/` | Сматчить товары |
| GET | `/api/prices/history/{id}` | История цен |
| GET | `/api/prices/chart/{id}` | Данные для графика |

## Добавление нового источника

Создай файл `scraper/adapters/my_site.py`:

```python
from scraper.adapters.base import BaseAdapter, ProductData

class MySiteAdapter(BaseAdapter):
    adapter_name = "my_site"

    async def get_product_price(self, url: str) -> ProductData:
        # твоя логика парсинга
        return ProductData(url=url, name="...", price=999.0, is_available=True)
```

Затем добавь конкурента через API с `adapter_name = "my_site"`.

## Известные ограничения

### goldapple.ru

Сайт защищён **Cloudflare Bot Management** (агрессивный уровень).

- Playwright headless — блокируется
- CapMonster — не поддерживает данный тип защиты
- ScraperAPI free — недостаточно (нужен ultra_premium)
- **ZenRows** — работает, но требует платный план с JS rendering (~$49/мес)

Текущий адаптер использует ZenRows. Установи переменную `ZENROWS_KEY`.

### letu.ru

Менее агрессивная защита, адаптер работает через стандартный Playwright.

## Схема БД

```
products          — каталог hollyshop
competitors       — сайты конкурентов
competitor_products — товары конкурентов
product_matches   — связка своих и чужих товаров
price_history     — история цен (time-series)
alert_configs     — настройки уведомлений
users             — пользователи системы
```

## Деплой на VPS

```bash
# Ubuntu 22.04+, нужен Docker
curl -fsSL https://get.docker.com | sh
git clone https://github.com/vlli81/Parser.git
cd Parser
cp .env.example .env
nano .env  # заполни переменные
docker compose up -d
# Инициализация БД
docker compose exec api python3 -c "import asyncio,os; from db.database import init_db; asyncio.run(init_db(os.getenv('DATABASE_URL')))"
```

## Лицензия

MIT
