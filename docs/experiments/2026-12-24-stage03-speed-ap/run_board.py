import sys
import hashlib
import json
import time
from pathlib import Path
from zipfile import ZipFile
import numpy as np

def timing(times):
    return dict(n=len(times), mean_ms=np.mean(times)*1000,
                p95_ms=np.percentile(times,95)*1000, fps=1/np.mean(times))

def rf(path):
    import rf_validate as rf
    infer = rf.detector(path)
    with ZipFile("fixtures.npz") as archive:
        entries = json.loads(archive.read("manifest.json"))["images"]
        inputs = [rf.preprocess(rf.Image.open(rf.BytesIO(archive.read(i["file_name"]))).convert("RGB"))
                  for i in entries[:3]]
    times = []
    for i in range(230):
        x = inputs[i%3]
        start = time.perf_counter()
        outputs = infer(x)
        elapsed = time.perf_counter()-start
        if i>=30:
            times.append(elapsed)
        assert outputs["dets"].shape == (1,300,4)
        assert np.isfinite(outputs["labels"]).all()
    return dict(model_only=timing(times))

def yolo():
    import bench_yolo11_s100 as b
    import cv2
    cv2.setNumThreads(1)
    d = b.Detector()
    frames = [b.load_frame(p,(1440,1080)) for p in b.IMGS]
    times = []
    for i in range(830):
        frame = frames[i%3]
        start = time.perf_counter()
        d.post(d.run(*d.pre(frame)),1440,1080)
        elapsed = time.perf_counter()-start
        if i>=30:
            times.append(elapsed)
    print("E2E",timing(times),flush=True)
    b.SCORE_THRES = .001
    b.CONF_RAW = -np.log(999)
    def nms(boxes,scores,ids,thr):
        xywh = boxes.copy()
        xywh[:,2:] -= xywh[:,:2]
        keep = []
        for c in np.unique(ids):
            ix = np.flatnonzero(ids==c)
            selected = cv2.dnn.NMSBoxes(xywh[ix].tolist(),scores[ix].tolist(),thr,.7)
            keep.extend(ix[np.asarray(selected,dtype=int).ravel()])
        return sorted(keep,key=lambda j:-scores[j])[:300]
    b.nms_fast = nms
    hashes, detections = {}, []
    with ZipFile("fixtures.npz") as archive:
        manifest = json.loads(archive.read("manifest.json"))
        for item in manifest["images"]:
            iid = item["id"]
            jpeg = archive.read(item["file_name"])
            img = cv2.imdecode(np.frombuffer(jpeg,np.uint8),cv2.IMREAD_COLOR|cv2.IMREAD_IGNORE_ORIENTATION)
            h,w = img.shape[:2]
            assert (w,h)==(item["width"],item["height"])
            y,uv = d.pre(img)
            hashes[iid] = hashlib.sha256(y.tobytes()+uv.tobytes()).hexdigest()
            outputs = d.run(y,uv)
            assert all(np.isfinite(o).all() for o in outputs.values())
            if not any(np.max(outputs[k])>=b.CONF_RAW for k in d.outn[::2]):
                continue
            boxes,ids,scores = d.post(outputs,w,h)
            for (x1,y1,x2,y2),cls,score in zip(boxes,ids,scores):
                if x2>x1 and y2>y1:
                    detections.append(dict(image_id=iid,category_id=manifest["categories"][int(cls)],
                        bbox=list(map(float,(x1,y1,x2-x1,y2-y1))),score=float(score)))
    return dict(input_sha256=hashes,detections=detections,e2e=timing(times))

if __name__=="__main__":
    path = Path(sys.argv[1])
    result = yolo() if path.name=="yolo" else rf(path)
    result["model_sha256"] = hashlib.sha256((Path('/opt/hobot/model/s100/basic/yolo11n_detect_nashe_640x640_nv12.hbm') if path.name=="yolo" else path).read_bytes()).hexdigest()
    Path(sys.argv[3]).write_text(json.dumps(result,allow_nan=False))
    print({k:v for k,v in result.items() if k not in ("input_sha256","detections")})
