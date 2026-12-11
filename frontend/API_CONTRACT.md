# Контракт backend

Базовый адрес клиента: `http://SERVER:PORT/api`.
Точные схемы и коды ответов доступны в `http://SERVER:PORT/docs`.

| Метод | Путь относительно базового адреса | Запрос | Ответ |
| --- | --- | --- | --- |
| POST | /auth/login | JSON: username, password | access_token, refresh_token, сроки действия и пользователь |
| POST | /auth/refresh | JSON: refresh_token | Новая пара токенов |
| POST | /auth/logout | JSON: refresh_token | message |
| GET | /field-classes | Bearer | items: [{id, name}], unknown_class_id |
| POST | /recognitions | Bearer, multipart-поле photo (JPEG/PNG) | recognition_id, expires_at, image: {width, height}, detected_fields |
| POST | /recognitions/{UUID}/confirm | Bearer, JSON: confirmed: true, verified_fields | recognition_id, photo_id, status, created_at |

`detected_fields`: `field_class_id`, `suggested_text` (строка или null),
`polygon` (список пар координат).

`verified_fields`: `field_class_id`, `confirmed_text` (непустая строка до
4096 символов), `polygon`. Передаётся полный список из 1–200 полей.
Полигон содержит 3–256 различных вершин, имеет ненулевую площадь,
не пересекает себя и находится в границах изображения.
Координаты — пиксели после EXIF-поворота. ID классов берутся из справочника.

Первое подтверждение возвращает 201, повтор с теми же данными — 200.
Изменение уже сохранённого результата возвращает 409.
Истёкший или недоступный пользователю временный результат возвращает 404.

Формат всех ошибок:

```json
{"error": {"code": "...", "message": "...", "details": []}}
```

На `401 ACCESS_TOKEN_EXPIRED` или `INVALID_ACCESS_TOKEN` клиент выполняет
один общий refresh и один повтор запроса с новым Bearer.
`401 INVALID_REFRESH_TOKEN` завершает локальную сессию.
`429 LOGIN_RATE_LIMITED` показывается с серверным `Retry-After`;
дополнительной блокировки пользователя на устройстве нет.
