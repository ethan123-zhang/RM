#!/usr/bin/env python3
"""S100 YOLO11n (640x640, NV12) end-to-end benchmark.

Measures, on the official yolo11n_detect_nashe_640x640_nv12.hbm model:
  MODEL_ONLY  BPU inference only
  PRE         letterbox + BGR->NV12 (BGR source frame -> model input)
  POST        DFL decode + threshold + per-class NMS (official math, lean impl)
  E2E         single thread: PRE -> MODEL -> POST
  PIPE2       2 threads: PRE producer overlaps MODEL+POST consumer
  PIPE3       3 threads: PRE / MODEL / POST
plus a parity check against /app/pydev_demo/utils (official) postprocess.

Modes:
  --mode parity     check lean post == official post on all fixture images
  --mode bench      stage timings + serial/pipeline throughput
  --mode stability  run PIPE2 for --seconds, sample CPU/RSS/temp each window
"""
import argparse
import json
import os
import queue
import statistics
import sys
import threading
import time

import cv2
import numpy as np
import hbm_runtime

sys.path.append('/app/pydev_demo')
import utils.preprocess_utils as official_pre
import utils.postprocess_utils as official_post

MODEL = ('/opt/hobot/model/s100/basic/'
         'yolo11n_detect_nashe_640x640_nv12.hbm')
IMGS = ('/app/res/assets/kite.jpg', '/app/res/assets/bus.jpg',
        '/app/res/assets/office_desk.jpg')
STRIDES = (8, 16, 32)
GRIDS = (80, 40, 20)
SCORE_THRES = 0.25
CONF_RAW = -np.log(1 / SCORE_THRES - 1)


def gen_anchor(g):
    x = np.tile(np.linspace(0.5, g - 0.5, g), g)
    y = np.repeat(np.linspace(0.5, g - 0.5, g), g)
    return np.stack([x, y], axis=1)


def nms_class_aware(boxes, scores, ids, thr):
    """Greedy NMS; only same-class boxes suppress each other (numpy path)."""
    order = np.argsort(-scores)
    keep = []
    while order.size:
        i = order[0]
        keep.append(int(i))
        rest = order[1:]
        if rest.size == 0:
            break
        xx1 = np.maximum(boxes[i, 0], boxes[rest, 0])
        yy1 = np.maximum(boxes[i, 1], boxes[rest, 1])
        xx2 = np.minimum(boxes[i, 2], boxes[rest, 2])
        yy2 = np.minimum(boxes[i, 3], boxes[rest, 3])
        inter = np.clip(xx2 - xx1, 0, None) * np.clip(yy2 - yy1, 0, None)
        area_i = (boxes[i, 2] - boxes[i, 0]) * (boxes[i, 3] - boxes[i, 1])
        area_r = (boxes[rest, 2] - boxes[rest, 0]) * (
            boxes[rest, 3] - boxes[rest, 1])
        iou = inter / (area_i + area_r - inter + 1e-9)
        same = ids[rest] == ids[i]
        order = rest[~same | (iou < thr)]
    return keep


def nms_py(boxes, scores, ids, thr):
    """Greedy class-aware NMS in pure Python for small detection counts."""
    order = np.argsort(-scores).tolist()
    x1 = boxes[:, 0].tolist()
    y1 = boxes[:, 1].tolist()
    x2 = boxes[:, 2].tolist()
    y2 = boxes[:, 3].tolist()
    cl = ids.tolist()
    area = [(x2[k] - x1[k]) * (y2[k] - y1[k]) for k in range(len(x1))]
    keep = []
    for i in order:
        xi1, yi1, xi2, yi2, ai, ci = x1[i], y1[i], x2[i], y2[i], area[i], cl[i]
        ok = True
        for k in keep:
            if cl[k] != ci:
                continue
            w = (xi2 if xi2 < x2[k] else x2[k]) - (xi1 if xi1 > x1[k] else x1[k])
            if w <= 0:
                continue
            h = (yi2 if yi2 < y2[k] else y2[k]) - (yi1 if yi1 > y1[k] else y1[k])
            if h <= 0:
                continue
            inter = w * h
            if inter / (ai + area[k] - inter + 1e-9) > thr:
                ok = False
                break
        if ok:
            keep.append(i)
    return keep


def nms_fast(boxes, scores, ids, thr):
    if boxes.shape[0] <= 128:
        return nms_py(boxes, scores, ids, thr)
    return nms_class_aware(boxes, scores, ids, thr)


def pctl(xs, p):
    s = sorted(xs)
    return s[min(len(s) - 1, int(round(p / 100.0 * (len(s) - 1))))]


def stage_line(name, xs):
    m = statistics.mean(xs)
    return (f'  {name}: n={len(xs)} mean={m * 1e3:.3f}ms p50={pctl(xs, 50) * 1e3:.3f} '
            f'p95={pctl(xs, 95) * 1e3:.3f} max={max(xs) * 1e3:.3f} fps={1 / m:.1f}')


class Detector:

    def __init__(self, model=MODEL, cores=(0,)):
        self.rt = hbm_runtime.HB_HBMRuntime(model)
        self.name = self.rt.model_names[0]
        self.ins = self.rt.input_names[self.name]
        self.outn = self.rt.output_names[self.name]
        self.quants = self.rt.output_quants[self.name]
        shp = self.rt.input_shapes[self.name][self.ins[0]]
        self.H, self.W = int(shp[1]), int(shp[2])
        self.rt.set_scheduling_params(bpu_cores={self.name: list(cores)})
        self.grid = {g: gen_anchor(g) for g in GRIDS}
        self.w16 = np.arange(16, dtype=np.float32)
        self.H2, self.W2, self.area = self.H // 2, self.W // 2, self.H * self.W
        self.uv = np.full((1, self.H2, self.W2, 2), 128, np.uint8)
        self._lb_cache = {}

    # ---- per source resolution letterbox state ----
    def _lb(self, iw, ih):
        key = (iw, ih)
        st = self._lb_cache.get(key)
        if st is not None:
            return st
        scale = min(self.H / ih, self.W / iw)
        nw, nh = int(iw * scale), int(ih * scale)
        left, top = (self.W - nw) // 2, (self.H - nh) // 2
        canvas = np.full((self.H, self.W, 3), 127, np.uint8)
        yuv = np.empty((self.H * 3 // 2, self.W), np.uint8)
        uv = self.uv
        st = {
            'scale': scale, 'nw': nw, 'nh': nh, 'left': left, 'top': top,
            'canvas': canvas, 'yuv': yuv,
            'roi': canvas[top:top + nh, left:left + nw],
            'roi_u': uv[0, top // 2:top // 2 + nh // 2,
                        left // 2:left // 2 + nw // 2, 0],
            'roi_v': uv[0, top // 2:top // 2 + nh // 2,
                        left // 2:left // 2 + nw // 2, 1],
            'y': yuv.reshape(-1)[:self.area].reshape(1, self.H, self.W, 1),
        }
        self._lb_cache[key] = st
        return st

    # ---- preprocess ----
    def pre(self, img):
        ih, iw = img.shape[:2]
        st = self._lb(iw, ih)
        cv2.resize(img, (st['nw'], st['nh']), dst=st['roi'],
                   interpolation=cv2.INTER_LINEAR)
        cv2.cvtColor(st['canvas'], cv2.COLOR_BGR2YUV_I420, dst=st['yuv'])
        flat = st['yuv'].reshape(-1)
        a = self.area
        u = flat[a:a + a // 4].reshape(self.H2, self.W2)
        v = flat[a + a // 4:].reshape(self.H2, self.W2)
        top, left = st['top'], st['left']
        hh, ww = st['nh'] // 2, st['nw'] // 2
        np.copyto(st['roi_u'], u[top // 2:top // 2 + hh, left // 2:left // 2 + ww])
        np.copyto(st['roi_v'], v[top // 2:top // 2 + hh, left // 2:left // 2 + ww])
        return st['y'], self.uv

    # ---- inference ----
    def run(self, y, uv):
        return self.rt.run({self.name: {self.ins[0]: y, self.ins[1]: uv}})[
            self.name]

    # ---- lean postprocess ----
    def post(self, outputs, img_w, img_h):
        bl, sl, il = [], [], []
        w16 = self.w16
        for i, (stride, grid) in enumerate(zip(STRIDES, GRIDS)):
            ck, bk = self.outn[2 * i], self.outn[2 * i + 1]
            cls = outputs[ck].reshape(-1, 80)
            mx = cv2.reduce(cls, 1, cv2.REDUCE_MAX).reshape(-1)
            valid = np.flatnonzero(mx >= CONF_RAW)
            if valid.size == 0:
                continue
            ids = cls[valid].argmax(axis=1)
            scores = 1.0 / (1.0 + np.exp(-mx[valid]))
            q = self.quants[bk]
            raw = outputs[bk].reshape(-1, 64)[valid].astype(np.float32)
            b = (raw - q.zero_point.reshape(1, 64)) * q.scale.reshape(1, 64)
            e = b.reshape(-1, 4, 16)
            e = np.exp(e - e.max(axis=2, keepdims=True))
            ltrb = (e * w16).sum(axis=2) / e.sum(axis=2)
            anc = self.grid[grid][valid]
            boxes = np.empty((valid.size, 4), np.float32)
            np.subtract(anc, ltrb[:, :2], out=boxes[:, :2])
            np.add(anc, ltrb[:, 2:], out=boxes[:, 2:])
            boxes *= stride
            bl.append(boxes)
            sl.append(scores)
            il.append(ids)
        boxes = np.concatenate(bl, 0)
        scores = np.concatenate(sl, 0)
        ids = np.concatenate(il, 0)
        keep = nms_fast(boxes, scores, ids, SCORE_THRES)
        boxes = boxes[keep]
        s = min(self.W / img_w, self.H / img_h)
        pad_w, pad_h = (self.W - img_w * s) / 2, (self.H - img_h * s) / 2
        boxes[:, 0::2] = np.clip((boxes[:, 0::2] - pad_w) / s, 0, img_w)
        boxes[:, 1::2] = np.clip((boxes[:, 1::2] - pad_h) / s, 0, img_h)
        return boxes, ids[keep], scores[keep]

    # ---- official reference postprocess ----
    def post_ref(self, outputs, img_w, img_h):
        fp32 = official_post.dequantize_outputs(outputs, self.quants)
        bl, sl, il = [], [], []
        for i, (stride, grid) in enumerate(zip(STRIDES, GRIDS)):
            ck, bk = self.outn[2 * i], self.outn[2 * i + 1]
            sc, ids, valid = official_post.filter_classification(
                fp32[ck], CONF_RAW)
            bl.append(official_post.decode_boxes(
                fp32[bk], valid, grid, stride,
                np.arange(16, dtype=np.float32)[None, None, :]))
            sl.append(sc)
            il.append(ids)
        boxes = np.concatenate(bl, 0)
        scores = np.concatenate(sl, 0)
        ids = np.concatenate(il, 0)
        keep = official_post.NMS(boxes, scores, ids, SCORE_THRES)
        return official_post.scale_coords_back(boxes[keep], img_w, img_h,
                                               self.W, self.H, 1), ids[keep], \
            scores[keep]


def load_frame(path, size=None):
    img = cv2.imread(path)
    if size is not None and (img.shape[1], img.shape[0]) != size:
        img = cv2.resize(img, size, interpolation=cv2.INTER_LINEAR)
    return img


def cpu_sample():
    with open('/proc/stat') as f:
        parts = f.readline().split()[1:]
    vals = [int(p) for p in parts]
    idle = vals[3] + vals[4]
    return sum(vals), idle


def rss_kb():
    with open('/proc/self/status') as f:
        for ln in f:
            if ln.startswith('VmRSS'):
                return int(ln.split()[1])
    return -1


def temps():
    out = []
    for i in range(5):
        p = f'/sys/class/thermal/thermal_zone{i}/temp'
        try:
            with open(p) as f:
                out.append(round(int(f.read().strip()) / 1000.0, 1))
        except OSError:
            out.append(None)
    return out


def mode_parity(d, size):
    rc = 0
    for path in IMGS:
        img = load_frame(path, size)
        ih, iw = img.shape[:2]
        y, uv = d.pre(img)
        outs = d.run(y, uv)
        rb, ri, rs = d.post_ref(outs, iw, ih)
        try:
            fb, fi, fs = d.post(outs, iw, ih)
        except ValueError:
            fb, fi, fs = None, None, None
        or_ = np.argsort(-rs) if len(rs) else np.array([], int)
        of_ = np.argsort(-fs) if (fs is not None and len(fs)) else np.array([], int)
        nref = len(rs)
        nlean = 0 if fs is None else len(fs)
        same_ids = (nref == nlean and np.array_equal(ri[or_], fi[of_]))
        diff = (float(np.max(np.abs(rb[or_] - fb[of_])))
                if (nref == nlean and nref) else 0.0)
        dscore = (float(np.max(np.abs(rs[or_] - fs[of_])))
                  if (nref == nlean and nref) else 0.0)
        ok = same_ids and diff < 1e-2 and dscore < 1e-5
        print(f'PARITY {os.path.basename(path)} {iw}x{ih} ref_dets={nref} '
              f'lean_dets={nlean} ids_equal={same_ids} '
              f'max_box_diff={diff:.2e} max_score_diff={dscore:.2e} '
              f'{"PASS" if ok else "FAIL"}', flush=True)
        rc |= 0 if ok else 1
    return rc


def mode_bench(d, frames, n):
    print(f'model={d.name} input={d.W}x{d.H} frames={len(frames)} '
          f'src={frames[0].shape[1]}x{frames[0].shape[0]}', flush=True)
    y, uv = d.pre(frames[0])
    for _ in range(30):
        d.run(y, uv)
    k = 0

    ts = []
    for _ in range(n):
        t = time.perf_counter()
        d.run(y, uv)
        ts.append(time.perf_counter() - t)
    print(stage_line('MODEL_ONLY', ts), flush=True)

    ts = []
    for _ in range(n):
        img = frames[k % len(frames)]
        t = time.perf_counter()
        d.pre(img)
        k += 1
        ts.append(time.perf_counter() - t)
    print(stage_line('PRE', ts), flush=True)

    outs = d.run(y, uv)
    ts = []
    for _ in range(n):
        img = frames[k % len(frames)]
        ih, iw = img.shape[:2]
        t = time.perf_counter()
        d.post(outs, iw, ih)
        k += 1
        ts.append(time.perf_counter() - t)
    print(stage_line('POST', ts), flush=True)

    ts = []
    for _ in range(n):
        img = frames[k % len(frames)]
        ih, iw = img.shape[:2]
        t = time.perf_counter()
        yy, uu = d.pre(img)
        o = d.run(yy, uu)
        d.post(o, iw, ih)
        k += 1
        ts.append(time.perf_counter() - t)
    print(stage_line('E2E_SERIAL', ts), flush=True)

    # camera/ISP path: NV12 ready (no CPU letterbox), model + post only
    yy0, uu0 = d.pre(frames[0])
    iw0, ih0 = frames[0].shape[1], frames[0].shape[0]
    ts = []
    for _ in range(n):
        t = time.perf_counter()
        o = d.run(yy0, uu0)
        d.post(o, iw0, ih0)
        ts.append(time.perf_counter() - t)
    print(stage_line('E2E_NV12', ts), flush=True)

    # pipeline: pre thread + (run,post) in consumer
    q = queue.Queue(maxsize=2)
    stop = threading.Event()
    err = []

    def prod():
        try:
            while not stop.is_set():
                q.put(d.pre(frames[k % len(frames)]))
        except Exception as e:  # noqa: BLE001
            err.append(repr(e))
            stop.set()

    th = threading.Thread(target=prod, daemon=True)
    t0 = time.perf_counter()
    th.start()
    cnt = 0
    while cnt < n and not err:
        yy, uu = q.get()
        o = d.run(yy, uu)
        d.post(o, frames[0].shape[1], frames[0].shape[0])
        cnt += 1
    el = time.perf_counter() - t0
    stop.set()
    print(f'  PIPE2: frames={cnt} wall={el:.3f}s fps={cnt / el:.1f} '
          f'err={err}', flush=True)

    # pipeline: 3 threads
    q1, q2 = queue.Queue(maxsize=2), queue.Queue(maxsize=2)
    stop2 = threading.Event()

    def prod2():
        i = 0
        while not stop2.is_set():
            q1.put(d.pre(frames[i % len(frames)]))
            i += 1

    def inf2():
        while not stop2.is_set():
            yy, uu = q1.get()
            q2.put(d.run(yy, uu))

    ths = [threading.Thread(target=t, daemon=True) for t in (prod2, inf2)]
    t0 = time.perf_counter()
    for t in ths:
        t.start()
    cnt = 0
    while cnt < n:
        o = q2.get()
        d.post(o, frames[0].shape[1], frames[0].shape[0])
        cnt += 1
    el = time.perf_counter() - t0
    stop2.set()
    print(f'  PIPE3: frames={cnt} wall={el:.3f}s fps={cnt / el:.1f}',
          flush=True)
    print(f'RES rss_kb={rss_kb()} temps={temps()}', flush=True)


def mode_stability(d, frames, seconds, target_fps=150.0):
    print(f'STABILITY start seconds={seconds} target_fps={target_fps}',
          flush=True)
    q = queue.Queue(maxsize=2)
    stop = threading.Event()
    err = []
    iw, ih = frames[0].shape[1], frames[0].shape[0]
    idx = [0]

    def prod():
        try:
            while not stop.is_set():
                q.put(d.pre(frames[idx[0] % len(frames)]))
                idx[0] += 1
        except Exception as e:  # noqa: BLE001
            err.append(repr(e))
            stop.set()

    th = threading.Thread(target=prod, daemon=True)
    th.start()
    t_start = time.perf_counter()
    rss0 = rss_kb()
    cpu0 = cpu_sample()
    frames_total = 0
    fps_windows = []
    t_win = t_start
    cnt_win = 0
    rss_win = rss0
    while True:
        now = time.perf_counter()
        if now - t_start >= seconds:
            break
        yy, uu = q.get()
        o = d.run(yy, uu)
        d.post(o, iw, ih)
        frames_total += 1
        cnt_win += 1
        if now - t_win >= 30.0:
            c1 = cpu_sample()
            wall = now - t_win
            busy = 1 - (c1[1] - cpu0[1]) / max(1, (c1[0] - cpu0[0]))
            fps = cnt_win / wall
            fps_windows.append(fps)
            tt = temps()
            print(f'  win t={now - t_start:6.1f}s fps={fps:6.1f} '
                  f'cpu={busy * 100:5.1f}% rss={rss_kb()}kB '
                  f'temps={tt[0]}/{tt[1]}/{tt[4]}', flush=True)
            cpu0, t_win, cnt_win = c1, now, 0
    stop.set()
    el = time.perf_counter() - t_start
    total_cpu = cpu_sample()
    busy = 1 - (total_cpu[1] - cpu0[1]) / max(1, (total_cpu[0] - cpu0[0]))
    del busy
    rss1 = rss_kb()
    ok = (not err and min(fps_windows or [0]) >= target_fps)
    print(f'STABILITY done frames={frames_total} wall={el:.1f}s '
          f'fps={frames_total / el:.1f} min_win_fps='
          f'{min(fps_windows) if fps_windows else 0:.1f} '
          f'rss_kb={rss0}->{rss1} (delta={rss1 - rss0}) '
          f'temps={temps()} err={err} verdict={"PASS" if ok else "FAIL"}',
          flush=True)
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', default='bench',
                    choices=['parity', 'bench', 'stability'])
    ap.add_argument('--n', type=int, default=400)
    ap.add_argument('--seconds', type=float, default=600)
    ap.add_argument('--cores', type=int, nargs='+', default=[0])
    ap.add_argument('--cv2-threads', type=int, default=6)
    ap.add_argument('--src-size', type=str, default='native',
                    help='native or WxH, e.g. 1440x1080')
    args = ap.parse_args()
    cv2.setNumThreads(args.cv2_threads)

    if args.src_size == 'native':
        size = None
    else:
        w, h = args.src_size.lower().split('x')
        size = (int(w), int(h))
    frames = [load_frame(p, size) for p in IMGS]
    d = Detector(cores=args.cores)
    if args.mode == 'parity':
        sys.exit(mode_parity(d, size))
    if args.mode == 'bench':
        mode_bench(d, frames, args.n)
    else:
        sys.exit(mode_stability(d, frames, args.seconds))


if __name__ == '__main__':
    main()
