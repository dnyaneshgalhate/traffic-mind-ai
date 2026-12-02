"""Experiment B - lightweight CNN on log-Mel spectrogram windows computed directly from the WAVs."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

from ai.siren import features as F
from ai.siren.model import SirenCNN

from .common import ROOT, classification_metrics, now_iso, save_confusion_png, seed_everything, write_json
from .siren_data import build_manifest, drop_duplicates, split_groups
from .siren_prep import build, clip_level


def augment(x: torch.Tensor, g: torch.Generator) -> torch.Tensor:
    """Mel-domain augmentation (train only): time roll, SpecAugment masks, small noise, level shift."""
    x = x.clone()
    b, _, m, t = x.shape
    for i in range(b):
        s = int(torch.randint(-10, 11, (1,), generator=g))
        x[i] = torch.roll(x[i], s, dims=-1)
        f0 = int(torch.randint(0, m - 6, (1,), generator=g)); fw = int(torch.randint(0, 7, (1,), generator=g))
        x[i, :, f0:f0 + fw] = 0
        t0 = int(torch.randint(0, t - 12, (1,), generator=g)); tw = int(torch.randint(0, 13, (1,), generator=g))
        x[i, :, :, t0:t0 + tw] = 0
    x = x + 0.01 * torch.randn(x.shape, generator=g) + (torch.rand((b, 1, 1, 1), generator=g) - 0.5) * 0.08
    return x.clamp(0, 1)


def predict(model: nn.Module, X: np.ndarray, bs: int = 256) -> np.ndarray:
    model.eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(X), bs):
            xb = torch.from_numpy(X[i:i + bs].astype(np.float32))[:, None]
            out.append(torch.softmax(model(xb), 1)[:, 1].numpy())
    return np.concatenate(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dest", default=str(ROOT / "data" / "siren"))
    ap.add_argument("--models-dir", default=str(ROOT / "models"))
    ap.add_argument("--reports-dir", default=str(ROOT / "reports"))
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--patience", type=int, default=6)
    ap.add_argument("--batch-size", type=int, default=64)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--max-windows", type=int, default=6)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--group-regex")
    a = ap.parse_args(argv)
    seed_everything(a.seed)
    torch.set_num_threads(max(1, min(8, torch.get_num_threads())))
    dest, reports, models = Path(a.dest), Path(a.reports_dir), Path(a.models_dir) / "siren"
    items = build_manifest(dest, a.group_regex)
    if not items:
        raise SystemExit(f"No audio under {dest}/audio - run siren_setup_dataset first")
    items, dups = drop_duplicates(items)
    parts = split_groups(items, a.seed)
    sizes = {k: len(v) for k, v in parts.items()}
    print(f"Clips after de-dup: {sizes} (removed {len(dups)} duplicates). Building log-Mel windows (cached) ...")
    cache = dest / "cache"
    Xtr, ytr, _ = build(parts["train"], "logmel", a.max_windows, cache, "train")
    Xva, yva, cva = build(parts["val"], "logmel", a.max_windows, cache, "val")
    Xte, yte, cte = build(parts["test"], "logmel", a.max_windows, cache, "test")
    model = SirenCNN(F.N_MELS)
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=1e-3)
    sched = torch.optim.lr_scheduler.ReduceLROnPlateau(opt, factor=0.5, patience=2)
    lossf = nn.CrossEntropyLoss()
    g = torch.Generator().manual_seed(a.seed)
    hist = {"epoch": [], "train_loss": [], "val_loss": [], "val_f1": [], "val_acc": []}
    best, best_state, bad = 1e9, None, 0
    t0 = time.time()
    for ep in range(1, a.epochs + 1):
        model.train()
        perm = torch.randperm(len(Xtr), generator=g).numpy()
        tl, n = 0.0, 0
        for i in range(0, len(perm), a.batch_size):
            idx = perm[i:i + a.batch_size]
            xb = augment(torch.from_numpy(Xtr[idx].astype(np.float32))[:, None], g)
            yb = torch.from_numpy(ytr[idx]).long()
            opt.zero_grad(); loss = lossf(model(xb), yb); loss.backward(); opt.step()
            tl += loss.item() * len(idx); n += len(idx)
        pv = predict(model, Xva)
        vl = float(lossf(torch.log(torch.stack([torch.from_numpy(1 - pv), torch.from_numpy(pv)], 1).clamp_min(1e-7)),
                         torch.from_numpy(yva).long()))
        vm = classification_metrics(yva, pv)
        sched.step(vl)
        for k, v in zip(hist, (ep, tl / n, vl, vm["f1"], vm["accuracy"])):
            hist[k].append(v)
        print(f"epoch {ep:02d}  train_loss {tl / n:.4f}  val_loss {vl:.4f}  val_f1 {vm['f1']:.4f}  val_acc {vm['accuracy']:.4f}", flush=True)
        if vl < best - 1e-4:
            best, bad = vl, 0
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
            models.mkdir(parents=True, exist_ok=True)
            torch.save({"state_dict": best_state, "params": F.PARAMS, "classes": ["road_noise", "siren"], "epoch": ep},
                       models / "cnn.pt")  # checkpoint on every improvement
        else:
            bad += 1
            if bad >= a.patience:
                print(f"Early stopping at epoch {ep} (patience {a.patience})"); break
    model.load_state_dict(best_state)
    pw = predict(model, Xte)
    win = classification_metrics(yte, pw)
    cp, cy = clip_level(pw, yte, cte)
    clip = classification_metrics(cy, cp)
    # latency of the real live path: log-Mel + forward for one 2 s window
    y0 = (np.random.RandomState(0).randn(int(F.SR * F.WINDOW_S)) * 0.1).astype(np.float32)
    F.logmel(y0)
    ts = []
    for _ in range(30):
        s = time.perf_counter()
        with torch.no_grad():
            model(torch.from_numpy(F.logmel(y0))[None, None])
        ts.append((time.perf_counter() - s) * 1000)
    latency = {"median_ms_per_window": float(np.median(ts)), "includes": "log-Mel + CNN forward (CPU)"}
    meta = {"trained_at": now_iso(), "seed": a.seed, "epochs_run": len(hist["epoch"]), "split": {**sizes, "duplicates_removed": len(dups)},
            "torch": torch.__version__, "preprocessing": F.PARAMS,
            "metrics": clip, "metrics_window_level": win, "latency": latency}
    write_json(models / "cnn.json", meta)
    write_json(reports / "siren_cnn_report.json", {"experiment": "B-cnn-logmel", **meta, "history": hist,
               "caveats": ["No recording-source IDs in the dataset: grouping is per clip (or --group-regex); windows from a clip never cross partitions."]})
    save_confusion_png(clip["confusion_matrix"]["matrix"], reports / "siren_cnn_confusion.png", "CNN (test, clip level)")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 2, figsize=(9, 3.2))
    ax[0].plot(hist["epoch"], hist["train_loss"], label="train"); ax[0].plot(hist["epoch"], hist["val_loss"], label="val")
    ax[0].set_title("loss"); ax[0].legend()
    ax[1].plot(hist["epoch"], hist["val_f1"], label="val F1"); ax[1].plot(hist["epoch"], hist["val_acc"], label="val acc")
    ax[1].set_title("validation"); ax[1].legend()
    fig.tight_layout(); fig.savefig(reports / "siren_cnn_curves.png", dpi=130); plt.close(fig)
    print(f"\nTEST (clip level)  acc={clip['accuracy']:.4f} prec={clip['precision']:.4f} rec={clip['recall']:.4f} "
          f"f1={clip['f1']:.4f} auc={clip['roc_auc']} FPR={clip['false_positive_rate']}  latency={latency['median_ms_per_window']:.1f} ms")
    print(f"Saved {models / 'cnn.pt'}  reports in {reports}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
