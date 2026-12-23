"""Sentence retrieval from SciFact text and an optional findings graph."""

import heapq
import math
import re
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache


_TOKEN = re.compile(
    r"[^\W\d_]+(?:\d+[^\W\d_]*)+(?:\+/-|\+(?!\d)|-(?![^\W_]))?"
    r"|[^\W\d_]+|\d+(?:\.\d+)?"
)
_MINUS = str.maketrans("−–", "--")
_STOP = frozenset(
    "a an and are as at be been being by can could did do does for from had has "
    "have how i in into is it its may might of on or our should than that the "
    "their them then there these they this those to was we were what when where "
    "which who will with would s".split()
)
_IRREGULAR = {"mice": "mouse", "children": "child", "men": "man", "women": "woman"}
_K1 = 1.2
_SENTENCE_B = 0.75
_TITLE_B = 0.30
_TITLE_WEIGHT = 0.35
_CONTEXT_WEIGHT = 0.25
_TEXT_WEIGHT = 0.68
_DIRECT_ONE = 0.57
_DIRECT_BOTH = 1.0
_PARTIAL_ONE = 0.34
_PARTIAL_BOTH = 0.46
_HOP_WEIGHT = 0.26
_MAX_BRIDGES = 32
_MAX_BRIDGE_DEGREE = 64


@lru_cache(maxsize=32768)
def _stem(word):
    if not word.isalpha():
        return word
    if word in _IRREGULAR:
        return _IRREGULAR[word]
    if len(word) > 4 and word.endswith("ies"):
        word = word[:-3] + "y"
    elif len(word) > 4 and word.endswith(("ches", "shes", "sses", "xes", "zzes")):
        word = word[:-2]
    elif len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    for suffix, replacement in (("ation", "ate"), ("ment", ""), ("ing", ""), ("ed", "")):
        if len(word) >= len(suffix) + 4 and word.endswith(suffix):
            word = word[:-len(suffix)] + replacement
            if suffix in ("ing", "ed") and word[-1] == word[-2] and word[-1] not in "lsz":
                word = word[:-1]
            break
    if len(word) > 4 and word.endswith("e"):
        word = word[:-1]
    return word


def _terms(text):
    words = _TOKEN.findall(unicodedata.normalize("NFKC", text).casefold().translate(_MINUS))
    return tuple(_stem(word) for word in words if word not in _STOP)


class Index:
    """Build once from io.load output. Search uses only local query state."""

    def __init__(self, docs, graph):
        self._docs = docs
        self._sentences = []
        self._postings = defaultdict(list)
        self._idf = {}
        self._body_df = Counter()
        self._findings = defaultdict(list)
        self._edges = []
        self._incident = defaultdict(list)
        self._phrase_lengths = defaultdict(set)
        self._entity_phrases = defaultdict(list)
        self._build_text_index()
        self._build_graph_index(graph)

    def _build_text_index(self):
        titles = {}
        sentence_counts = []
        document_df = Counter()
        for doc_id, doc in sorted(self._docs.items()):
            title_terms = _terms(doc["title"])
            titles[doc_id] = (Counter(title_terms), len(title_terms))
            body_terms = set()
            for sent_id, sentence in enumerate(doc["abstract"]):
                self._sentences.append((doc_id, sent_id))
                terms = _terms(sentence)
                sentence_counts.append((Counter(terms), len(terms)))
                body_terms.update(terms)
            self._body_df.update(body_terms)
            document_df.update(body_terms.union(title_terms))

        n = len(self._sentences)
        avg_sentence = max(1, sum(length for _, length in sentence_counts) / max(n, 1))
        avg_title = max(1, sum(length for _, length in titles.values()) / max(len(titles), 1))
        for sentence_index, ((doc_id, _), (sentence, length)) in enumerate(
            zip(self._sentences, sentence_counts)
        ):
            title, title_length = titles[doc_id]
            sentence_norm = 1 - _SENTENCE_B + _SENTENCE_B * length / avg_sentence
            title_norm = 1 - _TITLE_B + _TITLE_B * title_length / avg_title
            for term in sentence.keys() | title.keys():
                frequency = sentence[term] / sentence_norm + _TITLE_WEIGHT * title[term] / title_norm
                weight = frequency / (_K1 + frequency)
                self._postings[term].append((sentence_index, weight, term in sentence))
        corpus_size = len(self._docs)
        for term in self._postings:
            df = document_df[term]
            self._idf[term] = math.log1p((corpus_size - df + 0.5) / (df + 0.5))

    def _build_graph_index(self, graph):
        sentence_indices = {key: i for i, key in enumerate(self._sentences)} if graph else {}
        for finding in graph:
            sentence_index = sentence_indices[finding["doc_id"], finding["sent_id"]]
            self._findings[sentence_index].append(finding)

        # Order expansion by finding ID, while preserving original findings per sentence.
        for finding in sorted(graph, key=lambda item: item["id"]):
            sentence_index = sentence_indices[finding["doc_id"], finding["sent_id"]]
            endpoints = []
            for side in ("subject", "object"):
                aliases = (finding[side], *finding.get(f"{side}_aliases", ()))
                endpoints.append(tuple(sorted({_terms(alias) for alias in aliases} - {()})))
            edge = len(self._edges)
            self._edges.append((sentence_index, *endpoints))
            for side, phrases in enumerate(endpoints):
                for phrase in phrases:
                    self._incident[phrase].append((edge, side))
                    self._phrase_lengths[phrase[0]].add(len(phrase))
        for phrase in self._incident:
            if len(phrase) > 1 and len(self._incident[phrase]) <= _MAX_BRIDGE_DEGREE:
                for term in sorted(set(phrase)):
                    if self._rare_term(term):
                        self._entity_phrases[term].append(phrase)

    def _rare_term(self, term):
        frequency = self._body_df[term]
        if any(char.isdigit() for char in term):
            return term[0].isalpha() and frequency <= max(1, len(self._docs) // 20)
        return len(term) >= 5 and 0 < frequency <= min(20, len(self._docs) // 10)

    def _text_scores(self, query):
        scores = defaultdict(float)
        body_weight = defaultdict(float)
        document_terms = defaultdict(set)
        field_terms = defaultdict(set)
        idf_total = sum(self._idf.get(term, 0.0) for term in query)
        if not idf_total:
            return {}
        required_overlap = min(2, len(query))
        rare_body = set()
        for term in query:
            idf = self._idf.get(term, 0.0)
            rare = self._rare_term(term)
            for sentence, weight, in_body in self._postings.get(term, ()):
                scores[sentence] += idf * weight
                field_terms[sentence].add(term)
                if in_body:
                    body_weight[sentence] += idf
                    document_terms[self._sentences[sentence][0]].add(term)
                    if rare:
                        rare_body.add(sentence)
        result = {}
        for sentence, local_weight in body_weight.items():
            doc_id, _ = self._sentences[sentence]
            context = document_terms[doc_id] - field_terms[sentence]
            if len(field_terms[sentence]) < required_overlap and sentence not in rare_body and not context:
                continue
            score = (scores[sentence] / idf_total) * (0.60 + 0.40 * local_weight / idf_total)
            context_coverage = sum(self._idf[term] for term in query if term in context) / idf_total
            result[sentence] = score + (1 - score) * _CONTEXT_WEIGHT * context_coverage * (
                local_weight / idf_total
            )
        return result

    def _graph_scores(self, query):
        matches = defaultdict(set)
        for offset, term in enumerate(query):
            for size in self._phrase_lengths.get(term, ()):
                phrase = query[offset:offset + size]
                if len(phrase) == size:
                    for edge, side in self._incident.get(phrase, ()):
                        matches[edge].add(side)

        scores = defaultdict(float)
        bridges = set()
        for edge in sorted(matches):
            sentence, subject, obj = self._edges[edge]
            sides = matches[edge]
            direct = _DIRECT_BOTH if len(sides) == 2 else _DIRECT_ONE
            scores[sentence] = max(scores[sentence], direct)
            # Follow the actual finding from each matched endpoint to its opposite end.
            if 0 in sides:
                bridges.update(obj)
            if 1 in sides:
                bridges.update(subject)

        # Only direct matches seed expansion. Newly visited findings are never expanded.
        available = [
            phrase for phrase in bridges
            if len(self._incident[phrase]) <= _MAX_BRIDGE_DEGREE
            and any(edge not in matches for edge, _ in self._incident[phrase])
        ]
        for phrase in heapq.nsmallest(_MAX_BRIDGES, available, key=lambda p: (len(self._incident[p]), p)):
            hop_score = _HOP_WEIGHT / math.sqrt(max(1.0, len(self._incident[phrase]) / 8))
            for edge, _ in self._incident[phrase]:
                sentence = self._edges[edge][0]
                scores[sentence] = max(scores[sentence], hop_score)

        # Incomplete entity names can retrieve the finding itself. They do not seed hops.
        query_terms = set(query)
        phrases = {
            phrase for term in sorted(query_terms) for phrase in self._entity_phrases.get(term, ())
        }
        partial = defaultdict(set)
        for phrase in phrases:
            phrase_terms = set(phrase)
            overlap = phrase_terms & query_terms
            if len(overlap) * 2 < len(phrase_terms):
                continue
            if any(
                term.endswith(("+", "-", "+/-")) and term not in query_terms
                for term in phrase_terms
            ):
                continue
            if len(overlap) == 1 and not any(char.isdigit() for char in next(iter(overlap))):
                continue
            for edge, side in self._incident[phrase]:
                if side not in matches.get(edge, ()):
                    partial[edge].add(side)
        for edge, sides in partial.items():
            sentence = self._edges[edge][0]
            score = _PARTIAL_BOTH if len(sides) == 2 else _PARTIAL_ONE
            scores[sentence] = max(scores[sentence], score)
        return scores

    def search(self, claim, top_k):
        query = _terms(claim)
        if not query or top_k <= 0:
            return []
        text_scores = self._text_scores(tuple(dict.fromkeys(query)))
        graph_scores = self._graph_scores(query)
        combined = {
            sentence: _TEXT_WEIGHT * text_scores.get(sentence, 0.0)
            + (1 - _TEXT_WEIGHT) * graph_scores.get(sentence, 0.0)
            for sentence in text_scores.keys() | graph_scores.keys()
        }
        ranked = heapq.nsmallest(
            top_k, combined, key=lambda sentence: (-combined[sentence], self._sentences[sentence])
        )
        candidates = []
        for sentence in ranked:
            doc_id, sent_id = self._sentences[sentence]
            doc = self._docs[doc_id]
            candidates.append({
                "doc_id": doc_id,
                "sent_id": sent_id,
                "title": doc["title"],
                "text": doc["abstract"][sent_id],
                "findings": list(self._findings.get(sentence, ())),
                "score": combined[sentence],
                "scores": {
                    "text": text_scores.get(sentence, 0.0),
                    "graph": graph_scores.get(sentence, 0.0),
                },
            })
        return candidates
