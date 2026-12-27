from __future__ import annotations

import re
from typing import Sequence

from core.contracts import Rect
from intel.rules import context as rules_context
from intel.rules import detect as rules_detect
from intel.rules import is_field_label_only
from intel.semantic import SemanticClassifier, group_paragraphs

MIN_OCR_CONF = 0.8
SAFE_MARGIN = 0.05
SENSITIVE_MARGIN = 0.04

UI_ALLOW_LIST = frozenset(
    {
        "file",
        "edit",
        "view",
        "selection",
        "go",
        "run",
        "terminal",
        "help",
        "home",
        "menu",
        "back",
        "next",
        "previous",
        "open",
        "close",
        "save",
        "cancel",
        "apply",
        "ok",
        "yes",
        "no",
        "done",
        "submit",
        "search",
        "settings",
        "copy",
        "paste",
        "cut",
        "undo",
        "redo",
        "refresh",
        "reload",
        "docs",
        "documentation",
        "learn more",
    }
)

_DEFAULT_SEMANTIC = SemanticClassifier()

def _is_allow_listed_ui(text: str) -> bool:
    normalized = re.sub(r"[\s:.\-_/|]+", " ", text.strip().lower()).strip()
    if not normalized:
        return False
    if normalized in UI_ALLOW_LIST:
        return True
    words = normalized.split()
    return len(words) <= 6 and all(w in UI_ALLOW_LIST for w in words)


def classify(
    lines: Sequence[tuple[Rect, str, float]],
    semantic: SemanticClassifier | None = None,
    safe_margin: float = SAFE_MARGIN,
    sensitive_margin: float = SENSITIVE_MARGIN,
) -> list[tuple[Rect, str, str]]:
    """Classify OCR lines into (Rect, label, category).

    label is one of 'safe', 'sensitive', or 'unknown'.
    """
    if not lines:
        return []

    sem = _DEFAULT_SEMANTIC if semantic is None else semantic
    ctx_hits = rules_context(lines)
    out: list[tuple[Rect, str, str] | None] = [None] * len(lines)
    semantic_candidates: list[int] = []

    for i, (rect, text, conf) in enumerate(lines):
        rule_cat = rules_detect(text)
        if rule_cat is not None:
            out[i] = (rect, "sensitive", rule_cat)
            continue
        if i in ctx_hits:
            out[i] = (rect, "sensitive", ctx_hits[i])
            continue
        if conf < MIN_OCR_CONF:
            out[i] = (rect, "unknown", "low_conf")
            continue
        # Exempt an exact label only after checking whether it is itself a value.
        if is_field_label_only(text):
            out[i] = (rect, "safe", "field_label")
            continue
        if _is_allow_listed_ui(text):
            out[i] = (rect, "safe", "public")
            continue
        semantic_candidates.append(i)

    if semantic_candidates:
        cand_lines = [lines[i] for i in semantic_candidates]
        groups = group_paragraphs(cand_lines)
        para_texts = [
            " ".join(cand_lines[g_idx][1].strip() for g_idx in group).strip()
            for group in groups
        ]

        scores = sem.score(para_texts)
        for group, (sem_label, sem_cat, margin) in zip(groups, scores):
            if sem_label == "unknown" and sem_cat == "no_model":
                for g_idx in group:
                    orig_i = semantic_candidates[g_idx]
                    rect, text, _conf = lines[orig_i]
                    if _is_allow_listed_ui(text):
                        out[orig_i] = (rect, "safe", "public")
                    else:
                        out[orig_i] = (rect, "unknown", "no_model")
                continue

            if sem_label == "safe" and margin >= safe_margin:
                final_label, final_cat = "safe", "public"
            elif sem_label == "sensitive" and margin >= sensitive_margin:
                final_label, final_cat = "sensitive", sem_cat
            else:
                final_label, final_cat = "unknown", "uncertain"

            for g_idx in group:
                orig_i = semantic_candidates[g_idx]
                rect = lines[orig_i][0]
                out[orig_i] = (rect, final_label, final_cat)

    return [item for item in out if item is not None]
