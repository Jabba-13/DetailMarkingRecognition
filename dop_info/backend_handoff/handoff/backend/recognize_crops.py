"""Read crops produced by detect_yolo.py using exported Cyrillic PaddleOCR."""
import argparse
import json
import os
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('detections',type=Path);p.add_argument('--model-dir',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True);p.add_argument('--device',default='cpu')
    args=p.parse_args()
    cache=args.out.resolve().parent/'paddle_cache';cache.mkdir(parents=True,exist_ok=True)
    os.environ['PADDLE_PDX_CACHE_HOME']=str(cache)
    os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK']='True'
    from paddleocr import TextRecognition
    rec=TextRecognition(model_name='cyrillic_PP-OCRv5_mobile_rec',model_dir=str(args.model_dir.resolve()),
                        device=args.device,cpu_threads=2,enable_mkldnn=False)
    data=json.loads(args.detections.read_text(encoding='utf-8'))
    folder=args.detections.resolve().parent
    for item in data['detections']:
        path=(folder/item['crop']).resolve()
        if not path.is_relative_to(folder):raise ValueError('Crop must be inside detections directory')
        result=rec.predict(str(path))[0].json['res']
        item.update(text=str(result['rec_text']),recognition_score=float(result['rec_score']))
    data.update(recognizer=str(args.model_dir),review_required=True)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Recognized crops:',len(data['detections']),'Saved:',args.out)


if __name__=='__main__':main()
