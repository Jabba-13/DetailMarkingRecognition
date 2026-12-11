# Бэкенд и инференс маркировки

## Какие модели использовать

| Назначение | Модель / файл | Состояние |
|---|---|---|
| Детекция обычных строк для первого прототипа | `models/finetuned_metal_v12/PP-OCRv5_mobile_det/` | Уже дообучена, проверена на CPU; классы полей не выдаёт |
| Чтение текста | `models/finetuned_metal_v12/cyrillic_PP-OCRv5_mobile_rec/` | Уже дообучена, проверена на CPU; читает кириллицу и цифры |
| Детекция полей с повёрнутыми рамками | YOLO11n OBB → `results/yolo/export/best.pt` из нового Kaggle-запуска | Полное обучение ещё предстоит |

Для каждого Paddle-экспорта нужны вместе `inference.json`, `inference.pdiparams`
и `inference.yml`. Не переименовывать классы, не менять словарь распознавателя.
Файлы из `models/yolo/` — начальные предобученные веса; веса из
`output/yolo18_checks/` — технические тесты. Они не являются готовым детектором полей.
`scripts/field_detector.py` — предыдущий кастомный DB-эксперимент, для нового
прототипа его подключать не требуется.

Проверка старой пары выполнена на одном диагностическом заводском снимке,
использовавшемся при разработке. Это демонстрация работоспособности, а не
независимая оценка заводской точности. Значения этой маркировки не распространять.

## Быстрый запуск уже готового OCR

Рабочее окружение: Python 3.12, `paddlepaddle==3.2.1`, `paddleocr==3.3.2`,
`paddlex==3.3.13`. Полный снимок зависимостей — `requirements-ocr.lock.txt`.
В существующем проекте используйте `.venv`; для переноса создайте отдельное окружение:

```bash
python3.12 -m venv .venv-ocr
.venv-ocr/bin/python -m pip install -r handoff/backend/requirements-ocr.txt
.venv-ocr/bin/python -X utf8 scripts/try_paddle_cpu.py photo.jpg --det-model-dir models/finetuned_metal_v12/PP-OCRv5_mobile_det --rec-model-dir models/finetuned_metal_v12/cyrillic_PP-OCRv5_mobile_rec --out output/demo --threads 2 --repeats 1
```

Windows: вместо `.venv-ocr/bin/python` — `.venv\Scripts\python.exe` для существующего
окружения либо `.venv-ocr\Scripts\python.exe` для нового.
Результат — `report.json`, `full_original_raw.json` и картинка с рамками.
Формат каждой строки в report: `text`, `score`, `polygon_original`.
`--highpass` дополнительно сравнивает оригинал и обработанный кадр.
Это диагностический CLI, не HTTP-сервис и не классификатор полей.

Для сервиса загрузить модели один раз при старте, затем переиспользовать:

```python
from paddleocr import PaddleOCR

ocr = PaddleOCR(
    text_detection_model_name="PP-OCRv5_mobile_det",
    text_detection_model_dir="models/finetuned_metal_v12/PP-OCRv5_mobile_det",
    text_recognition_model_name="cyrillic_PP-OCRv5_mobile_rec",
    text_recognition_model_dir="models/finetuned_metal_v12/cyrillic_PP-OCRv5_mobile_rec",
    use_doc_orientation_classify=False,
    use_doc_unwarping=False,
    use_textline_orientation=False,
    device="cpu", cpu_threads=2, enable_mkldnn=False,
    text_rec_score_thresh=0.0,
)
result = list(ocr.predict("photo.jpg"))[0].json["res"]
# result: rec_texts, rec_scores, rec_polys; классов article/number здесь нет.
```

До импорта настройте локальный `PADDLE_PDX_CACHE_HOME` и
`PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True`, как в существующих CLI.
Файлы моделей передавать на сервер заранее; постоянный доступ к сети не нужен.
Параллельные запросы ограничить очередью/блокировкой инференса, начать с одного
процесса и двух CPU-потоков. Эти настройки — стартовая конфигурация, не benchmark.

## Целевая связка после обучения YOLO

Фото одной детали → YOLO OBB → вырезки и выравнивание → кириллический recognizer
→ сборка полей → поиск по базе → подтверждение/редактирование пользователем.
Отправка в 1С не входит в текущий объём: только распознавание и проверка по базе.

Классы детектора фиксированы: `0 article`, `1 number`, `2 unknown`.
`unknown` — прочие видимые надписи, а не фон и не признак плохой уверенности.
Номер — ожидаемо 1–4 цифры; артикул обычно сверху и крупнее. Это признаки для
модели и проверки, а не универсальная гарантия для всех заводских форматов.

Один артикул может занимать две рамки на двух строках. YOLO выдаёт фрагменты,
но не склеивает их и не определяет, к какой из нескольких деталей они относятся.
Для MVP пользователь выделяет одну деталь/маркировку; неоднозначную склейку
подтверждает вручную. Исходные фрагменты и пунктуацию сохранять.

Два примера CLI лежат рядом с этой инструкцией:

```bash
# Окружение PyTorch/Ultralytics, отдельно от Paddle.
# Эти версии использовались в локальной CPU-проверке.
python3.12 -m venv .venv-yolo
.venv-yolo/bin/python -m pip install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cpu
.venv-yolo/bin/python -m pip install -r requirements-yolo.txt
.venv-yolo/bin/python handoff/backend/detect_yolo.py photo.jpg --weights /path/to/trained/best.pt --out output/request_001 --device cpu

# Окружение PaddleOCR: можно оставить существующий recognizer v12.
.venv-ocr/bin/python handoff/backend/recognize_crops.py output/request_001/detections.json --model-dir models/finetuned_metal_v12/cyrillic_PP-OCRv5_mobile_rec --out output/request_001/result.json
```

Разделение окружений позволяет не смешивать зависимости PyTorch и Paddle.
Это примеры границ двух компонентов, а не рекомендация запускать новый процесс
на каждый HTTP-запрос. В сервисе держать каждый компонент загруженным.

`detect_yolo.py` проверяет три имени классов, учитывает EXIF, выдаёт OBB в пикселях
и сохраняет выровненные PNG-вырезки. Длинная сторона становится горизонтальной,
но направление чтения 0°/180° остаётся неоднозначным. При необходимости сравнить
распознавание двух ориентаций и дать пользователю поворот; одна оценка confidence
не гарантирует правильный выбор. Сначала оригинал, highpass — дополнительная
попытка для сложного кадра. Не применять highpass безусловно ко всем фото.

GPU: в примере YOLO `--device 0`; для Paddle — `--device gpu:0`, но сначала
нужно отдельное совместимое GPU-окружение Paddle. В текущем CPU-окружении
замена строки device сама по себе GPU не включит.

## Контракт с фронтендом (предлагается реализовать)

Примеры не создают HTTP API. Удобный первый контракт — `POST /api/recognize`
с multipart `image`, необязательным ROI и идентификатором запроса.
Вход с несколькими деталями требует выбора ROI. Ответ должен сохранять:

```json
{
  "request_id": "demo-request",
  "image": {"width": 1200, "height": 900},
  "model_versions": {"detector": "yolo-fields-v18-run-id", "recognizer": "cyrillic-metal-v12"},
  "detections": [{
    "id": 0,
    "field": "article",
    "text": "ДЕМО-1234/056",
    "detection_score": 0.87,
    "recognition_score": 0.91,
    "polygon": [[100,100],[500,110],[498,160],[98,150]]
  }],
  "fields": {"article": null, "number": null},
  "review_required": true,
  "database_match": {"status": "not_checked", "candidates": []}
}
```

Текст в примере вымышлен. `fields` заполняются после сборки и проверки фрагментов;
они не должны автоматически копироваться из первой найденной строки.
В варианте с обычным Paddle-детектором `field` и `detection_score` могут быть null:
тип поля не предсказан. Не выдавать эвристику за результат модели.

Координаты — по изображению после EXIF-коррекции, до уменьшения на экране.
При обработке ROI вернуть смещение в систему полного изображения.
Оценки детекции и распознавания хранить отдельно; они не являются измеренной
вероятностью правильности. Отсутствие результата — пустой список, не серверная ошибка.
Поиск по базе возвращает кандидатов и неоднозначность. Ключ артикула не всегда
уникален: учитывать порядковый номер и доступный контекст заказа/блока.
Сохранять исходный OCR-текст отдельно от нормализованного поискового ключа.
Латинские/кириллические похожие буквы не заменять глобально без проверки по базе.

Готовый `handoff/backend_handoff.zip` содержит эту папку, указанные два каталога моделей,
`requirements-ocr.lock.txt`, `requirements-yolo.txt`, `scripts/try_paddle_cpu.py`
и `scripts/generate_stamped_dataset.py` для необязательного highpass-сравнения.
Распаковать архив в корень нового рабочего каталога, команды выполнять оттуда.
Весов YOLO полного обучения в передаваемом наборе пока нет.
