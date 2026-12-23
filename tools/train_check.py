"""Development diagnostic. Never pass any gold field into Verifier."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kgverify.engine import Verifier


def summarize(rows, key):
    count = Counter((x["gold"], x[key]) for x in rows)
    labels = ["SUPPORT", "CONTRADICT", "NOINFO"]
    f1 = []
    for label in labels:
        denom = sum(count[label, k] + count[k, label] for k in labels)
        f1.append(2 * count[label, label] / max(1, denom))
    print(key, "distribution", dict(Counter(x[key] for x in rows)),
          "accuracy", round(sum(count[k, k] for k in labels) / len(rows), 4),
          "macro-F1", round(sum(f1)/3, 4))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--findings", default="examples/findings.jsonl")
    args = parser.parse_args()
    raw_claims = Path("raw_data/data/claims_train.jsonl")
    if raw_claims.is_file():
        claims = list(map(json.loads, raw_claims.open(encoding="utf8")))
    else:
        with tarfile.open("data/scifact.tar.gz") as archive:
            claims = list(map(json.loads, archive.extractfile("data/claims_train.jsonl")))
    corpus = "raw_data/data/corpus.jsonl" if Path("raw_data/data/corpus.jsonl").is_file() else "data/corpus.jsonl"
    verifier = Verifier(corpus, args.findings, semantic=True)
    results = []
    with args.output.open("x", encoding="utf8") as f:
        for row in claims:
            pred = verifier.verify(row["claim"], row["id"])
            gold = {(int(d), s) for d, groups in row["evidence"].items()
                    for group in groups for s in group["sentences"]}
            labels = {g["label"] for groups in row["evidence"].values() for g in groups}
            def positions(field):
                return {(c["doc_id"], c["sent_id"]) for c in pred[field]}
            item = dict(id=row["id"], gold=next(iter(labels)) if len(labels)==1 else "NOINFO",
                        semantic=pred["label"], rules=pred["rules"]["label"],
                        method=pred["method"], has_gold=bool(gold),
                        retrieved=bool(positions("candidates") & gold),
                        cited=bool(positions("evidence") & gold),
                        cites=sorted(positions("evidence")), mixed=len(labels)>1)
            results.append(item)
            print(json.dumps(item), file=f, flush=True)
    print(verifier.stats)
    print("N", len(results), "mixed mapped to NOINFO", sum(r["mixed"] for r in results))
    for key in ["rules", "semantic"]:
        summarize(results, key)
    print("claims with any annotated sentence retrieved / with annotated evidence",
          sum(r["retrieved"] for r in results), sum(r["has_gold"] for r in results))
    print("claims with any annotated sentence cited / with citations",
          sum(r["cited"] for r in results), sum(bool(r["cites"]) for r in results))


if __name__ == "__main__":
    main()
