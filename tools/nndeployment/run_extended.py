"""Extended validation: run every shipped test video, report per-video stats.

1) 6 consistency videos (engineer armor only): sample frames, class histogram.
2) full-video run for 装甲板.mp4 / 符.avi: detection rate + mean inference time.
"""
import collections
import json
import os
import time

import cv2
import numpy as np
import onnxruntime as ort

import run_test as R

OUT = R.OUT
ARMOR_MODEL = os.path.join(R.MODEL_DIR, "Infantry-v8n-fp16-20260726-D1.8w-B16.onnx")
RUNE_MODEL = os.path.join(R.MODEL_DIR, "Rune-v8n-fp16-20260624.onnx")
CONSISTENCY = ["近距离上下陀螺.avi", "近距离陀螺.avi", "中距离陀螺.avi",
               "远处旋转平移.avi", "远距离平移.avi", "远距离陀螺.avi"]


def infer_once(sess, in_name, frame, decode):
    lb, scale, pad_x, pad_y = R.letterbox(frame)
    blob = R.to_blob(lb)
    t0 = time.perf_counter()
    out = sess.run(None, {in_name: blob})[0]
    dt = (time.perf_counter() - t0) * 1000
    return decode(out, scale, pad_x, pad_y, frame.shape[1], frame.shape[0]), dt


def sample(path, count):
    cap = cv2.VideoCapture(path)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    res = []
    for f in np.linspace(0, max(0, total - 1), count).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(f))
        ok, frame = cap.read()
        if ok:
            res.append((int(f), frame))
    cap.release()
    return res


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--sampled-only", action="store_true")
    args = ap.parse_args()
    report = {}
    armor = ort.InferenceSession(ARMOR_MODEL, providers=["CPUExecutionProvider"])
    armor_in = armor.get_inputs()[0].name
    rune = ort.InferenceSession(RUNE_MODEL, providers=["CPUExecutionProvider"])
    rune_in = rune.get_inputs()[0].name

    # ---- part 1: consistency videos, sampled ----
    print("== consistency videos (armor model, 12 frames each) ==")
    os.makedirs(os.path.join(OUT, "videos"), exist_ok=True)
    for video in CONSISTENCY:
        path = os.path.join(R.VIDEO_DIR, video)
        frames = sample(path, 12)
        times, hist, n_dets = [], collections.Counter(), 0
        for fidx, frame in frames:
            dets, dt = infer_once(armor, armor_in, frame, R.decode_armor)
            times.append(dt)
            n_dets += len(dets)
            for d in dets:
                hist[f"{d['class_name']}/{d['color_name']}"] += 1
        mid = frames[len(frames) // 2]
        dets_mid, _ = infer_once(armor, armor_in, mid[1], R.decode_armor)
        # cv2.imwrite cannot handle non-ASCII paths on Windows; encode first.
        dest = os.path.join(OUT, "videos", video.replace(".avi", ".jpg"))
        ok, buf = cv2.imencode(".jpg", R.draw_armor(mid[1], dets_mid))
        if ok:
            with open(dest, "wb") as fh:
                fh.write(buf.tobytes())
        report[video] = {"sampled_frames": len(frames), "hits": n_dets,
                         "dets_per_frame": round(n_dets / max(1, len(frames)), 2),
                         "classes": dict(hist),
                         "infer_ms_mean": round(float(np.mean(times)), 2)}
        print(f"  {video:14s} hit={n_dets:3d}  {n_dets/max(1,len(frames)):.2f}/frame  "
              f"{np.mean(times):5.1f} ms  {dict(hist)}")

    # ---- part 2: full-video stats ----
    if args.sampled_only:
        with open(os.path.join(OUT, "extended_report.json"), "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print("\nreport ->", os.path.join(OUT, "extended_report.json"))
        return
    print("\n== full video stats ==")
    for video, sess, in_name, decode, tag in [
        ("装甲板.mp4", armor, armor_in, R.decode_armor, "armor"),
        ("符.avi", rune, rune_in, R.decode_rune, "rune"),
    ]:
        path = os.path.join(R.VIDEO_DIR, video)
        cap = cv2.VideoCapture(path)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        times, hist, n_dets, hits, idx = [], collections.Counter(), 0, 0, 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            dets, dt = infer_once(sess, in_name, frame, decode)
            times.append(dt)
            idx += 1
            n_dets += len(dets)
            hits += 1 if dets else 0
            for d in dets:
                hist[f"{d['class_name']}" + (f"/{d['color_name']}" if "color_name" in d else "")] += 1
        cap.release()
        report[f"full_{tag}"] = {"frames": idx, "hits": hits, "hit_rate": round(hits / max(1, idx), 3),
                                 "dets": n_dets, "dets_per_frame": round(n_dets / max(1, idx), 2),
                                 "classes": dict(hist),
                                 "infer_ms_mean": round(float(np.mean(times)), 2),
                                 "fps_cpu": round(1000.0 / float(np.mean(times)), 1)}
        print(f"  {video:10s} frames={idx} hits={hits} ({hits/max(1,idx):.1%})  "
              f"{n_dets/idx:.2f} det/frame  {np.mean(times):5.1f} ms -> "
              f"{1000/np.mean(times):.0f} FPS(CPU)  {dict(hist)}")

    with open(os.path.join(OUT, "extended_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print("\nreport ->", os.path.join(OUT, "extended_report.json"))


if __name__ == "__main__":
    main()
