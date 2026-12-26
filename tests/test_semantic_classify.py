import numpy as np

from core.contracts import Rect
from intel.classify import classify
from intel.semantic import SemanticClassifier, group_paragraphs


class FakeEmbedder:
    """Deterministic keyword-projection embedder for fast offline tests."""

    _KEYS = ("public", "financial", "medical", "credentials")

    def embed(self, texts):
        vecs = []
        for t in texts:
            low = t.lower()
            v = np.array(
                [
                    1.0 if any(w in low for w in ("docs", "news", "save", "guide", "tutorial")) else 0.0,
                    1.0 if any(w in low for w in ("bank", "salary", "mortgage", "balance")) else 0.0,
                    1.0 if any(w in low for w in ("blood", "doctor", "diagnosis", "medication")) else 0.0,
                    1.0 if any(w in low for w in ("passphrase", "recovery", "secret", "vault")) else 0.0,
                ],
                dtype=np.float32,
            )
            if not np.any(v):
                v = np.array([0.5, 0.5, 0.0, 0.0], dtype=np.float32)
            vecs.append(v)
        return vecs


def _make_fake_semantic():
    examples = {
        "public": ["Read the docs guide"],
        "financial": ["Your bank balance statement"],
        "medical": ["Blood test diagnosis"],
        "credentials": ["Recovery passphrase vault"],
    }
    return SemanticClassifier(embedder=FakeEmbedder(), examples=examples)


def test_group_paragraphs_joins_close_overlapping_lines():
    lines = [
        (Rect(10, 10, 200, 20), "first line", 0.99),
        (Rect(10, 34, 190, 20), "second line", 0.99),
        (Rect(10, 200, 190, 20), "far away", 0.99),
    ]
    assert group_paragraphs(lines) == [[0, 1], [2]]


def test_semantic_score_and_cache():
    sem = _make_fake_semantic()
    out = sem.score(["Open the docs tutorial", "Check my bank mortgage"])
    assert out[0][0] == "safe"
    assert out[0][1] == "public"
    assert out[0][2] > 0.5
    assert out[1][0] == "sensitive"
    assert out[1][1] == "financial"
    assert out[1][2] > 0.5
    assert len(sem._cache) == 2


def test_classify_priority_rules_low_conf_and_semantic():
    sem = _make_fake_semantic()
    lines = [
        (Rect(0, 0, 200, 20), "alice@example.org", 0.99),
        (Rect(0, 100, 200, 20), "Open the docs tutorial", 0.5),
        (Rect(0, 200, 200, 20), "Open the docs tutorial", 0.95),
        (Rect(0, 300, 200, 20), "Check my bank mortgage", 0.95),
        (Rect(0, 400, 200, 20), "ambiguous line", 0.95),
    ]
    out = classify(lines, semantic=sem, safe_margin=0.08, sensitive_margin=0.04)
    assert [x[1] for x in out] == ["sensitive", "unknown", "safe", "sensitive", "unknown"]
    assert out[0][2] == "email"
    assert out[1][2] == "low_conf"
    assert out[3][2] == "financial"
    assert out[4][2] == "uncertain"


def test_classify_without_model_only_allows_ui_words():
    sem = SemanticClassifier()
    sem._load_attempted = True
    sem.available = False
    lines = [
        (Rect(0, 0, 100, 20), "Save", 0.99),
        (Rect(0, 80, 300, 20), "Some arbitrary news headline", 0.99),
    ]
    out = classify(lines, semantic=sem)
    assert out[0][1:] == ("safe", "public")
    assert out[1][1:] == ("unknown", "no_model")
