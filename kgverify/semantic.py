"""Two-stage retrieval and local NLI. Never consult annotations."""
import re
from collections import defaultdict
import numpy as np
from .dense import DenseIndex, Transformer

LABELS = ("CONTRADICT", "SUPPORT", "NOINFO")
SPECIES = re.compile(r"\b(mice|mouse|rats?|humans?|zebrafish|rabbits?|monkeys?|patients?)\b", re.I)
SIG = re.compile(r"\bsignificant(?:ly)?\b", re.I)
UNCERTAIN = re.compile(r"\b(?:whether|might|may|hypothes\w*|not (?:statistically )?significant\w*|non[- ]?significant\w*|no evidence)\b", re.I)
VALUE = re.compile(r"(?<![a-z0-9])\d+(?:\.\d+)?\s*(?:%|mg\b|kg\b|days?\b|years?\b|weeks?\b)", re.I)


def scope(text):
    return {"mouse" if w.lower() == "mice" else w.lower().rstrip("s")
            for w in SPECIES.findall(text)}


def compatible(claim, sentence):
    signed = lambda text: set(re.findall(r"\b[a-z]+\d+[+-](?![a-z0-9])", text.lower().replace("−", "-")))
    if signed(claim) != signed(sentence):
        return False
    if UNCERTAIN.search(sentence) or UNCERTAIN.search(claim):
        return False
    if SIG.search(claim) and not SIG.search(sentence):
        return False
    if scope(claim) != scope(sentence):
        return False
    quantities = lambda s: {x.lower().replace(" ", "") for x in VALUE.findall(s)}
    if not quantities(claim) <= quantities(sentence):
        return False
    if re.search(r"\bcaus(?:e|es|ed)\b", claim, re.I) and re.search(r"associat|correlat", sentence, re.I):
        return False
    return True


class Semantic:
    def __init__(self, docs, graph, digest):
        self.docs = docs
        self.dense = DenseIndex(docs, digest)
        self.nli = Transformer("nli")
        self.by_sentence = defaultdict(list)
        for f in graph:
            self.by_sentence[f["doc_id"], f["sent_id"]].append(f)

    def search(self, claim, lexical, top_k):
        union = {(c["doc_id"], c["sent_id"]): c for c in lexical}
        dense = dict(self.dense.search(claim, max(24, 4 * top_k)))
        for (doc, sid), score in dense.items():
            if score < 0.32 or (doc, sid) in union:
                continue
            union[doc, sid] = dict(doc_id=doc, sent_id=sid, title=self.docs[doc]["title"],
                text=self.docs[doc]["abstract"][sid], findings=list(self.by_sentence.get((doc, sid), [])),
                score=0., scores={"text": 0., "graph": 0.})
        for key, row in union.items():
            similarity = max(0., dense.get(key, 0.))
            row["scores"]["dense"] = similarity
            row["score"] = .55 * row["score"] + .45 * similarity
        return sorted(union.values(), key=lambda c: -c["score"])[:top_k]

    def infer(self, claim, candidates):
        scores = [None] * len(candidates)
        for i, c in enumerate(candidates):
            pair = (c["text"], claim)
            if len(self.nli.tokenizer.encode(*pair).ids) > 512:
                continue
            # Single-pair inference prevents INT8 dynamic-quantization padding drift across batch items.
            logits, _ = self.nli.run([pair])
            probs = np.exp(logits - logits.max(axis=1, keepdims=True))
            row = (probs / probs.sum(axis=1, keepdims=True))[0]
            scores[i] = dict(zip(LABELS, map(float, row)))
        return scores


def select(claim, candidates, scores, rule):
    # Protect decisive explicit rules and conflicting rule evidence.
    if rule["label"] != "NOINFO" or rule.get("conflict"):
        return None
    votes = []
    for i, (c, prob) in enumerate(zip(candidates, scores)):
        if not prob or not compatible(claim, c["text"]):
            continue
        check = rule["codes"][i]
        if check in {"scope", "quantity", "significance", "degree"}:
            continue
        label = max(prob, key=prob.get)
        if label == "NOINFO" or prob[label] < (.88 if label == "CONTRADICT" else .78):
            continue
        if c["scores"]["dense"] < .49 or c["score"] < .31:
            continue
        votes.append((c["score"] * prob[label], label, i))
    if not votes:
        return dict(label="NOINFO", citations=[], reason="候选原句未同时满足语义判定、相关性和限定条件要求。")
    rank, label, i = max(votes)
    if any(other != label and strength >= rank * .8 for strength, other, _ in votes):
        return dict(label="NOINFO", citations=[], reason="相关性接近的原句给出相反判断，需复核研究条件。")
    direction = "支持" if label == "SUPPORT" else "反驳"
    return dict(label=label, citations=[i],
                reason=f"本地语义模型判定候选 {i+1} {direction}命题。请核对下方原句及其研究背景。")
