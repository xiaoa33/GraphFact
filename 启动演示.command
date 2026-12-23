#!/bin/zsh
set -eu
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
    python3 -m venv .venv
fi
if ! .venv/bin/python -c 'import onnxruntime, tokenizers, numpy; assert hasattr(tokenizers.Tokenizer,"encode")' 2>/dev/null; then
    .venv/bin/python -m pip install --cert /etc/ssl/cert.pem -r requirements.txt
fi
.venv/bin/python -m kgverify.models
for gf in "." "../GraphFact"; do
    db="$gf/build_graph/kg_ready/bundle/graph.sqlite"
    if [[ -f "$gf/retrieve_evidence.py" && -f "$db" && $(wc -c < "$db") -gt 1048576 ]]; then
        exec .venv/bin/python -m kgverify serve --graphfact "$gf" --semantic --port 0 --open
    fi
done
corpus=examples/corpus.jsonl
if [[ -f data/corpus.jsonl ]]; then
    corpus=data/corpus.jsonl
elif [[ -f raw_data/data/corpus.jsonl ]]; then
    corpus=raw_data/data/corpus.jsonl
fi
exec .venv/bin/python -m kgverify serve --semantic --corpus "$corpus" --findings examples/findings.jsonl --port 0 --open
