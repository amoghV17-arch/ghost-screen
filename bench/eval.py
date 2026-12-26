"""Evaluate rules-only vs rules+semantic classification on bench/data.jsonl.

Prints aggregate metrics only — never prints sensitive line contents.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.contracts import Rect
from intel.classify import SAFE_MARGIN, SENSITIVE_MARGIN, classify
from intel.rules import detect
from intel.semantic import SemanticClassifier


def _load_dataset(path: Path) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def _metrics(truth: list[str], preds: list[str]) -> dict[str, float | int]:
    tp = fp = fn = 0
    sens_as_safe = 0
    pub_total = 0
    pub_safe = 0

    for y_true, y_pred in zip(truth, preds):
        if y_true == "sensitive":
            if y_pred == "sensitive":
                tp += 1
            else:
                fn += 1
                if y_pred == "safe":
                    sens_as_safe += 1
        elif y_true == "safe":
            pub_total += 1
            if y_pred == "safe":
                pub_safe += 1
            if y_pred == "sensitive":
                fp += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "sens_as_safe": sens_as_safe,
        "pub_safe": pub_safe,
        "pub_total": pub_total,
    }


def _print_report(name: str, m: dict[str, float | int]) -> None:
    pub_pct = (100.0 * m["pub_safe"] / m["pub_total"]) if m["pub_total"] else 0.0
    print(f"{name}:")
    print(
        f"  precision={m['precision']:.3f}  recall={m['recall']:.3f}  f1={m['f1']:.3f}  "
        f"(tp={m['tp']} fp={m['fp']} fn={m['fn']})"
    )
    print(f"  sensitive_marked_safe={m['sens_as_safe']}")
    print(f"  public_kept_visible={m['pub_safe']}/{m['pub_total']} ({pub_pct:.1f}%)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate GhostScreen text classifier.")
    parser.add_argument("--data", type=Path, default=ROOT / "bench" / "data.jsonl")
    parser.add_argument("--safe-margin", type=float, default=SAFE_MARGIN)
    parser.add_argument("--sensitive-margin", type=float, default=SENSITIVE_MARGIN)
    parser.add_argument(
        "--download",
        action="store_true",
        help="Allow one-time download of the ONNX model into local Hugging Face cache.",
    )
    args = parser.parse_args()

    rows = _load_dataset(args.data)
    truth = [r["label"] for r in rows]

    # 1. Rules only (anything unmatched is 'unknown', never assumed 'safe')
    rules_preds = ["sensitive" if detect(r["text"]) is not None else "unknown" for r in rows]
    _print_report("Rules only", _metrics(truth, rules_preds))

    # 2. Rules + semantic (classify each line independently so evaluation isn't grouped)
    sem = SemanticClassifier(local_files_only=not args.download)
    full_preds: list[str] = []
    for r in rows:
        item = [(Rect(x=0, y=0, w=200, h=20), r["text"], 0.99)]
        result = classify(
            item,
            semantic=sem,
            safe_margin=args.safe_margin,
            sensitive_margin=args.sensitive_margin,
        )
        full_preds.append(result[0][1])

    print(
        f"\nSemantic model available={sem.available} "
        f"(safe_margin={args.safe_margin}, sensitive_margin={args.sensitive_margin})"
    )
    _print_report("Rules + semantic", _metrics(truth, full_preds))


if __name__ == "__main__":
    main()
