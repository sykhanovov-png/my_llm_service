# my_llm_service

LLM-сервис на **Flask** с интеграцией **GigaChat** (Sber): генерация ответов через GigaChat API
с OAuth-аутентификацией, TTL-кешем, ретраями с экспоненциальной задержкой, fallback-ответом,
пост-обработкой и структурированным JSON-логированием.

## Архитектура (pipeline)

Сервис реализован как последовательные слои:

1. **UI / HTTP-эндпоинт** — Flask Blueprint (`POST /chat`).
2. **API-слой** — валидация входных данных (обязательные поля, тип, ограничение длины).
3. **Бизнес-логика** — выбор сценария (`chat`, `summarize`) и оркестрация слоёв.
4. **Prompt builder** — формирование системной инструкции и пользовательского запроса.
5. **Вызов LLM** — GigaChat с таймаутом, ретраями (экспоненциальная задержка) и fallback.
6. **Пост-обработка** — очистка ответа и проверка, что он не пустой.
7. **Формирование ответа** — JSON для пользователя.

```mermaid
flowchart LR
    UI[POST /chat] --> API[Валидация]
    API --> BL[Бизнес-логика / сценарий]
    BL --> P[Prompt builder]
    P --> C{Кеш}
    C -->|HIT| R[Ответ]
    C -->|MISS| LLM[GigaChat + retry + fallback]
    LLM --> PP[Пост-обработка]
    PP --> R
```

## Структура

```
my_llm_service/
├── api/
│   └── routes.py          # Flask Blueprint: POST /chat, GET /health, GET /cache/stats
├── services/
│   ├── generation.py      # бизнес-логика: сценарий → кеш → LLM → пост-обработка
│   └── postprocessing.py  # очистка и валидация ответа
├── llm/
│   ├── prompts.py         # сценарии и сборка промптов
│   └── provider.py        # GigaChatProvider: OAuth-токен, retry, timeout, fallback
├── cache/
│   └── backend.py         # TTLCache — in-memory кеш с TTL и статистикой
├── config/                # конфигурация (YAML + загрузчик)
│   ├── config.yaml        # значения по умолчанию
│   └── loader.py          # загрузка YAML + переменных окружения
├── tests/                 # автотесты (pytest)
├── security.py            # API-ключ и rate limiting
├── config (пакет)         # from config import settings
├── logger_config.py       # структурированное JSON-логирование
├── main.py                # точка входа (Flask)
├── requirements.txt
├── test_report.md         # чек-лист и результаты тестирования
├── demo.md                # демонстрация работы (транскрипты ответов)
├── .env                   # секреты и переопределения (не коммитится)
└── README.md
```

## Быстрый старт

```bash
# 1. Виртуальное окружение
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 2. Настройте .env — укажите GIGA_CHAT_KEY
#    (получить ключ: https://developers.sber.ru/portalgigachat)

# 3. Запуск (одной командой)
python main.py
```

Сервер доступен по `http://127.0.0.1:5000` (по умолчанию). Для доступа извне задайте
`FLASK_HOST=0.0.0.0` (предпочтительно — через reverse proxy).

## Конфигурация

Значения по умолчанию лежат в [`config/config.yaml`](config/config.yaml) и могут быть
переопределены переменными окружения (`.env`).

| Параметр (YAML) | Переменная окружения | По умолчанию | Описание |
|---|---|---|---|
| `gigachat.key` | `GIGA_CHAT_KEY` | — | base64(`client_id:client_secret`) |
| `gigachat.access_token` | `GIGA_ACCESS_TOKEN` | — | прямой токен (обход OAuth) |
| `gigachat.scope` | `GIGA_SCOPE` | `GIGACHAT_API_PERS` | OAuth scope |
| `gigachat.model` | `GIGA_MODEL` | `GigaChat` | модель |
| `gigachat.temperature` | `LLM_TEMPERATURE` | `0.7` | температура |
| `gigachat.max_tokens` | `LLM_MAX_TOKENS` | `2048` | максимум токенов |
| `gigachat.timeout` | `LLM_TIMEOUT` | `10` | таймаут вызова, сек |
| `llm.max_retries` | `LLM_MAX_RETRIES` | `3` | число попыток (2–3) |
| `llm.retry_base_delay` | `LLM_RETRY_DELAY` | `1` | база экспоненциального backoff, сек |
| `cache.ttl` | `CACHE_TTL` | `600` | время жизни кеша, сек (10 минут) |
| `cache.max_size` | `CACHE_MAX_SIZE` | `1000` | максимум записей в кеше (0 = без лимита) |
| `logging.json` | `LOG_JSON` | `true` | структурированные JSON-логи |
| `server.host` | `FLASK_HOST` | `127.0.0.1` | адрес прослушивания |
| `server.port` | `FLASK_PORT` | `5000` | порт |
| `server.env` | `FLASK_ENV` | `production` | `development` включает debug |
| `server.max_content_length` | `MAX_CONTENT_LENGTH` | `16384` | лимит размера тела запроса, байт |
| `security.api_key` | `API_KEY` | — | если задан, требуется заголовок `X-API-Key` |
| `security.rate_limit` | `RATE_LIMIT` | `60` | запросов на окно (0 = без лимита) |
| `security.rate_window` | `RATE_WINDOW` | `60` | окно rate limit, сек |

## Безопасность

- **Безопасные значения по умолчанию**: сервер слушает `127.0.0.1`, `FLASK_ENV=production`
  (debug выключен).
- **Аутентификация**: если задан `API_KEY`, запросы к `/chat` требуют заголовок
  `X-API-Key` (сравнение с постоянным временем); иначе — `401`.
- **Rate limiting**: не более `RATE_LIMIT` запросов за `RATE_WINDOW` секунд с одного IP;
  превышение — `429`.
- **Ограничение размера запроса**: `MAX_CONTENT_LENGTH` (16 КБ) → превышение даёт `413`.
- **Защита кеша**: ограничение размера (`CACHE_MAX_SIZE`) с вытеснением; кеш потокобезопасен.
- **Секреты не логируются**; файл логов создаётся с правами `0600`.
- **Ошибки не раскрывают детали**: клиенту — обобщённое сообщение, детали — в лог.
- **TLS**: не отключайте `GIGA_VERIFY_SSL`; при отключении выводится предупреждение.
- При старте логируются предупреждения о небезопасной конфигурации (debug, `0.0.0.0`,
  отсутствие `API_KEY`, отключённый TLS).

Пример защищённого запуска:

```bash
API_KEY=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))') \
FLASK_HOST=127.0.0.1 FLASK_ENV=production \
python main.py
```

Запрос с ключом:

```bash
curl -s -X POST http://127.0.0.1:5000/chat \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{"message": "Привет!"}'
```

## API

| Метод | Путь | Описание |
|---|---|---|
| POST | `/chat` | Генерация ответа |
| GET | `/health` | Проверка работоспособности |
| GET | `/cache/stats` | Статистика кеша |

### POST /chat

**Request:**
```json
{
  "message": "Что такое GigaChat?",
  "scenario": "chat"
}
```

Поле `scenario` необязательно. Доступные сценарии: `chat` (по умолчанию), `summarize`.

**Response (200):**
```json
{ "response": "GigaChat — это нейросетевая модель, разработанная компанией Sber..." }
```

**Response (400) — ошибка валидации:**
```json
{ "error": "Сообщение не может быть пустым" }
```

**Response (503) — модель недоступна (fallback):**
```json
{ "error": "Сервис временно недоступен, попробуйте позже.", "fallback": true }
```

### Правила валидации

- тело запроса — валидный JSON;
- поле `message` обязательно, тип `str`, не пустое после `strip()`;
- длина `message` ≤ 1000 символов;
- `scenario` (если задан) должен входить в список доступных.

## Кеширование

- Реализация: in-memory [`TTLCache`](cache/backend.py) с настраиваемым TTL (по умолчанию 10 минут).
- **Ключ кеша** учитывает: текст запроса, системный промпт (сценарий), модель,
  температуру и `max_tokens`.
- Логируются события `cache_hit` / `cache_miss` / `cache_store`.
- Статистика: `GET /cache/stats` → `{ "hits", "misses", "hit_rate", "size" }`.

## Устойчивость

- Все внешние вызовы (NGW OAuth, GigaChat API) имеют таймаут.
- Ретраи (по умолчанию 3 попытки) с **экспоненциальной** задержкой
  `base * 2^(attempt-1)` (ограничена сверху `retry_max_delay`). Повтор только для
  временных ошибок (timeout, `ConnectionError`, 5xx) и `401` (обновление токена).
- Fallback-ответ при недоступности модели — `{"error": ..., "fallback": true}`, HTTP 503.
- Ошибки валидации ввода → HTTP 400 с понятным сообщением.
- Ошибки парсинга ответа модели (невалидный JSON, отсутствие `choices`/`content`) → `LLMError`.

## Логирование

Структурированные логи в формате JSON в консоль и файл `app.log` (ротация 5 × 5 МБ).
Каждый этап pipeline логируется с длительностью в миллисекундах:

```json
{"timestamp": "2026-12-18T11:40:02", "level": "INFO", "logger": "my_llm_service", "message": "stage:llm_call", "stage": "llm_call", "duration_ms": 812.4, "model": "GigaChat"}
{"timestamp": "2026-12-18T11:40:02", "level": "INFO", "logger": "my_llm_service", "message": "cache_miss", "cache_key": "llm:9f2c...", "stats": {"hits": 0, "misses": 1, "hit_rate": 0.0, "size": 0}}
```

Отключить JSON-формат можно через `LOG_JSON=false`.

## Тестирование

```bash
./venv/bin/python -m pytest tests -q
```

Покрываются: кеш и его TTL/статистика, сценарии промптов, пост-обработка,
экспоненциальный backoff и парсинг ответа провайдера, а также API-валидация,
кеш-хит при повторном запросе и fallback при недоступности модели.

Чек-лист ручных проверок — в [`test_report.md`](test_report.md).

## Тестирование через curl

```bash
# Успешный запрос
curl -X POST http://localhost:5000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "Привет!"}'

# Сценарий суммаризации
curl -X POST http://localhost:5000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "Длинный текст для резюме...", "scenario": "summarize"}'

# Пустое сообщение → 400
curl -X POST http://localhost:5000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": ""}'

# Слишком длинное сообщение → 400
curl -X POST http://localhost:5000/chat \
  -H "Content-Type: application/json" \
  -d "{\"message\": \"$(python3 -c 'print("x" * 1001)')\"}"

# Проверка здоровья
curl http://localhost:5000/health

# Статистика кеша
curl http://localhost:5000/cache/stats
```

## Ручная проверка (пошагово)

```bash
# 0. Окружение
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# 1. Автотесты
./venv/bin/python -m pytest tests -q

# 2. Запуск сервера (одной командой), по умолчанию http://127.0.0.1:5000
python main.py

# --- дальнейшие команды выполнять в другом терминале ---

# 3. Проверка здоровья
curl -s http://localhost:5000/health

# 4. Успешный запрос (читаемый русский текст, без \uXXXX)
curl -s -X POST http://localhost:5000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "Расскажи в двух предложениях, что такое GigaChat."}'

# 5. Повторный идентичный запрос → ответ из кеша
curl -s -X POST http://localhost:5000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "Расскажи в двух предложениях, что такое GigaChat."}'

# 6. Сценарий суммаризации
curl -s -X POST http://localhost:5000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "Москва — столица России. Крупный мегаполис.", "scenario": "summarize"}'

# 7. Ошибка валидации: пустое сообщение → 400
curl -s -w "\n[%{http_code}]\n" -X POST http://localhost:5000/chat \
  -H "Content-Type: application/json" -d '{"message": ""}'

# 8. Ошибка валидации: слишком длинное сообщение → 400
curl -s -w "\n[%{http_code}]\n" -X POST http://localhost:5000/chat \
  -H "Content-Type: application/json" \
  -d "{\"message\": \"$(python3 -c 'print("x" * 1001)')\"}"

# 9. Неизвестный сценарий → 400
curl -s -w "\n[%{http_code}]\n" -X POST http://localhost:5000/chat \
  -H "Content-Type: application/json" -d '{"message":"привет","scenario":"nope"}'

# 10. Статистика кеша (hit/miss)
curl -s http://localhost:5000/cache/stats

# 11. Fallback при недоступности модели (эмуляция сетевой ошибки автотестом)
./venv/bin/python -m pytest tests/test_api.py::test_chat_fallback_on_offline -q

# 12. Проверка читаемости кириллицы: число \uXXXX-экранирований в ответе (должно быть 0)
curl -s -X POST http://localhost:5000/chat -H "Content-Type: application/json" \
  -d '{"message":"Привет!"}' | grep -o -F '\u' | wc -l

# 13. Безопасность: без ключа → 401 (при заданном API_KEY)
curl -s -o /dev/null -w "no key: %{http_code}\n" -X POST http://localhost:5000/chat \
  -H "Content-Type: application/json" -d '{"message":"привет"}'

# 14. Безопасность: слишком большое тело → 413
curl -s -o /dev/null -w "too big: %{http_code}\n" -X POST http://localhost:5000/chat \
  -H "Content-Type: application/json" -H "X-API-Key: $API_KEY" \
  -d "{\"message\":\"x\",\"pad\":\"$(python3 -c 'print("y"*20000)')\"}"

# 15. Безопасность: превышение rate limit → 429 (при малом RATE_LIMIT)
for i in 1 2 3 4; do curl -s -o /dev/null -w "req$i: %{http_code}\n" -X POST \
  http://localhost:5000/chat -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" -d '{"message":"спам"}'; done
```

Ответы сервера отдаются в UTF-8 без `\uXXXX`-экранирования (в Flask включено
`app.json.ensure_ascii = False`), а системный промпт требует отвечать на русском
языке обычными буквами (кириллицей).

## GigaChat: получение ключа

1. Зарегистрируйтесь: https://developers.sber.ru/portal
2. Откройте GigaChat: https://developers.sber.ru/portalgigachat
3. Создайте приложение → скопируйте ключ (base64 `client_id:client_secret`)
4. Вставьте в `.env` как `GIGA_CHAT_KEY`

### Формат OAuth

```bash
curl -k -X POST https://ngw.devices.sberbank.ru:9443/api/v2/oauth \
  -H "Authorization: Basic <GIGA_CHAT_KEY>" \
  -H "RqUID: <uuid4>" \
  -d "scope=GIGACHAT_API_PERS"
```

Ответ: `{"access_token": "...", "expires_at": <unix_ms>}`

![0](docs/images/0.png)
![0](docs/images/01-success.png)
![0](docs/images/02_0-validation-error.png)
![0](docs/images/02_1-validation-error.png)
![0](docs/images/02_2-validation-error.png)
![0](docs/images/03_0-fallback.png)
![0](docs/images/03_1-fallback.png)
![0](docs/images/04_0-cache-hit.png)
![0](docs/images/04_1-cache-hit.png)
![0](docs/images/04_2-cache-hit.png)