"""
Score the analysis engine against labelled complaints.

    python tests/evaluate.py                   all splits
    python tests/evaluate.py independent -v    one split, listing every error

Only `independent` was never used for tuning or training. The other splits were
used during development, so their scores are optimistic.
"""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from services.text_analysis import analyse  # noqa: E402


SPLITS = ["dev", "holdout", "blind", "final", "independent"]


def load(split=None):
    for path in sorted((ROOT / "tests" / "data").glob("complaints*.psv")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line and not line.startswith("#"):
                row = line.split("|", 4)
                if split in (None, row[0]):
                    yield row


def score(split):
    c, errors = Counter(), []
    for _, category, risk, quality, text in load(split):
        r = analyse(text)
        c["n"] += 1
        c["category"] += r.category == category
        c["risk"] += r.risk_level == risk
        c["quality"] += r.quality == quality
        if risk == "HIGH":
            c["high"] += 1
            c["high_found"] += r.risk_level == "HIGH"
            c["high_as_low"] += r.risk_level == "LOW"
        elif r.risk_level == "HIGH":
            c["false_high"] += 1
        c["real_rejected"] += quality != "REJECT" and r.quality == "REJECT"
        if (r.category, r.risk_level, r.quality) != (category, risk, quality):
            errors.append(f"want {category}/{risk}/{quality} got {r.category}/{r.risk_level}/{r.quality} loss={r.loss} {r.signals}\n    {text[:150]}")
    return c, errors


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "-v"]
    for split in args or SPLITS:
        c, errors = score(split)
        n = c["n"]
        if not n:
            continue
        print(f"{split}: n={n} category={c['category']/n:.0%} risk={c['risk']/n:.0%} quality={c['quality']/n:.0%} "
              f"high-risk found={c['high_found']}/{c['high']} HIGH graded LOW={c['high_as_low']} false-high={c['false_high']} real complaints rejected={c['real_rejected']}")
        if "-v" in sys.argv:
            print("\n".join(errors))
