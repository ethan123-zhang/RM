"""Prepare the two ONNX models for BPU conversion and build a calibration set.

The shipped ONNX files are fp16 internally: input float32 -> Cast(fp16) -> ... ->
Cast(float32). hb_mapper prefers plain fp32 graphs, so strip both Cast nodes and
widen every fp16 initializer to float32, then verify numerically against the original.
"""
import glob
import os

import cv2
import numpy as np
import onnx
import onnxruntime as ort
from onnx import numpy_helper

ROOT = os.environ.get(
    "NND_ROOT",
    r"E:\RM\_downloads\NNdeployment\26_NNDeployment_Lib_and_Detection_Models-main")
MODEL_DIR = os.path.join(ROOT, "所有模型", "onnx")
VIDEO_DIR = os.path.join(ROOT, "测试视频")
BPU = os.environ.get("NND_BPU", r"E:\RM\_downloads\NNdeployment\bpu")
MODELS = ["Infantry-v8n-fp16-20260726-D1.8w-B16.onnx", "Rune-v8n-fp16-20260624.onnx"]


def to_fp32(src, dst):
    m = onnx.load(src)
    g = m.graph
    s = m.graph

    keep = []
    removed = 0
    for n in g.node:
        if n.op_type == "Cast":
            to = [a.i for a in n.attribute if a.name == "to"][0]
            src_t, dst_t = n.input[0], n.output[0]
            if to == 10:  # float32 -> float16 at graph input
                if src_t != "images":
                    raise RuntimeError(f"unexpected input cast source {src_t}")
                for mnode in g.node:
                    for k, i in enumerate(mnode.input):
                        if i == dst_t:
                            mnode.input[k] = "images"
                removed += 1
                continue
            if to == 1:  # float16 -> float32 at graph output
                for out in g.output:
                    if out.name == dst_t:
                        out.name = src_t
                for mnode in g.node:
                    for k, i in enumerate(mnode.input):
                        if i == dst_t:
                            mnode.input[k] = src_t
                removed += 1
                continue
        keep.append(n)
    del g.node[:]
    g.node.extend(keep)

    for init in g.initializer:
        if init.data_type == onnx.TensorProto.FLOAT16:
            arr = numpy_helper.to_array(init).astype(np.float32)
            init.CopyFrom(numpy_helper.from_array(arr, init.name))
    del g.value_info[:]

    onnx.checker.check_model(m)
    onnx.save(m, dst)
    return removed


def compare(src, dst):
    so = ort.InferenceSession(src, providers=["CPUExecutionProvider"])
    sn = ort.InferenceSession(dst, providers=["CPUExecutionProvider"])
    frames = []
    for video in ["装甲板.mp4", "符.avi"]:
        cap = cv2.VideoCapture(os.path.join(VIDEO_DIR, video))
        cap.set(cv2.CAP_PROP_POS_FRAMES, 300)
        ok, fr = cap.read()
        cap.release()
        if ok:
            frames.append(fr)
    diffs = []
    for fr in frames:
        h, w = fr.shape[:2]
        sc = min(480 / h, 640 / w)
        r = cv2.resize(fr, (int(round(w * sc)), int(round(h * sc))), interpolation=cv2.INTER_LINEAR)
        pad = np.full((480, 640, 3), 124, np.uint8)
        pad[:r.shape[0], :r.shape[1]] = r
        blob = cv2.dnn.blobFromImage(pad, 1 / 255.0, (640, 480), (0, 0, 0), swapRB=True, crop=False)
        a = so.run(None, {so.get_inputs()[0].name: blob})[0]
        b = sn.run(None, {sn.get_inputs()[0].name: blob})[0]
        diffs.append((float(np.abs(a - b).max()), float(np.abs(a - b).mean()),
                      float(np.abs(a).max())))
    return diffs


def calib_frames(count=100):
    out = os.path.join(BPU, "calib_src")
    os.makedirs(out, exist_ok=True)
    videos = sorted(glob.glob(os.path.join(VIDEO_DIR, "*.mp4")) + glob.glob(os.path.join(VIDEO_DIR, "*.avi")))
    per_video = max(1, count // len(videos))
    n = 0
    for v in videos:
        cap = cv2.VideoCapture(v)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        for f in np.linspace(0, max(0, total - 1), per_video).astype(int):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(f))
            ok, fr = cap.read()
            if not ok:
                continue
            ok, buf = cv2.imencode(".jpg", fr, [cv2.IMWRITE_JPEG_QUALITY, 95])
            if ok:
                with open(os.path.join(out, f"{n:04d}.jpg"), "wb") as fh:
                    fh.write(buf.tobytes())
                n += 1
        cap.release()
    return n


def main():
    os.makedirs(BPU, exist_ok=True)
    for name in MODELS:
        src = os.path.join(MODEL_DIR, name)
        dst = os.path.join(BPU, name.replace(".onnx", "_fp32.onnx"))
        removed = to_fp32(src, dst)
        diffs = compare(src, dst)
        print(f"== {name}")
        print(f"   fp32 graph -> {dst}  (removed {removed} Cast nodes, "
              f"{os.path.getsize(dst)/1e6:.2f} MB)")
        for d, (mx, mean, scale) in zip(["装甲板.mp4", "符.avi"], diffs):
            print(f"   max|diff|={mx:.3e}  mean|diff|={mean:.3e}  (tensor max {scale:.1f}) on {d}")
    n = calib_frames()
    print(f"\ncalibration frames: {n} -> {os.path.join(BPU, 'calib_src')}")


if __name__ == "__main__":
    main()
