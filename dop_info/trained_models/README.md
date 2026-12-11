# Обученные модели маркировки — 7 декабря 2026

Распакуйте этот внешний ZIP в отдельную папку: внутри готовые models/,
inference/, requirements-файлы и manifest.json с контрольными суммами.
Сам файл best.pt внутри распаковывать не нужно.

## Состав и выбор связки

1. models/finetuned_yolo_v18/best.pt — обученный YOLO11n OBB: article, number,
   unknown. Находит поля, не читает текст. Это текущий обученный v18; v19
   с разными планами ещё не обучен. Optimizer в best.pt очищен.
2. models/finetuned_metal_v12/cyrillic_PP-OCRv5_mobile_rec/ — обученный
   кириллический распознаватель. Нужны все три файла inference.* из папки.
3. models/finetuned_metal_v12/PP-OCRv5_mobile_det/ — обученный обычный
   детектор строк как резервная связка. Классов полей он не выдаёт.

Основная экспериментальная связка: YOLO → выравнивание вырезок → recognizer.
Резервная: Paddle mobile text detector → тот же recognizer.
Семантическая группировка полей и поиск по базе — отдельные задачи бэкенда.

## Запуск YOLO → recognizer на CPU

Проверено на Python 3.12. Для PyTorch и Paddle используйте отдельные окружения.
Команды Windows, выполнять из папки распакованного архива:

```powershell
py -3.12 -m venv .venv-yolo
.venv-yolo/Scripts/python.exe -m pip install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cpu
.venv-yolo/Scripts/python.exe -m pip install -r requirements-yolo.txt
py -3.12 -m venv .venv-ocr
.venv-ocr/Scripts/python.exe -m pip install -r requirements-ocr.lock.txt
.venv-yolo/Scripts/python.exe inference/detect_yolo.py photo.jpg --weights models/finetuned_yolo_v18/best.pt --out result --device cpu
.venv-ocr/Scripts/python.exe inference/recognize_crops.py result/detections.json --model-dir models/finetuned_metal_v12/cyrillic_PP-OCRv5_mobile_rec --out result/recognized.json
```

В Linux вместо py -3.12 — python3.12, вместо Scripts/python.exe — bin/python.
Результат — рамки, predicted field, отдельные detection_score/recognition_score
и исходный OCR-текст. Вырезки выравниваются, но 0°/180° автоматически не различаются.
Скрипты — CLI-примеры, не HTTP-сервис. В бэкенде модели загружать один раз
при старте. Координаты относятся к фото после EXIF-коррекции.

## Запуск резервной Paddle-связки

В окружении .venv-ocr:

```python
import os
os.environ['PADDLE_PDX_CACHE_HOME'] = './paddle_cache'
os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK'] = 'True'
from paddleocr import PaddleOCR
ocr = PaddleOCR(
    text_detection_model_name='PP-OCRv5_mobile_det',
    text_detection_model_dir='models/finetuned_metal_v12/PP-OCRv5_mobile_det',
    text_recognition_model_name='cyrillic_PP-OCRv5_mobile_rec',
    text_recognition_model_dir='models/finetuned_metal_v12/cyrillic_PP-OCRv5_mobile_rec',
    use_doc_orientation_classify=False, use_doc_unwarping=False,
    use_textline_orientation=False, device='cpu', cpu_threads=2,
    enable_mkldnn=False, text_rec_score_thresh=0.0,
)
result = list(ocr.predict('photo.jpg'))[0].json['res']
# rec_texts, rec_scores, rec_polys. Типов полей здесь нет.
```

## Проверка и пределы текущего качества

YOLO проверен на 828 синтетических test-кадрах: Precision 95.54%, Recall 83.34%,
mAP@50 91.92%, mAP@50–95 86.34%. Это не точность на реальных заводских фото.

На одном полном диагностическом кадре после исключения различий пробелов:
YOLO → recognizer — 2/3 основных строк на оригинале и 2/3 на highpass.
В средней строке одна ошибка символа на оригинале, две на highpass.
Paddle detector → тот же recognizer — 2/3 на оригинале и 3/3 на highpass;
последний результат совпадает и с сохранением пробелов.
Тексты эталона и фото в этот архив не включены.

Основные строки для оценки сопоставлялись по позиции вручную; автоматической
группировки по деталям здесь нет. Есть дополнительные рамки/штампы, дубли,
ошибочные находки и нестабильность на плотных вырезках и поворотах. Типы реальных
верхних строк не подтверждены. Высокий confidence не гарантирует верный текст.
Сохраняйте ручное подтверждение и проверку по базе. Поле model в metadata.json
YOLO указывает исходные стартовые веса обучения, а не файл для инференса:
для инференса используется best.pt из этого архива.
