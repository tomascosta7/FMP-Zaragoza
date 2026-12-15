"""Fine-tune the detector on the Studio labels (Zaragoza / opponent / referee / ball) and export it
for the tracker.

Runs on the Mac (Apple GPU through PyTorch MPS) or on Google Colab (CUDA). Needs:
    pip install ultralytics            # once, in the zgz-tracking environment

Usage (from the FMP-Zaragoza folder):
    python src/universe/train_detector.py --dataset data/zaragoza_universe/datasets/zgz_v1 --epochs 80
Output:
    models/zgz_detector_v1.pt / .onnx (1280x736, ready for track_clip.py --model)
    models/zgz_detector_v1_report.json (mAP per class on the validation frames)
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", type=Path, default=ROOT / "data/zaragoza_universe/datasets/zgz_v1")
    ap.add_argument("--base", default="yolo11s.pt", help="Starting weights (COCO pre-trained)")
    ap.add_argument("--epochs", type=int, default=80)
    ap.add_argument("--imgsz", type=int, default=1280)
    ap.add_argument("--batch", type=int, default=4, help="4 fits in 24 GB on the M5 at 1280")
    ap.add_argument("--name", default="zgz_detector_v1")
    ap.add_argument("--device", default=None, help="mps (Mac), 0 (CUDA) or cpu; default: best available")
    a = ap.parse_args()

    import torch
    from ultralytics import YOLO

    device = a.device or ("mps" if torch.backends.mps.is_available() else "0" if torch.cuda.is_available() else "cpu")
    data_yaml = a.dataset / "data.yaml"
    # The exported data.yaml stores an absolute path of the machine that exported it: rewrite it here.
    txt = data_yaml.read_text().splitlines()
    txt = [f"path: {a.dataset.resolve()}" if line.startswith("path:") else line for line in txt]
    data_yaml.write_text("\n".join(txt) + "\n")

    model = YOLO(a.base)
    model.train(data=str(data_yaml), epochs=a.epochs, imgsz=a.imgsz, batch=a.batch, device=device,
                project=str(ROOT / "models" / "runs"), name=a.name, exist_ok=True,
                patience=20, cos_lr=True, close_mosaic=10,
                # broadcast video: keep colours (team kits!) but vary brightness and scale
                hsv_h=0.0, hsv_s=0.3, hsv_v=0.3, fliplr=0.5, mosaic=1.0, scale=0.4)
    best = ROOT / "models" / "runs" / a.name / "weights" / "best.pt"
    out_pt = ROOT / "models" / f"{a.name}.pt"
    shutil.copy(best, out_pt)
    trained = YOLO(str(out_pt))
    metrics = trained.val(data=str(data_yaml), imgsz=a.imgsz, device=device)
    names = trained.names
    report = {"device": device, "epochs": a.epochs, "map50": float(metrics.box.map50), "map50_95": float(metrics.box.map),
              "per_class_map50_95": {names[i]: float(v) for i, v in enumerate(metrics.box.maps)}}
    onnx = trained.export(format="onnx", imgsz=[736, 1280], dynamic=False, simplify=True, opset=17)
    shutil.move(onnx, ROOT / "models" / f"{a.name}.onnx")
    (ROOT / "models" / f"{a.name}_report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    print(f"Model ready: models/{a.name}.onnx")


if __name__ == "__main__":
    main()
