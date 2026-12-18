# Демонстрация работы my_llm_service (GigaChat)

Запуск: `python main.py` (сервер http://127.0.0.1:5057)

## 1. Проверка здоровья
```json
{"status":"ok"}
```

## 2. Успешный запрос
```bash
curl -s -X POST http://localhost:5057/chat -H "Content-Type: application/json" -d '{"message": "Сколько будет 2+2?"}'
```
```json
{"response":"4"}
```

## 3. Повторный запрос — ответ из кеша
```json
{"response":"4"}
```

## 4. Сценарий суммаризации
```json
{"response":"Светит солнце, небо голубое, погода теплая."}
```

## 5. Ошибка валидации (пустое сообщение) → HTTP 400
```json
{"error": "Сообщение не может быть пустым"}
```

## 6. Статистика кеша (hit/miss)
```json
{"hit_rate":0.3333,"hits":1,"max_size":1000,"misses":2,"size":2}
```

## 7. Fallback при недоступности модели (эмуляция сетевой ошибки)
```
$ ./venv/bin/python -m pytest tests/test_api.py::test_chat_fallback_on_offline -q
.                                                                        [100%]
1 passed in 0.46s
```

Ответ при недоступности модели: `{"error": "Сервис временно недоступен, попробуйте позже.", "fallback": true}` (HTTP 503).
