"""CLI reference for a trained three-class YOLO OBB, not an HTTP server."""
import argparse
import json
import os
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('image',type=Path);p.add_argument('--weights',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True);p.add_argument('--device',default='cpu')
    p.add_argument('--conf',type=float,default=.25);p.add_argument('--imgsz',type=int,default=960)
    args=p.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    settings=args.out.resolve()/'settings';settings.mkdir(exist_ok=True)
    os.environ['YOLO_CONFIG_DIR']=str(settings)
    import torch
    torch.set_num_threads(2)
    from ultralytics import YOLO
    from PIL import Image,ImageOps
    import cv2
    import numpy as np
    model=YOLO(str(args.weights),task='obb')
    if model.names!={0:'article',1:'number',2:'unknown'}:
        raise ValueError('Expected trained article/number/unknown weights, not base YOLO weights')
    rgb=np.asarray(ImageOps.exif_transpose(Image.open(args.image)).convert('RGB'))
    bgr=cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR)
    result=model.predict(bgr,device=args.device,conf=args.conf,imgsz=args.imgsz,verbose=False)[0]
    detections=[]
    if result.obb is not None:
        polygons=result.obb.xyxyxyxy.cpu().numpy()
        for i,(q,cls,score) in enumerate(zip(polygons,result.obb.cls.cpu().numpy(),result.obb.conf.cpu().numpy())):
            # Align the long edge horizontally. This does not resolve a 180-degree reversal.
            edges=np.roll(q,-1,axis=0)-q
            edge=edges[np.argmax(np.linalg.norm(edges,axis=1))]
            u=edge/np.linalg.norm(edge)
            if (u[0] if abs(u[0])>=abs(u[1]) else u[1])<0:u=-u
            v=np.array([-u[1],u[0]])
            pu=q@u;pv=q@v
            corners=np.array([u*pu.min()+v*pv.min(),u*pu.max()+v*pv.min(),
                              u*pu.max()+v*pv.max(),u*pu.min()+v*pv.max()],dtype=np.float32)
            w=max(2,round(float(np.ptp(pu))));h=max(2,round(float(np.ptp(pv))))
            matrix=cv2.getPerspectiveTransform(corners,np.float32([[0,0],[w-1,0],[w-1,h-1],[0,h-1]]))
            crop=cv2.warpPerspective(bgr,matrix,(w,h),borderMode=cv2.BORDER_REPLICATE)
            name=f'crop_{i:04d}.png'
            if not cv2.imwrite(str(args.out/name),crop):raise OSError('Could not write crop')
            detections.append(dict(id=i,field=model.names[int(cls)],detection_score=float(score),
                                   polygon=q.tolist(),crop=name,rotation_ambiguous=True))
    output=dict(image=dict(width=rgb.shape[1],height=rgb.shape[0],coordinates='pixels_after_exif_transpose'),
                detector=str(args.weights),detections=detections)
    (args.out/'detections.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Detections:',len(detections),'Saved:',args.out/'detections.json')


if __name__=='__main__':main()
