# Frontend

Дашборд для мониторинга цен. Рекомендуемый стек: **React + Vite + Chart.js**.

## Статус

Фронтенд — Этап 3. На данном этапе API полностью готово, можно использовать:
- [Swagger UI](http://localhost:8000/docs) — встроенная документация
- Любой REST-клиент (Postman, Bruno)

## Рекомендуемая структура React-приложения

```
frontend/
├── src/
│   ├── api/          # axios/fetch wrappers → /api/...
│   ├── components/
│   │   ├── PriceChart.jsx      # Chart.js линейный график (hollyshop vs конкуренты)
│   │   ├── ProductTable.jsx    # Таблица товаров с текущими ценами
│   │   ├── MatchingPanel.jsx   # Интерфейс матчинга (fuzzy suggestions + confirm)
│   │   └── AlertForm.jsx       # Форма настройки алертов
│   ├── pages/
│   │   ├── Dashboard.jsx
│   │   ├── Products.jsx
│   │   ├── Competitors.jsx
│   │   └── Matches.jsx
│   └── App.jsx
├── package.json
└── vite.config.js
```

## Быстрый старт

```bash
cd frontend
npm create vite@latest . -- --template react
npm install chart.js react-chartjs-2 axios react-router-dom
npm run dev
```

## Ключевые API endpoints

| Endpoint | Описание |
|---|---|
| `GET /api/products/` | Каталог hollyshop |
| `GET /api/competitors/` | Список конкурентов |
| `GET /api/matches/suggest/{product_id}` | Fuzzy-предложения для матчинга |
| `GET /api/prices/chart/{product_id}?days=30` | Данные для графика |
| `GET /api/prices/export/{product_id}` | Скачать CSV |
| `POST /api/matches/` | Создать матч вручную (по URL) |
| `PATCH /api/matches/{id}/confirm` | Подтвердить/отклонить fuzzy-матч |
| `POST /api/alerts/` | Создать алерт |

Полная документация: http://localhost:8000/docs
