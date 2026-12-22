"""Run the repo's ONNX armor/rune models on frames sampled from its test videos.

Preprocess/decode mirrors src/core/algorithm/NNdeployment:
  letterbox (scale = min(th/h, tw/w), pad BGR 124) -> blob BGR->RGB, /255, NCHW
  armor_v8 (21x6300): [0:4] color, [4:13] class, [13:21] 4 keypoints; IoU NMS 0.2
  rune     (18x6300): [0:3] class, [3:18] 5 keypoints (x,y,conf); center-distance NMS 100px
"""
import argparse
import json
import os
import time

import cv2
import numpy as np
import onnxruntime as ort

# Downloaded upstream repo (gitignored); override with NND_ROOT.
ROOT = os.environ.get(
    "NND_ROOT",
    r"E:\RM\_downloads\NNdeployment\26_NNDeployment_Lib_and_Detection_Models-main")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
MODEL_DIR = os.path.join(ROOT, "所有模型", "onnx")
VIDEO_DIR = os.path.join(ROOT, "测试视频")

ARMOR_NAMES = ["sentry", "hero", "engineer", "infantry3", "infantry4",
               "infantry5", "outpost", "base_bottom", "base_top"]
COLOR_NAMES = ["blue", "red", "white", "purple"]
COLORS_BGR = [(255, 128, 0), (0, 0, 255), (240, 240, 240), (200, 0, 200)]
RUNE_NAMES = ["inactive", "small_active", "big_active"]

INPUT_W, INPUT_H = 640, 480
SCORE_THR = 0.5
NMS_ARMOR = 0.2
NMS_RUNE_PX = 100.0


def letterbox(img):
    h, w = img.shape[:2]
    scale = min(INPUT_H / h, INPUT_W / w)
    new_w = min(INPUT_W, int(round(w * scale)))
    new_h = min(INPUT_H, int(round(h * scale)))
    if new_h == INPUT_H and new_w == INPUT_W:
        return cv2.resize(img, (INPUT_W, INPUT_H), interpolation=cv2.INTER_LINEAR), scale, 0, 0
    resized = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    pad_x = max(0, (INPUT_W - new_w) // 2)
    pad_y = max(0, (INPUT_H - new_h) // 2)
    padded = cv2.copyMakeBorder(resized, pad_y, INPUT_H - new_h - pad_y, pad_x,
                                INPUT_W - new_w - pad_x, cv2.BORDER_CONSTANT, value=(124, 124, 124))
    return padded, scale, pad_x, pad_y


def to_blob(img):
    return cv2.dnn.blobFromImage(img, 1.0 / 255.0, (INPUT_W, INPUT_H), (0, 0, 0),
                                 swapRB=True, crop=False).astype(np.float32)


def nms_boxes(boxes, scores):
    if not boxes:
        return []
    idx = cv2.dnn.NMSBoxes([[int(b[0]), int(b[1]), int(b[2]), int(b[3])] for b in boxes],
                           [float(s) for s in scores], SCORE_THR, NMS_ARMOR)
    return [int(i) for i in np.array(idx).reshape(-1)] if len(idx) else []


def decode_armor(out, scale, pad_x, pad_y, img_w, img_h):
    cand = out[0].T                      # (6300, 21)
    class_scores = cand[:, 4:13]
    class_ids = class_scores.argmax(1)
    conf = class_scores.max(1)
    color_ids = cand[:, 0:4].argmax(1)

    keep = (conf >= SCORE_THR) & (color_ids != 3)
    if not keep.any():
        return []
    idx = np.where(keep)[0]
    kps = cand[idx][:, 13:21].reshape(-1, 4, 2).astype(np.float64)
    kps[:, :, 0] = (kps[:, :, 0] - pad_x) / scale
    kps[:, :, 1] = (kps[:, :, 1] - pad_y) / scale
    boxes = [(k[:, 0].min(), k[:, 1].min(), k[:, 0].max() - k[:, 0].min(),
              k[:, 1].max() - k[:, 1].min()) for k in kps]
    scores = [float(c) for c in conf[idx]]

    dets = []
    for i in nms_boxes(boxes, scores):
        k = kps[i]
        if (k[:, 0] < 0).any() or (k[:, 0] > img_w).any() or (k[:, 1] < 0).any() or (k[:, 1] > img_h).any():
            continue
        cid = int(class_ids[idx[i]])
        col = int(color_ids[idx[i]])
        dets.append({"class_id": cid, "class_name": ARMOR_NAMES[cid],
                     "color_id": col, "color_name": COLOR_NAMES[col],
                     "score": round(float(scores[i]), 4),
                     "points": [[round(float(p[0]), 1), round(float(p[1]), 1)] for p in k]})
    return dets


def center_nms(points, confs, classes, thr_px):
    """Mirror of centerDistanceNMS: group class<2 together, class==2 separately."""
    n = len(confs)
    if n == 0:
        return []
    centers = np.array([[np.mean([p[k][0] for k in (0, 1, 3, 4)]),
                         np.mean([p[k][1] for k in (0, 1, 3, 4)])] for p in points])
    order = np.argsort(-np.array(confs))
    suppressed = np.zeros(n, bool)
    keep = []
    for a in range(n):
        i = order[a]
        if suppressed[i]:
            continue
        keep.append(int(i))
        thr_sq = (thr_px ** 2) / (9.0 if classes[i] == 2 else 1.0)
        for b in range(a + 1, n):
            j = order[b]
            if suppressed[j]:
                continue
            same = (classes[i] < 2) == (classes[j] < 2)
            if not same:
                continue
            d = centers[i] - centers[j]
            if d @ d < thr_sq:
                suppressed[j] = True
    return keep


def decode_rune(out, scale, pad_x, pad_y, img_w, img_h):
    cand = out[0].T                       # (6300, 18)
    class_scores = cand[:, 0:3]
    class_ids = class_scores.argmax(1)
    conf = class_scores.max(1)
    kp_raw = cand[:, 3:18].reshape(-1, 5, 3).astype(np.float64)
    kp_conf = kp_raw[:, :, 2]
    keep = (conf >= SCORE_THR) & ((kp_conf > 0.8).sum(1) >= 3)
    if not keep.any():
        return []
    idx = np.where(keep)[0]
    pts = kp_raw[idx][:, :, :2].copy()
    pts[:, :, 0] = (pts[:, :, 0] - pad_x) / scale
    pts[:, :, 1] = (pts[:, :, 1] - pad_y) / scale

    dets = []
    for i in center_nms(pts, [float(c) for c in conf[idx]], [int(c) for c in class_ids[idx]], NMS_RUNE_PX):
        p = pts[i]
        if (p[:, 0] < 0).any() or (p[:, 0] > img_w).any() or (p[:, 1] < 0).any() or (p[:, 1] > img_h).any():
            continue
        cid = int(class_ids[idx[i]])
        dets.append({"class_id": cid, "class_name": RUNE_NAMES[cid],
                     "score": round(float(conf[idx[i]]), 4),
                     "points": [[round(float(q[0]), 1), round(float(q[1]), 1)] for q in p]})
    return dets


def draw_armor(img, dets):
    vis = img.copy()
    for d in dets:
        color = COLORS_BGR[d["color_id"]]
        pts = np.array(d["points"], np.int32)
        cv2.polylines(vis, [pts], True, color, 2)
        for i, (x, y) in enumerate(pts):
            cv2.circle(vis, (x, y), 3, (0, 255, 0), -1)
            cv2.putText(vis, str(i), (x + 3, y - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 0), 1)
        x0, y0 = pts[:, 0].min(), pts[:, 1].min()
        label = f"{d['class_name']}/{d['color_name']} {d['score']:.2f}"
        cv2.putText(vis, label, (x0, max(12, y0 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
    return vis


def draw_rune(img, dets):
    vis = img.copy()
    for d in dets:
        pts = np.array(d["points"], np.int32)
        cv2.polylines(vis, [pts[[0, 1, 4, 3]]], True, (0, 255, 255), 2)
        for i, (x, y) in enumerate(pts):
            cv2.circle(vis, (x, y), 4, (0, 255, 0), -1)
            cv2.putText(vis, str(i), (x + 4, y - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
        label = f"{d['class_name']} {d['score']:.2f}"
        cv2.putText(vis, label, (pts[:, 0].min(), max(14, pts[:, 1].min() - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
    return vis


def sample_frames(path, count):
    cap = cv2.VideoCapture(path)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    picks = np.linspace(0, max(0, total - 1), count).astype(int)
    frames = {}
    for f in picks:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(f))
        ok, frame = cap.read()
        if ok:
            frames[int(f)] = frame
    cap.release()
    return frames


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=10, help="frames sampled per video")
    ap.add_argument("--tag", default="sample", help="output subdir name")
    args = ap.parse_args()

    tasks = [
        ("armor", "装甲板.mp4", "Infantry-v8n-fp16-20260726-D1.8w-B16.onnx", decode_armor, draw_armor),
        ("rune", "符.avi", "Rune-v8n-fp16-20260624.onnx", decode_rune, draw_rune),
    ]
    report = {}
    for tag, video, model, decode, draw in tasks:
        sess = ort.InferenceSession(os.path.join(MODEL_DIR, model), providers=["CPUExecutionProvider"])
        in_name = sess.get_inputs()[0].name
        out_dir = os.path.join(OUT, args.tag, tag)
        os.makedirs(out_dir, exist_ok=True)

        frames = sample_frames(os.path.join(VIDEO_DIR, video), args.count)
        print(f"\n== {tag}: {model}  frames={sorted(frames)}")
        report[tag] = []
        times = []
        for fidx, frame in sorted(frames.items()):
            lb, scale, pad_x, pad_y = letterbox(frame)
            blob = to_blob(lb)
            t0 = time.perf_counter()
            out = sess.run(None, {in_name: blob})[0]
            dt = (time.perf_counter() - t0) * 1000
            times.append(dt)
            dets = decode(out, scale, pad_x, pad_y, frame.shape[1], frame.shape[0])
            jpg = os.path.join(out_dir, f"frame_{fidx:05d}.jpg")
            cv2.imwrite(jpg, draw(frame, dets))
            report[tag].append({"frame": fidx, "infer_ms": round(dt, 2), "detections": dets})
            brief = ", ".join(
                f"{d['class_name']}{'/' + d['color_name'] if 'color_name' in d else ''}:{d['score']:.2f}"
                for d in dets) or "-"
            print(f"  frame {fidx:5d}  {dt:6.2f} ms  n={len(dets)}  {brief}")
        report[tag + "_summary"] = {"model": model, "frames": len(frames),
                                    "infer_ms_mean": round(float(np.mean(times)), 2) if times else None,
                                    "infer_ms_min": round(float(np.min(times)), 2) if times else None,
                                    "infer_ms_max": round(float(np.max(times)), 2) if times else None,
                                    "frames_with_detections": sum(1 for r in report[tag] if r["detections"])}

    with open(os.path.join(OUT, args.tag, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print("\nreport ->", os.path.join(OUT, args.tag, "report.json"))


if __name__ == "__main__":
    main()
