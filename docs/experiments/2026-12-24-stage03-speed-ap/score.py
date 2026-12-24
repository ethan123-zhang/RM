from pathlib import Path
import json
from pycocotools.coco import COCO
from pycocotools.cocoeval import COCOeval

root = Path("_probe/stage03-speed-ap").resolve()
source = root.parent/"stage03-coco-ap"
manifest = json.loads((source/"manifest.json").read_text())
ids = sorted(i["id"] for i in manifest["images"])
assert len(ids)==430 and not set(ids).intersection(manifest["calibration_ids"])
gt = COCO(str(source/"instances_val2017.json"))
def evaluate(path):
    data = json.loads(path.read_text())
    assert set(data["input_sha256"])==set(map(str,ids))
    metrics = COCOeval(gt,gt.loadRes(data["detections"]),"bbox")
    metrics.params.imgIds = ids
    metrics.params.catIds = manifest["categories"]
    metrics.evaluate()
    metrics.accumulate()
    metrics.summarize()
    return metrics.stats[:3].tolist()

if __name__=="__main__":
    result = evaluate(root/"yolo.json")
    (root/"metrics.json").write_text(json.dumps(result))
