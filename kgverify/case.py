"""Reproduce the controlled retrieval example in docs/成员B技术报告.md."""
from .io import load
from .retrieval import Index


def main():
    docs, graph = load("data/corpus.jsonl", "examples/findings.jsonl")
    claim = "Nortriptyline increased smoking cessation."
    print(claim)
    for name, findings in (("仅文本", []), ("图文联合", graph)):
        print(name)
        for rank, row in enumerate(Index(docs, findings).search(claim, 6), 1):
            print(f"{rank}. {row['doc_id']}/{row['sent_id']} {row['text'].strip()}")


if __name__ == "__main__":
    main()
