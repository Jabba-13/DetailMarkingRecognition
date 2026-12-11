"""Local CPU experiment. The image is never sent to an OCR service."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import time

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PADDLE_PDX_CACHE_HOME", str(ROOT / "models" / "paddlex"))
os.environ.setdefault("HF_HOME", str(ROOT / "models" / "huggingface"))
os.environ.setdefault("PADDLE_PDX_MODEL_SOURCE", "BOS")
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
os.environ.setdefault("FLAGS_use_mkldnn", "0")


def plain(value):
    if hasattr(value, "tolist"):
        return value.tolist()
    if isinstance(value, dict):
        return {key: plain(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [plain(item) for item in value]
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "output" / "ocr")
    parser.add_argument("--regions", type=Path, help="JSON mapping region names to [x1,y1,x2,y2]. Manually supplied, not automatic detection.")
    parser.add_argument("--clahe", action="store_true", help="Compare with a contrast-enhanced version.")
    parser.add_argument("--highpass", action="store_true", help="Compare with the high-pass preprocessing used in the synthetic training dataset.")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--det-thresh", type=float, default=None, help="Optional text detector pixel threshold")
    parser.add_argument("--det-box-thresh", type=float, default=None, help="Optional text detector box threshold")
    parser.add_argument("--det-model-dir", type=Path, help="Directory with exported detector inference files")
    parser.add_argument("--rec-model-dir", type=Path, help="Directory with exported Cyrillic recognizer inference files")
    args = parser.parse_args()
    if args.repeats < 1 or args.threads < 1:
        parser.error("threads and repeats must be positive")
    if any(value is not None and not 0 <= value <= 1 for value in (args.det_thresh, args.det_box_thresh)):
        parser.error("detector thresholds must be between 0 and 1")
    if not args.image.is_file():
        parser.error(f"Image does not exist: {args.image}")
    for directory in (args.det_model_dir, args.rec_model_dir):
        if directory is not None:
            if not (directory / "inference.pdiparams").is_file() or not (directory / "inference.yml").is_file():
                parser.error(f"Incomplete inference model: {directory}")
            if not any((directory / name).is_file() for name in ("inference.json", "inference.pdmodel")):
                parser.error(f"Missing inference graph: {directory}")

    import cv2
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    from paddleocr import PaddleOCR
    import paddle

    args.out.mkdir(parents=True, exist_ok=True)
    source = ImageOps.exif_transpose(Image.open(args.image)).convert("RGB")
    source.save(args.out / "input.png")
    width, height = source.size
    regions = {"full": [0, 0, width, height]}
    if args.regions:
        regions.update(json.loads(args.regions.read_text(encoding="utf-8-sig")))
    initialization_started = time.perf_counter()
    ocr = PaddleOCR(
        text_detection_model_name="PP-OCRv5_mobile_det",
        text_recognition_model_name="cyrillic_PP-OCRv5_mobile_rec",
        text_detection_model_dir=str(args.det_model_dir.resolve()) if args.det_model_dir else None,
        text_recognition_model_dir=str(args.rec_model_dir.resolve()) if args.rec_model_dir else None,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        text_rec_score_thresh=0.0,
        text_det_thresh=args.det_thresh,
        text_det_box_thresh=args.det_box_thresh,
        device="cpu",
        cpu_threads=args.threads,
        enable_mkldnn=False,
    )
    initialization_seconds = time.perf_counter() - initialization_started
    font_path = Path("C:/Windows/Fonts/arial.ttf")
    font = ImageFont.truetype(str(font_path), 19) if font_path.exists() else ImageFont.load_default()
    experiments = []
    for name, coordinates in regions.items():
        if not name.replace("_", "").replace("-", "").isalnum():
            raise ValueError("Region names must contain only letters, digits, '_' and '-'")
        x1, y1, x2, y2 = map(int, coordinates)
        if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
            raise ValueError(f"Invalid region {name}: {coordinates}")
        crop = source.crop((x1, y1, x2, y2))
        variants = {"original": np.asarray(crop).copy()}
        if args.clahe:
            lab = cv2.cvtColor(variants["original"], cv2.COLOR_RGB2LAB)
            lab[:, :, 0] = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(lab[:, :, 0])
            variants["clahe"] = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
        if args.highpass:
            from generate_stamped_dataset import highpass
            variants["highpass"] = cv2.cvtColor(highpass(variants["original"]), cv2.COLOR_GRAY2RGB)
        for variant, rgb in variants.items():
            label = f"{name}_{variant}"
            input_path = args.out / f"{label}.png"
            Image.fromarray(rgb).save(input_path)
            times = []
            result = None
            for repeat in range(args.repeats):
                started = time.perf_counter()
                result = list(ocr.predict(str(input_path)))[0]
                times.append(time.perf_counter() - started)
            data = plain(result.json["res"])
            (args.out / f"{label}_raw.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            lines = []
            for text, score, polygon in zip(data.get("rec_texts", []), data.get("rec_scores", []), data.get("rec_polys", [])):
                global_polygon = [[float(x) + x1, float(y) + y1] for x, y in polygon]
                lines.append({"text": text, "score": float(score), "polygon_local": polygon, "polygon_original": global_polygon})
            # Only visual reading order; this does not infer marking membership or field semantics.
            lines.sort(key=lambda line: (sum(p[1] for p in line["polygon_local"]) / len(line["polygon_local"]), min(p[0] for p in line["polygon_local"])))
            overlay = Image.fromarray(rgb)
            draw = ImageDraw.Draw(overlay)
            for index, line in enumerate(lines, 1):
                points = [tuple(p) for p in line["polygon_local"]]
                draw.line(points + [points[0]], fill="red", width=3)
                x, y = min(p[0] for p in points), min(p[1] for p in points)
                caption = f"{index}: {line['text']} ({line['score']:.3f})"
                anchor = (max(0, x), max(0, y - 24))
                bounds = draw.textbbox(anchor, caption, font=font)
                draw.rectangle(bounds, fill="white")
                draw.text(anchor, caption, fill="red", font=font)
            overlay.save(args.out / f"{label}_overlay.png")
            experiment = {"name": name, "variant": variant, "region": coordinates, "region_source": "entire_image" if name == "full" else "manual", "touches_image_border": x1 == 0 or y1 == 0 or x2 == width or y2 == height, "seconds": times, "lines": lines, "detected_regions": len(data.get("dt_polys", []))}
            experiments.append(experiment)
            print(json.dumps({"experiment": label, "seconds": times, "lines": [{"text": l["text"], "score": round(l["score"], 4)} for l in lines]}, ensure_ascii=False), flush=True)
    report = {"image": str(args.image.resolve()), "sha256": hashlib.sha256(args.image.read_bytes()).hexdigest(), "image_size": [width, height], "device": paddle.get_device(), "threads": args.threads, "python": platform.python_version(), "platform": platform.platform(), "versions": {package: importlib.metadata.version(package) for package in ["paddlepaddle", "paddleocr", "paddlex"]}, "models": {"detector": "PP-OCRv5_mobile_det", "recognizer": "cyrillic_PP-OCRv5_mobile_rec"}, "detector_threshold_overrides": {"thresh": args.det_thresh, "box_thresh": args.det_box_thresh}, "initialization_seconds": initialization_seconds, "timing_note": "Inference calls include preprocessing and postprocessing. Initialization is separate; first call can be colder. Not an end-to-end mobile benchmark.", "experiments": experiments}
    report["model_directories"] = {
        "detector": str(args.det_model_dir.resolve()) if args.det_model_dir else None,
        "recognizer": str(args.rec_model_dir.resolve()) if args.rec_model_dir else None,
    }
    (args.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Report: {args.out / 'report.json'}", flush=True)


if __name__ == "__main__":
    main()
