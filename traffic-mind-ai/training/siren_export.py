"""Export the trained CNN to TorchScript (always) and ONNX (if the 'onnx' package is installed)."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import torch

from ai.siren import features as F
from ai.siren.model import SirenCNN

from .common import ROOT, sha256sum


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--models-dir", default=str(ROOT / "models"))
    a = ap.parse_args(argv)
    d = Path(a.models_dir) / "siren"
    ck = torch.load(d / "cnn.pt", map_location="cpu", weights_only=False)
    m = SirenCNN(F.N_MELS); m.load_state_dict(ck["state_dict"]); m.eval()
    ex = torch.zeros(1, 1, F.N_MELS, 1 + int(F.WINDOW_S * F.SR) // F.HOP)
    ts = torch.jit.trace(m, ex); ts.save(str(d / "cnn_torchscript.pt"))
    print("TorchScript:", d / "cnn_torchscript.pt", sha256sum(d / "cnn_torchscript.pt")[:16])
    try:
        torch.onnx.export(m, ex, str(d / "cnn.onnx"), input_names=["logmel"], output_names=["logits"], opset_version=17)
        print("ONNX:", d / "cnn.onnx")
    except Exception as exc:
        print(f"ONNX export skipped: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
