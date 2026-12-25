import cv2
import numpy as np
import hbm_runtime
MODEL = ('/opt/hobot/model/s100/basic/'
         'yolo11n_detect_nashe_640x640_nv12.hbm')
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
        if not bl:
            return np.empty((0, 4), np.float32), np.empty(0, np.int64), np.empty(0, np.float32)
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
