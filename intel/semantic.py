from __future__ import annotations

import hashlib
import logging
from typing import Any, Sequence

import numpy as np

from core.contracts import Rect

logger = logging.getLogger(__name__)

MODEL_NAME = "BAAI/bge-small-en-v1.5"

EXAMPLES: dict[str, list[str]] = {
    "public": [
        "Breaking news: local transit authority announces weekend schedule updates.",
        "Read the full API reference and getting started guide in the docs.",
        "Install the package with pip install and import the client module.",
        "Python functions return None when there is no explicit return statement.",
        "Open Source License: permission is hereby granted, free of charge.",
        "Save changes, cancel, or reset all filters back to default.",
        "Click Next to continue to the tutorial overview page.",
        "Release notes highlight improved performance and minor bug fixes.",
        "File Edit View Selection Go Run Terminal Help",
        "Search documentation or browse topics by category.",
        "Weather forecast calls for partly cloudy skies and mild temperatures.",
        "How to configure keyboard shortcuts in your code editor.",
        "Table of contents: introduction, architecture, usage, and FAQ.",
        "Scientists publish new open dataset studying solar panel efficiency.",
        "Submit feedback or report an issue on the public repository.",
    ],
    "private_chat": [
        "Hey, did you tell Mom about the doctor visit yesterday?",
        "I am really stressed about our argument last night, can we talk?",
        "Don't forward this screenshot to anyone in the group chat.",
        "Meet me outside the apartment around eight, I have the spare key.",
        "Honestly I am thinking of quitting my job next month, keep it quiet.",
        "She asked me to pick up the kids from school after five.",
        "Why haven't you replied to my texts all afternoon?",
        "Let's keep our vacation plans between just the two of us.",
        "My brother is staying on the couch until he finds a new place.",
        "Please delete this message once you have read it.",
        "I cried during the call with my manager today, it was awful.",
        "Can you lend me some money until payday on Friday?",
        "Happy anniversary love, cannot wait to see you tonight.",
        "We should decide whether to break the lease before October.",
        "I felt really hurt when you skipped dinner with my parents.",
    ],
    "financial": [
        "Your monthly checking account statement is ready to download.",
        "Current savings balance after your latest direct deposit.",
        "Wire transfer completed to beneficiary bank account.",
        "Minimum payment due on your credit card statement next week.",
        "Total portfolio valuation across retirement and brokerage holdings.",
        "Direct debit scheduled for your home mortgage installment.",
        "Quarterly tax filing summary and net income deduction.",
        "Your payroll deposit has been posted to your bank account.",
        "Overdraft fee applied because available funds dropped below zero.",
        "Annual compensation package including base salary and bonus target.",
        "Insurance claim payout approved and sent via bank transfer.",
        "Transaction declined due to insufficient credit limit.",
        "Reimbursement payment sent to your linked debit card.",
        "Loan amortization schedule showing remaining principal owed.",
        "Expense report payout deposited into your primary checking account.",
    ],
    "medical": [
        "Blood test results show elevated cholesterol and low vitamin D.",
        "Prescribed dosage is two tablets daily after meals for seven days.",
        "Patient diagnosed with mild hypertension during annual physical exam.",
        "Follow-up appointment scheduled with the cardiologist next Tuesday.",
        "MRI scan findings indicate a minor tear in the right knee ligament.",
        "Medication refill ready for pickup at the local pharmacy.",
        "Summary of psychiatric therapy session and anxiety management plan.",
        "Lab report shows fasting glucose slightly above the normal range.",
        "Hospital discharge instructions following outpatient knee surgery.",
        "Allergy history lists severe reaction to penicillin antibiotics.",
        "Immunization record updated with latest tetanus booster shot.",
        "X-ray interpretation confirms hairline fracture of the left wrist.",
        "Referral letter to endocrinology specialist for thyroid evaluation.",
        "Health insurance explanation of benefits for emergency room visit.",
        "Symptom log tracking migraines, nausea, and sleep disruption.",
    ],
    "business_confidential": [
        "Strictly confidential board deck: Q4 revenue forecast and layoffs.",
        "Acquisition term sheet draft between legal counsel and founders.",
        "Internal memo: unreleased product launch date moved to March.",
        "Non-disclosure agreement covering proprietary manufacturing process.",
        "Executive compensation review and equity vesting adjustments.",
        "Vendor contract pricing table negotiated under NDA.",
        "Incident postmortem: internal database exposure affected enterprise users.",
        "Competitor analysis and confidential pricing strategy for renewal cycle.",
        "Pre-announcement earnings summary not for external distribution.",
        "Intellectual property filing strategy for upcoming patent claims.",
        "Internal audit report identifying compliance gaps in billing.",
        "Customer churn list with annual contract values for sales leadership.",
        "Merger integration timeline prepared exclusively for steering committee.",
        "Proprietary source architecture and internal security assessment.",
        "Confidential HR investigation notes regarding employee grievance.",
    ],
    "credentials": [
        "Enter your recovery codes and store them somewhere safe.",
        "Two-factor authentication backup phrases for account login.",
        "Temporary sign-in passcode sent to your registered mobile device.",
        "Master passphrase used to unlock the encrypted password vault.",
        "Copy this secret access token now, it will not be shown again.",
        "Service account credentials JSON for production database access.",
        "SSH private key fingerprint and passphrase for bastion server.",
        "Reset your account login using this one-time verification code.",
        "Administrator login username and initial setup password.",
        "Seed phrase words for restoring your hardware wallet.",
        "Bearer authorization header token for internal staging API.",
        "Security question answer: mother's maiden name and childhood street.",
        "PIN code required to authorize contactless card payments.",
        "Environment variables containing production secrets and webhook keys.",
        "VPN client configuration key and user authentication certificate.",
    ],
}


def _normalize_rows(vectors: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms = np.where(norms == 0.0, 1.0, norms)
    return vectors / norms


def _text_hash(text: str) -> bytes:
    return hashlib.blake2b(text.encode("utf-8"), digest_size=16).digest()


def group_paragraphs(lines: Sequence[tuple[Rect, str, float]]) -> list[list[int]]:
    """Group vertically neighbouring OCR lines into paragraph index lists."""
    if not lines:
        return []

    order = sorted(range(len(lines)), key=lambda i: (lines[i][0].y, lines[i][0].x))
    groups: list[list[int]] = []

    for idx in order:
        rect, _text, _conf = lines[idx]
        placed = False
        for group in reversed(groups):
            prev_rect = lines[group[-1]][0]
            h_ref = max(rect.h, prev_rect.h, 1)
            vert_gap = rect.y - (prev_rect.y + prev_rect.h)
            overlap = min(rect.x + rect.w, prev_rect.x + prev_rect.w) - max(rect.x, prev_rect.x)
            min_w = max(1, min(rect.w, prev_rect.w))
            if -0.3 * h_ref <= vert_gap <= 1.2 * h_ref and overlap >= 0.25 * min_w:
                group.append(idx)
                placed = True
                break
        if not placed:
            groups.append([idx])

    return groups


class _OnnxBgeEmbedder:
    """Runs BAAI/bge-small-en-v1.5 directly via onnxruntime + tokenizers (no mmh3)."""

    def __init__(self, model_name: str = MODEL_NAME, local_files_only: bool = True) -> None:
        from huggingface_hub import hf_hub_download
        import onnxruntime as ort
        from tokenizers import Tokenizer

        tok_path = hf_hub_download(
            repo_id=model_name,
            filename="tokenizer.json",
            local_files_only=local_files_only,
        )
        onnx_path = hf_hub_download(
            repo_id=model_name,
            filename="onnx/model.onnx",
            local_files_only=local_files_only,
        )
        self._tokenizer = Tokenizer.from_file(tok_path)
        self._tokenizer.enable_truncation(max_length=512)
        self._tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        options.add_session_config_entry("session.inter_op.allow_spinning", "0")
        self._session = ort.InferenceSession(onnx_path, sess_options=options, providers=["CPUExecutionProvider"])
        self._input_names = {inp.name for inp in self._session.get_inputs()}

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        encodings = self._tokenizer.encode_batch(list(texts))
        input_ids = np.array([e.ids for e in encodings], dtype=np.int64)
        attention_mask = np.array([e.attention_mask for e in encodings], dtype=np.int64)
        feed: dict[str, np.ndarray] = {
            "input_ids": input_ids,
            "attention_mask": attention_mask,
        }
        if "token_type_ids" in self._input_names:
            feed["token_type_ids"] = np.zeros_like(input_ids)
        hidden = self._session.run(None, feed)[0]
        # BGE uses CLS token pooling followed by L2 normalization.
        cls_vecs = np.asarray(hidden[:, 0, :], dtype=np.float32)
        return _normalize_rows(cls_vecs)


class SemanticClassifier:
    """Scores text against fixed class prototypes using BAAI/bge-small-en-v1.5."""

    def __init__(
        self,
        model_name: str = MODEL_NAME,
        embedder: Any | None = None,
        examples: dict[str, list[str]] | None = None,
        local_files_only: bool = True,
    ) -> None:
        self._model_name = model_name
        self._embedder = embedder
        self._examples = examples or EXAMPLES
        self._local_files_only = local_files_only
        self._proto_labels: list[str] = []
        self._proto_matrix: np.ndarray | None = None
        self._cache: dict[bytes, tuple[str, str, float]] = {}
        self._load_attempted = embedder is not None
        self.available = False
        if embedder is not None:
            self._init_prototypes()

    def _ensure_loaded(self) -> bool:
        if self.available:
            return True
        if self._load_attempted:
            return False

        self._load_attempted = True
        try:
            self._embedder = _OnnxBgeEmbedder(
                model_name=self._model_name,
                local_files_only=self._local_files_only,
            )
            self._init_prototypes()
            return self.available
        except Exception as exc:
            logger.warning("Semantic model unavailable: %s", type(exc).__name__)
            self.available = False
            return False

    def _init_prototypes(self) -> None:
        texts: list[str] = []
        labels: list[str] = []
        for cls_name, sentences in self._examples.items():
            for s in sentences:
                texts.append(s)
                labels.append(cls_name)
        vectors = np.asarray(list(self._embedder.embed(texts)), dtype=np.float32)
        self._proto_matrix = _normalize_rows(vectors)
        self._proto_labels = labels
        self.available = True

    def score(self, texts: Sequence[str]) -> list[tuple[str, str, float]]:
        """Score texts -> list of (label, category, margin).

        label is 'safe' if 'public' beats all private classes, else 'sensitive'.
        margin is the cosine similarity gap between public and the closest private class.
        """
        if not texts:
            return []
        if not self._ensure_loaded() or self._proto_matrix is None:
            return [("unknown", "no_model", 0.0) for _ in texts]

        keys = [_text_hash(t) for t in texts]
        missing_indices: list[int] = []
        missing_texts: list[str] = []
        for i, key in enumerate(keys):
            if key not in self._cache:
                missing_indices.append(i)
                missing_texts.append(texts[i])

        if missing_texts:
            emb = np.asarray(list(self._embedder.embed(missing_texts)), dtype=np.float32)
            emb = _normalize_rows(emb)
            sims = emb @ self._proto_matrix.T  # (n_missing, n_protos)

            for row_i, text_i in enumerate(missing_indices):
                row = sims[row_i]
                best_by_class: dict[str, float] = {}
                for proto_idx, cls_name in enumerate(self._proto_labels):
                    val = float(row[proto_idx])
                    if cls_name not in best_by_class or val > best_by_class[cls_name]:
                        best_by_class[cls_name] = val

                public_score = best_by_class.get("public", -1.0)
                private_items = [(c, s) for c, s in best_by_class.items() if c != "public"]
                if not private_items:
                    result = ("safe", "public", 1.0)
                else:
                    best_priv_cat, best_priv_score = max(private_items, key=lambda item: item[1])
                    if public_score >= best_priv_score:
                        result = ("safe", "public", public_score - best_priv_score)
                    else:
                        result = ("sensitive", best_priv_cat, best_priv_score - public_score)

                self._cache[keys[text_i]] = result

        return [self._cache[k] for k in keys]
