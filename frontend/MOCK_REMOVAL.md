# Удаление mock перед релизом

1. login_screen.dart — удалить `_mockLogin` и блок `if (kDebugMode)` с кнопкой.
2. recognition_api.dart — удалить `_mockResult`, `_isMock`, все `if (await _isMock())`.
3. token_storage.dart — удалить `mockPrefix`, `isMockMode()`.
4. Убрать проверки `startsWith(TokenStorage.mockPrefix)` во всех файлах:
   Get-ChildItem -Recurse lib -Filter *.dart | Select-String "mockPrefix"
5. flutter analyze && flutter run --dart-define=API_BASE_URL=http://<IP>:8000