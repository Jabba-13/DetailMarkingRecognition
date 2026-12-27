"""Распознавание, подтверждение, история пользователя и выгрузка датасета."""

from html import escape
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.dependencies import current_user
from app.core.exceptions import ApiError, error_response
from app.schemas.auth import CurrentUser
from app.schemas.recognition import (
    ConfirmRecognition,
    ExportDatasetRequest,
    RecognitionHistory,
    RecognitionResult,
    SavedRecognition,
)

router = APIRouter(prefix="/recognitions", tags=["recognition"])
export_router = APIRouter(tags=["dataset"])


class DatasetFileResponse(FileResponse):
    """Временный ZIP удаляется и при завершении, и при обрыве скачивания."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            Path(self.path).unlink(missing_ok=True)


class RecognitionBodyLimit:
    """Ограничивает поток до multipart-парсера, включая запросы без Content-Length."""

    def __init__(self, app: ASGIApp, max_image_bytes: int):
        self.app = app
        self.max_body_bytes = max_image_bytes + 64 * 1024  # Заголовки и границы multipart.

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or not (
                scope["path"].rstrip("/") == "/api/recognitions"
                or (
                    scope["path"].startswith("/api/recognitions/")
                    and scope["path"].endswith("/confirm")
                )
            )
        ):
            return await self.app(scope, receive, send)
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_body_bytes:
                    raise ApiError(413, "IMAGE_TOO_LARGE", "Превышен размер фотографии")
            return message

        headers = dict(scope["headers"])
        try:
            length = int(headers.get(b"content-length", b"0"))
        except ValueError:
            length = 0
        if length > self.max_body_bytes:
            response = error_response(413, "IMAGE_TOO_LARGE", "Превышен размер фотографии")
            return await response(scope, receive, send)
        await self.app(scope, limited_receive, send)


@router.post("", response_model=RecognitionResult)
async def recognize(
    request: Request,
    response: Response,
    user: Annotated[CurrentUser, Depends(current_user)],
    photo: Annotated[UploadFile, File(description="Фотография маркировки: JPEG или PNG")],
):
    service = request.app.state.recognition
    try:
        content = await photo.read(service.settings.MAX_IMAGE_BYTES + 1)
    finally:
        await photo.close()
    response.headers["Cache-Control"] = "no-store"
    return await service.recognize(content, user.user_id)


@router.get("/history", response_model=RecognitionHistory)
def history(
    request: Request,
    response: Response,
    user: Annotated[CurrentUser, Depends(current_user)],
):
    """Последние пять подтверждённых распознаваний текущего пользователя."""
    response.headers["Cache-Control"] = "no-store"
    return request.app.state.recognition.get_history(user.user_id)


@router.post("/{recognition_id}/confirm", response_model=SavedRecognition, status_code=201)
def confirm(
    recognition_id: UUID,
    body: ConfirmRecognition,
    request: Request,
    response: Response,
    user: Annotated[CurrentUser, Depends(current_user)],
):
    result, created = request.app.state.saving.confirm(recognition_id, user.user_id, body)
    response.status_code = 201 if created else 200
    response.headers["Cache-Control"] = "no-store"
    return result


@export_router.get("/export_dataset", response_class=HTMLResponse, include_in_schema=False)
def export_page(request: Request):
    config = request.app.state.exporter.settings
    page = EXPORT_PAGE.replace("{{timezone}}", escape(config.EXPORT_TIMEZONE))
    return HTMLResponse(
        page, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
    )


@export_router.post(
    "/export_dataset",
    response_class=FileResponse,
    responses={200: {"content": {"application/zip": {}}, "description": "Архив датасета"}},
)
def export_dataset(
    body: ExportDatasetRequest,
    request: Request,
    user: Annotated[CurrentUser, Depends(current_user)],
):
    exporter = request.app.state.exporter
    result = exporter.build(body)
    return DatasetFileResponse(
        result.path,
        media_type="application/zip",
        filename=f"dataset_{body.date_from}_{body.date_to}.zip",
        headers={"Cache-Control": "no-store", "X-Export-Samples": str(result.sample_count)},
    )


EXPORT_PAGE = """<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Выгрузка датасета</title><style>
* { box-sizing: border-box } body { margin: 0; background: #f3f5f8; color: #17283b; font: 16px system-ui, sans-serif }
main { max-width: 640px; margin: 8vh auto; padding: 32px; border-radius: 16px; background: white; box-shadow: 0 8px 32px #17283b12 }
h1 { margin-top: 0; font-size: 28px } p { line-height: 1.6 } label { display: block; margin-top: 18px }
input, button { width: 100%; padding: 12px; margin-top: 8px; border-radius: 8px; font: inherit }
input { border: 1px solid #bec8d4 } button { cursor: pointer; border: 0; background: #175cd3; color: white }
button:disabled { opacity: .6; cursor: wait } #logout { background: #e8edf5; color: #17283b }
.dates { display: grid; grid-template-columns: 1fr 1fr; gap: 16px } #message { white-space: pre-wrap; overflow-wrap: anywhere }
[hidden] { display: none !important } @media(max-width: 680px) { main { margin: 20px; padding: 24px } .dates { grid-template-columns: 1fr } }
</style></head><body><main><h1>Выгрузка датасета</h1>
<p>Фотографии и разметка подтверждённых результатов за выбранный период.</p>
<form id="loginForm"><h2>Вход</h2><label>Корпоративный логин<input id="username" autocomplete="username" required></label>
<label>Пароль<input id="password" type="password" autocomplete="current-password" required></label>
<button id="loginButton">Войти</button></form>
<section id="exportSection" hidden><p id="account"></p><form id="exportForm">
<div class="dates"><label>С какого числа<input type="date" id="dateFrom" required></label>
<label>По какое число<input type="date" id="dateTo" required></label></div>
<p>Обе даты включаются. Часовой пояс: <strong>{{timezone}}</strong>.<br>Все подтверждённые образцы.</p>
<button id="downloadButton">Скачать ZIP</button></form><button id="logout" type="button">Выйти</button></section>
<p id="message" role="status" aria-live="polite"></p>
<script>
const byId = id => document.getElementById(id);
const message = text => { byId('message').textContent = text; };
let tokens = null;
function getDeviceId() {
  const key = 'dmr_device_id';
  let id = localStorage.getItem(key);
  if (!id || !/^[0-9a-f]{64}$/.test(id)) {
    id = Array.from(crypto.getRandomValues(new Uint8Array(32)), byte => byte.toString(16).padStart(2, '0')).join('');
    localStorage.setItem(key, id);
  }
  return id;
}
function clearSession() {
  tokens = null; byId('loginForm').hidden = false; byId('exportSection').hidden = true;
}
async function errorMessage(response) {
  const body = await response.json().catch(() => null);
  return body?.error?.message || `Ошибка сервера (${response.status})`;
}
async function postJson(url, body, access = null) {
  const headers = {'Content-Type': 'application/json'};
  if (access) headers.Authorization = `Bearer ${access}`;
  return fetch(url, {method: 'POST', headers, body: JSON.stringify(body), cache: 'no-store'});
}
byId('loginForm').addEventListener('submit', async event => {
  event.preventDefault(); byId('loginButton').disabled = true; message('Выполняется вход…');
  try {
    const response = await postJson('/api/auth/login', {username: byId('username').value, password: byId('password').value, device_id: getDeviceId()});
    if (!response.ok) throw new Error(await errorMessage(response));
    tokens = await response.json(); byId('password').value = '';
    byId('account').textContent = `Вы вошли как ${tokens.ad_login}`;
    byId('loginForm').hidden = true; byId('exportSection').hidden = false; message('Выберите период выгрузки.');
  } catch (error) { message(error.message); }
  finally { byId('loginButton').disabled = false; }
});
byId('exportForm').addEventListener('submit', async event => {
  event.preventDefault();
  if (byId('dateFrom').value > byId('dateTo').value) { message('Начало периода не может быть позже окончания.'); return; }
  if (!tokens) { clearSession(); return; }
  const activeTokens = tokens;
  byId('downloadButton').disabled = true; byId('logout').disabled = true; message('Собирается архив. Дождитесь окончания выгрузки…');
  try {
    const body = {date_from: byId('dateFrom').value, date_to: byId('dateTo').value};
    let response = await postJson('/api/export_dataset', body, activeTokens.access_token);
    if (response.status === 401) {
      const error = await response.clone().json().catch(() => null);
      if (error?.error?.code === 'ACCESS_TOKEN_EXPIRED') {
        const refreshed = await postJson('/api/auth/refresh', {refresh_token: activeTokens.refresh_token});
        if (!refreshed.ok) { if (refreshed.status === 401) clearSession(); throw new Error(await errorMessage(refreshed)); }
        tokens = await refreshed.json();
        response = await postJson('/api/export_dataset', body, tokens.access_token);
      }
    }
    if (!response.ok) { if (response.status === 401) clearSession(); throw new Error(await errorMessage(response)); }
    const blob = await response.blob(); const url = URL.createObjectURL(blob);
    const link = document.createElement('a'); link.href = url;
    link.download = `dataset_${body.date_from}_${body.date_to}.zip`; document.body.appendChild(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    message(`Архив готов. Образцов: ${response.headers.get('X-Export-Samples')}.`);
  } catch (error) { message(error.message); }
  finally { byId('downloadButton').disabled = false; byId('logout').disabled = false; }
});
byId('logout').addEventListener('click', async () => {
  const refresh = tokens?.refresh_token; clearSession();
  if (refresh) {
    try { const response = await postJson('/api/auth/logout', {refresh_token: refresh});
      message(response.ok ? 'Вы вышли из системы.' : 'Локальный сеанс закрыт. Сервер не подтвердил выход.');
    } catch { message('Локальный сеанс закрыт. Сервер недоступен.'); }
  }
});
</script></main></body></html>"""
