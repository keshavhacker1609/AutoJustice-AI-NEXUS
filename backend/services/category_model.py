"""
Statistical category model for narratives the rules do not recognise.

A TF-IDF + logistic regression classifier trained in-process, on first use, from
backend/data/training_complaints.psv (about a second). Training from text avoids
shipping version-dependent pickles and keeps the training data reviewable.
"""
import logging
import threading
from pathlib import Path
from typing import Dict, Optional

logger = logging.getLogger(__name__)

TRAINING_FILE = Path(__file__).resolve().parent.parent / "data" / "training_complaints.psv"

_lock = threading.Lock()
_model = None
_failed = False


def _load_rows():
    texts, labels = [], []
    for line in TRAINING_FILE.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            label, text = line.split("|", 1)
            labels.append(label)
            texts.append(text)
    return texts, labels


def _train():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline, make_union

    texts, labels = _load_rows()
    model = make_pipeline(
        make_union(
            TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True),
            TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True),
        ),
        LogisticRegression(C=20, max_iter=2000, class_weight="balanced"),
    )
    model.fit(texts, labels)
    logger.info("Category model trained on %d examples", len(texts))
    return model


def warm_up() -> bool:
    """Train the model if needed. Returns False when it is unavailable."""
    global _model, _failed
    if _model is None and not _failed:
        with _lock:
            if _model is None and not _failed:
                try:
                    _model = _train()
                except Exception:
                    _failed = True
                    logger.exception("Category model unavailable; using rules only")
    return _model is not None


def predict_all(text: str) -> Optional[Dict[str, float]]:
    """Return a probability per category, or None if the model cannot be used."""
    if not warm_up():
        return None
    return dict(zip(map(str, _model.classes_), map(float, _model.predict_proba([text])[0])))
