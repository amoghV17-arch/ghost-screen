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


def test_group_paragraphs_does_not_join_unrelated_nearly_touching_columns():
    lines = [(Rect(0, 0, 200, 20), 'first', .99),
             (Rect(199, 24, 200, 20), 'second', .99)]
    assert group_paragraphs(lines) == [[0], [1]]


def test_generic_field_labels_remain_readable_but_values_stay_sensitive():
    class SensitiveSemantic:
        def score(self, texts):
            return [('sensitive', 'financial', 0.9) for _ in texts]
    labels = ['Account Summary', 'Account Balance:', 'Available Balance:',
              'Card Number:', 'PAN:', 'Aadhaar:', 'Email:', 'Phone:', 'Your OTP is']
    lines = [(Rect(20, i * 80, 150, 20), text, .99) for i, text in enumerate(labels)]
    lines += [(Rect(220, 80, 150, 20), '$1,250.00', .99),
              (Rect(220, 640, 150, 20), '482910', .99)]
    out = classify(lines, semantic=SensitiveSemantic())
    assert [item[1] for item in out[:len(labels)]] == ['safe'] * len(labels)
    assert [item[1] for item in out[len(labels):]] == ['sensitive', 'sensitive']


def test_field_label_exemption_never_exempts_value_or_low_confidence():
    sem = _make_fake_semantic()
    lines = [(Rect(0, 0, 200, 20), 'Password: FakePassword!9', .99),
             (Rect(0, 100, 200, 20), 'Password:', .5)]
    out = classify(lines, semantic=sem)
    assert out[0][1] == 'sensitive'
    assert out[1][1] == 'unknown'


def test_common_navigation_words_stay_readable_unless_they_are_values():
    class SensitiveSemantic:
        def score(self, texts):
            return [('sensitive', 'financial', .9) for _ in texts]
    lines = [(Rect(0, 0, 100, 20), 'Home', .99),
             (Rect(0, 100, 120, 20), 'Password:', .99),
             (Rect(130, 100, 100, 20), 'Save', .99)]
    out = classify(lines, semantic=SensitiveSemantic())
    assert out[0][1] == 'safe'
    assert out[2][1] == 'sensitive'


def test_value_that_matches_a_generic_field_label_stays_sensitive():
    sem = _make_fake_semantic()
    lines = [(Rect(0, 0, 110, 20), 'Password:', .99),
             (Rect(130, 0, 100, 20), 'Email', .99)]
    out = classify(lines, semantic=sem)
    assert out[1][1] == 'sensitive'


def test_fake_bank_rows_keep_generic_labels_and_cover_all_values():
    class SensitiveSemantic:
        def score(self, texts):
            return [('sensitive', 'financial', .9) for _ in texts]
    rows = [
        ('Account Balance:', '₹42,800.25'),
        ('Available Balance:', '$1,250.00'),
        ('Card Number:', '4532 0151 1283 0366'),
        ('PAN:', 'ABCDE1234F'),
        ('Aadhaar:', '2345 6789 0123'),
        ('Email:', 'fake.demo@example-bank.test'),
        ('Phone:', '+91 98765 43210'),
        ('Your OTP is', '482910'),
    ]
    lines = []
    for i, (label, value) in enumerate(rows):
        lines.append((Rect(20, i * 48, 150, 20), label, .99))
        lines.append((Rect(220, i * 48, 200, 20), value, .99))
    out = classify(lines, semantic=SensitiveSemantic())
    assert all(out[i * 2][1] == 'safe' for i in range(len(rows)))
    assert all(out[i * 2 + 1][1] == 'sensitive' for i in range(len(rows)))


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
