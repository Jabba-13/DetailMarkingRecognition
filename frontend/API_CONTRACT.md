# API Contract

Клиент ожидает:
- POST /auth/login — {username, password} → {access_token, refresh_token, ...}
- POST /auth/refresh — {refresh_token} → {access_token, refresh_token, ...}
- POST /auth/logout — {refresh_token} → {message}
- GET /field-classes → {items: [{id, name}], unknown_class_id}
- POST /recognitions — multipart/photo → {recognition_id, image, detected_fields}
- POST /recognitions/{id}/confirm — {confirmed, verified_fields} → {recognition_id, photo_id, status, created_at}

## Формат ошибок
{"error": {"code": "...", "message": "...", "details": []}}

Если FastAPI возвращает {"detail": {"error": {...}}} — поправить
ApiException.fromDioException (читать detail.error).