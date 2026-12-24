"""RF-DETR normalized JPEG inference on OE PTQ ONNX or the S100 HBM."""
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np
from PIL import Image


def preprocess(image):
    source = np.asarray(image).astype(np.float32) / 255
    h, w = source.shape[:2]
    centers = np.arange(704, dtype=np.float32) + 0.5
    xpos = np.clip(centers * np.float32(w / 704) - 0.5, 0, w - 1)
    ypos = np.clip(centers * np.float32(h / 704) - 0.5, 0, h - 1)
    xi, yi = xpos.astype(int), ypos.astype(int)
    wx, wy = (xpos - xi.astype(np.float32))[None, :, None], (ypos - yi.astype(np.float32))[:, None, None]
    horizontal = source[:, xi] * (1 - wx) + source[:, np.minimum(xi + 1, w - 1)] * wx
    resized = horizontal[yi] * (1 - wy) + horizontal[np.minimum(yi + 1, h - 1)] * wy
    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
    return np.ascontiguousarray(((resized - mean) / std).transpose(2, 0, 1)[None])


def detector(model_path):
    if model_path.suffix == ".hbm":
        import hbm_runtime

        rt = hbm_runtime.HB_HBMRuntime(str(model_path))
        model, = rt.model_names
        key, = rt.input_names[model]
        assert tuple(rt.input_shapes[model][key]) == (1, 3, 704, 704)
        assert rt.input_dtypes[model][key].name == "F32"
        rt.set_scheduling_params(bpu_cores={model: [0]})
        return lambda image: rt.run({model: {key: image}})[model]
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    providers = ["CPUExecutionProvider"]
    if "_ptq_" in model_path.name:
        from hmct.executor.ort2 import get_operators_path
        from onnxruntime_extensions import get_library_path
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
        opts.register_custom_ops_library(get_operators_path())
        opts.register_custom_ops_library(get_library_path())
    elif sys.platform == "win32":
        import torch
        if torch.cuda.is_available():
            providers.insert(0, ("CUDAExecutionProvider", {"use_tf32": "0"}))
    rt = ort.InferenceSession(str(model_path), sess_options=opts, providers=providers)
    print(rt.get_providers(), flush=True)
    names = [n.name for n in rt.get_outputs()]
    key = rt.get_inputs()[0].name
    return lambda image: dict(zip(names, rt.run(names, {key: image})))


def main(model_path, archive_path, output_path):
    infer = detector(model_path)
    detections, hashes = [], {}
    with ZipFile(archive_path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        categories = set(manifest["categories"])
        for index, item in enumerate(manifest["images"], 1):
            iid = item["id"]
            image = Image.open(BytesIO(archive.read(item["file_name"]))).convert("RGB")
            x = preprocess(image)
            hashes[iid] = hashlib.sha256(x).hexdigest()
            outputs = infer(x)
            boxes, logits = outputs["dets"][0], outputs["labels"][0]
            assert boxes.shape == (300, 4) and logits.shape == (300, 91)
            assert np.isfinite(boxes).all() and np.isfinite(logits).all()
            flat = logits.ravel()
            chosen = np.argsort(-flat, kind="stable")[:300]
            for label in chosen:
                row, cls = divmod(int(label), logits.shape[1])
                if cls not in categories:
                    continue
                score = float(1 / (1 + np.exp(-np.clip(flat[label], -80.0, 80.0))))
                cx, cy, w, h = boxes[row]
                xywh = [float((cx - w / 2) * image.width), float((cy - h / 2) * image.height),
                        float(w * image.width), float(h * image.height)]
                if score > 0.001 and w > 0 and h > 0:
                    detections.append(dict(image_id=iid, category_id=cls, score=score, bbox=xywh))
            if index % 50 == 0 or index == len(manifest["images"]):
                print(f"{index}/{len(manifest['images'])}", flush=True)
    output_path.write_text(json.dumps(dict(input_sha256=hashes, detections=detections,
                                          different_model_preprocess=True), separators=(",", ":")))


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
