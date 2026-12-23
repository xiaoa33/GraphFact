"""Conservative, sentence-local rules for English scientific claims."""

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal


_VERBS = {
    "no_effect": r"(?:has|have|had) no (?:effect|impact|influence) on|unaffected",
    "increase": r"increas(?:e[sd]?|ing)|rais(?:e[sd]?|ing)|elevat(?:e[sd]?|ing)|boost(?:s|ed|ing)?|enhanc(?:e[sd]?|ing)|upregulat(?:e[sd]?|ing)",
    "decrease": r"decreas(?:e[sd]?|ing)|reduc(?:e[sd]?|ing)|lower(?:s|ed|ing)?|suppress(?:es|ed|ing)?|inhibit(?:s|ed|ing)?|downregulat(?:e[sd]?|ing)",
    "associate": r"(?:is |are |was |were |be )?(?:positively |negatively |inversely )?(?:associated|correlated) with|(?:correlates?|correlated) with",
    "cause": r"caus(?:e[sd]?|ing)|induc(?:e[sd]?|ing)|triggers?|triggered|leads? to|led to|results? in|resulted in",
    "effect": r"affect(?:s|ed|ing)?|alter(?:s|ed|ing)?|chang(?:e[sd]?|ing)|have (?:an?|any) (?:effect|impact|influence) on",
}
_NOMINAL = r"(?:leads? to|led to|results? in|resulted in|caus(?:e[sd]?|ing)) (?:an? )?(?:(?:statistically )?significant |marked |substantial )?"
_VERBS["increase"] += rf"|{_NOMINAL}(?:increase|rise|elevation) in"
_VERBS["decrease"] += rf"|{_NOMINAL}(?:decrease|reduction|decline|drop) in"
_RELATION = "|".join(
    f"(?P<{key}>{value})" for key, value in _VERBS.items()
)
_AUXILIARY = (
    r"does|do|did|(?:has|have|had)(?: been)?|is|are|was|were|be|can|could|will|would|"
    r"doesn't|don't|didn't|hasn't|haven't|hadn't|isn't|aren't|wasn't|weren't|"
    r"cannot|can't|couldn't|won't|wouldn't"
)
_PREDICATE = re.compile(
    rf"(?<![\w-])(?:(?P<aux>{_AUXILIARY}) )?"
    rf"(?P<modifiers>(?:(?:not|never|(?:statistically )?significantly|substantially|strongly|also|directly|markedly|modestly) )*)"
    rf"(?:{_RELATION})(?![\w-])",
    re.I,
)
_HEDGED = re.compile(
    r"\b(?:may|might|could|possibly|potentially|hypothes\w*|speculat\w*|unclear|inconclusive|"
    r"(?:tend(?:ed|s)?|appear(?:ed|s)?|seem(?:ed|s)?) to|no longer|not only|"
    r"assess(?:ed)? whether|test(?:ed)? whether|aim(?:ed)? to|objective(?:s)?|whether|"
    r"failed to|failure to|(?:not|never) (?:show\w*|demonstrat\w*|detect\w*|find|found|observ\w*)|"
    r"(?:stopped|ceas(?:ed|es)) |(?:expect(?:ed|s)?|anticipat(?:ed|es)|plan(?:ned|s)?) to|"
    r"no (?:detectable |measurable |(?:statistically )?significant )?(?:evidence|difference|change|association)|"
    r"no (?:detectable|measurable|(?:statistically )?significant) (?:effect|impact|influence)|"
    r"(?:not|never) (?:statistically )?significant(?:ly)?|non[- ]?significant|"
    r"(?:statistically |statistical )?insignifican\w*|without (?:statistical )?significance)\b", re.I,
)
_SIGNIFICANT = re.compile(r"\b(?:statistically significant(?:ly)?|statistical significance|significantly|significant)\b", re.I)
_STATED_SIGNIFICANCE = re.compile(r"(?:statistically )?significant|statistical significance", re.I)
_DEGREE = re.compile(r"\b(?:substantial(?:ly)?|strongly|directly|marked(?:ly)?|modestly)\b", re.I)
_SCOPE = re.compile(
    r"\b(?:as compared (?:with|to)|compared (?:with|to)|relative to|versus|vs\.?|"
    r"in response to|in the (?:presence|absence) of|in vitro|in vivo|ex vivo|"
    r"in|among|to|after|before|during|within|under|with|without|at|for|when|if|following|up to)(?=\s|$)", re.I,
)
_NUMBER = r"[+−-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:e[+-]?\d{1,3})?"
_DURATION = r"(?:hours?|days?|weeks?|months?|years?|minutes?|seconds?)"
_UNIT = rf"(?:%|percent\b|[- ]?fold\b|\s*(?:mg/kg|mg|μg|µg|ug|ng|kg|g|ml|mmol/l|mmol|nmol|mmhg|{_DURATION})\b)"
_STATISTIC_PATTERN = (
    rf"(?:\d+(?:\.\d+)?\s*%\s*)?(?:CredI|CI|(?:credible|confidence) interval)\s*(?:of\s*)?[:=]?\s*{_NUMBER}\s*(?:to|[-–—,])\s*{_NUMBER}|"
    rf"(?:aOR|OR|RR|HR|odds ratio|relative risk|risk ratio|hazard ratio|p(?:[- ]value)?)\s*(?:<=|>=|[:=<≤>≥])?\s*{_NUMBER}(?![\w.])"
)
_STATISTIC = re.compile(rf"(?<![\w.-])(?:{_STATISTIC_PATTERN})", re.I)
_QUANTITY = re.compile(
    rf"(?<![\w.-])(?:{_STATISTIC_PATTERN}|"
    rf"(?:(?:by|to|from|of|at least|at most|up to|approximately|about|over|under|[<>≤≥])\s*)?{_NUMBER}\s*{_UNIT}|"
    rf"(?:by|to|from|of)\s+{_NUMBER}(?![\w.-]))", re.I,
)
_EFFECT_SIZE = re.compile(
    rf"\s+(?:from\s+{_NUMBER}\s*(?:{_UNIT})?\s+to\s+{_NUMBER}\s*(?:{_UNIT})?"
    rf"|(?:by|to|from)\s+(?:(?:at least|at most|about|approximately)\s+)?{_NUMBER}\s*(?:{_UNIT})?"
    rf"|(?:at least |at most |approximately |about )?{_NUMBER}\s*(?:%|[- ]?fold))(?=\s|[,;.]|$)", re.I,
)
_PAREN = re.compile(r"\(([^()]*)\)")
_ACRONYM = re.compile(r"^(.+?) \(([A-Z][A-Z0-9]{1,11})\)$")
_WORDS = re.compile(r"[^\W_]+(?:[+−-]+(?=$|[\s,/)]))?|[<>≤≥=+/%&′']", re.UNICODE)
_UNRESOLVED = re.compile(
    r"^(?:this|these|those|it|they|both|either|neither|respectively|no|the lack of|the absence of)\b"
    r"|\b(?:and|or|nor|not|never)\b", re.I,
)
_CLAUSE = re.compile(
    r"[;!?]|[.!?]\s+(?=[A-Z])|\b(?:but|whereas|although|however|respectively|unless|except|"
    r"reported that|showed that|found that|demonstrated that|that|which)\b", re.I,
)
_REPORTING = re.compile(r"\s+(?:(?:has|have|had) been|was|were|is|are) (?:found|shown|observed|demonstrated) to$", re.I)


@dataclass
class _Statement:
    subject: str = ""
    relation: str = "other"
    object: str = ""
    conditions: tuple = ()
    numbers: tuple = ()
    uncertain: bool = False
    significant: bool = False
    degree: frozenset = frozenset()


def _clean(value):
    value = unicodedata.normalize("NFKC", value).replace("’", "'")
    return re.sub(r"\s+", " ", value).strip(" \t\n.,;:")


def _entity(value):
    words = _WORDS.findall(_clean(value).casefold().replace("−", "-"))
    if words and words[0] in {"a", "an", "the"}:
        words = words[1:]
    return tuple(words)


def _entity_forms(value):
    forms = {_entity(value)}
    if abbreviation := _ACRONYM.fullmatch(_clean(value)):
        full, short = abbreviation.groups()
        words = _entity(full)
        # Short aliases are accepted only where the sentence actually spells them out.
        if "".join(word[0] for word in words).upper() == short:
            forms.add(words)
    return forms


def _entities_match(first, second):
    first_forms, second_forms = _entity_forms(first), _entity_forms(second)
    if first_forms & second_forms:
        return True
    for expanded, standalone in ((first, second), (second, first)):
        abbreviation = _ACRONYM.fullmatch(_clean(expanded))
        if abbreviation and len(_entity_forms(expanded)) > 1 and _entity(standalone) == _entity(abbreviation[2]):
            return True
    for left in first_forms:
        for right in second_forms:
            if not left or not right or left[:-1] != right[:-1]:
                continue
            singular, plural = sorted((left[-1], right[-1]), key=len)
            if len(singular) < 4 or not singular.isascii() or not singular.isalpha():
                continue
            if singular.endswith(("ch", "sh", "x", "z")):
                expected = singular + "es"
            elif singular.endswith("y") and singular[-2] not in "aeiou":
                expected = singular[:-1] + "ies"
            elif not singular.endswith(("s", "us", "is")):
                expected = singular + "s"
            else:
                continue
            if plural == expected:
                return True
    return False


def _scope_key(value):
    value = _clean(value).casefold()
    value = re.sub(r"^(?:as )?compared (?:with|to) |^(?:relative to|versus|vs\.?) ", "versus ", value)
    value = re.sub(r"^(?:in|among|to) ", "", value)
    return re.sub(r"\b(?:the|a|an) ", "", value)


def _number_key(value):
    value = _clean(value).casefold().replace("−", "-")
    value = re.sub(r"\b(?:confidence interval|credible interval|odds ratio|risk ratio|relative risk|hazard ratio|p[- ]value)\b",
                   lambda m: {"confidence interval": "ci", "credible interval": "credi", "odds ratio": "or",
                              "risk ratio": "rr", "relative risk": "rr", "hazard ratio": "hr"}.get(m[0], "p"), value)
    value = re.sub(rf"\b(ci|credi)\s*(?:of\s*)?[:=]?\s*({_NUMBER})\s*(?:to|[-–—,])\s*({_NUMBER})$",
                   r"\1 \2 to \3", value)

    def decimal_key(match):
        number = format(Decimal(match[0].replace(",", "")), "f")
        return number.rstrip("0").rstrip(".") if "." in number else number

    value = re.sub(_NUMBER, decimal_key, value)
    value = re.sub(r"\b(or|aor|rr|hr|ci|credi|p)\s*[:=]\s*", r"\1 ", value)
    value = re.sub(r"\bp\s*(<=|>=|[<>≤≥])\s*", r"p \1", value)
    value = value.replace("<=", "≤").replace(">=", "≥")
    return re.sub(r"\s+", " ", value).replace(" percent", "%").replace(" %", "%").replace("µ", "μ")


def _split_scope(value, *, subject=False):
    conditions = []
    matches = []
    masked = _PAREN.sub(lambda match: " " * len(match[0]), value)
    for match in _SCOPE.finditer(masked):
        marker = match[0].lower()
        if not match.start() or (subject and marker == "with"):
            continue
        if marker == "to" and not (subject and re.search(r"\b(?:administration|delivery)\s*$", value[:match.start()], re.I)):
            continue
        matches.append(match)
    if matches:
        conditions = [_clean(value[m.start():end]) for m, end in zip(matches, [m.start() for m in matches[1:]] + [len(value)])]
        value = value[:matches[0].start()]
    return _clean(value), conditions


def _parenthetical_scope(content):
    marker = _SCOPE.match(content)
    if marker and marker[0].lower() != "to":
        # Prefixing a placeholder lets the same splitter process initial and later markers.
        _, conditions = _split_scope(f"scope {content}")
        return conditions
    return []


def _statistical_only(content):
    """Keep mixed annotations in the sentence so their qualifiers cannot vanish."""
    remainder, count = _STATISTIC.subn("", content)
    return bool(count) and not remainder.strip(" ,;")


def _parse(value):
    value = _clean(value)
    numbers = tuple(m[0].strip() for m in _QUANTITY.finditer(value))
    uncertain = bool(_HEDGED.search(value)) or value.endswith("?")
    conditions = []
    significant = False

    def parenthetical(match):
        nonlocal significant
        content = _clean(match[1])
        if _statistical_only(content):
            return " "
        scopes = []
        stated_significance = False
        for part in re.split(r"[;,]\s+(?![+−-]?\d)", content):
            if _STATED_SIGNIFICANCE.fullmatch(part):
                stated_significance = True
            elif scope := _parenthetical_scope(part):
                scopes.extend(scope)
            elif _statistical_only(part) or (
                _EFFECT_SIZE.fullmatch(f" {part}") and re.match(r"(?:by|from|to)\b", part, re.I)
            ):
                continue
            elif _QUANTITY.fullmatch(part):
                scopes.append(part)
            else:
                return match[0]
        if stated_significance and value[match.end():].strip(" .,;:"):
            return match[0]
        conditions.extend(scopes)
        significant |= stated_significance
        return " "

    uncertain |= bool(re.search(r"\([^()]*\(", value)) or value.count("(") != value.count(")")
    core = _clean(_PAREN.sub(parenthetical, value))
    core = re.sub(r"^(?:main results|results|conclusions)\s*:\s*", "", core, flags=re.I)
    leading, comma, rest = core.partition(", ")
    if comma and (scope := _parenthetical_scope(leading)):
        conditions.extend(scope)
        core = rest
    masked = _PAREN.sub(lambda item: " " * len(item[0]), core)
    match = _PREDICATE.search(masked)
    if match is None:
        return _Statement(subject=value, numbers=numbers, uncertain=True)
    relation = next(key for key in _VERBS if match[key] is not None)
    aux = (match["aux"] or "").lower()
    negations = re.findall(r"\b(?:not|never)\b|n't|\bcannot\b", f"{aux} {match['modifiers']}", re.I)
    significant |= bool(_SIGNIFICANT.search(match[0]))
    degree = frozenset(m[0].lower().removesuffix("ly") for m in _DEGREE.finditer(match[0]))
    uncertain |= len(negations) > 1 or bool(negations and degree)
    uncertain |= aux in {"can", "can't", "cannot", "could", "couldn't", "would", "wouldn't", "will", "won't"}
    if relation == "effect":
        relation = "no_effect" if negations else "other"
    elif relation == "no_effect":
        uncertain |= bool(negations)
    elif negations:
        relation = f"not_{relation}"
    if relation in {"associate", "not_associate"}:
        if re.search(r"\b(?:negatively|inversely)\b", match[0], re.I):
            relation += "_negative"
        elif re.search(r"\bpositively\b", match[0], re.I):
            relation += "_positive"
    left, right = _clean(core[:match.start()]), _clean(core[match.end():])
    left = _REPORTING.sub("", left)
    passive_aux = aux.removesuffix("n't") in {"is", "are", "was", "were", "be"} or aux.endswith(" been")
    uncertain |= bool(match["no_effect"] and match["no_effect"].lower() == "unaffected" and not passive_aux)
    if passive_aux and relation.removeprefix("not_") in {"increase", "decrease", "cause", "no_effect"}:
        if (by := re.match(r"by (.+)", right, re.I)) and not re.match(_NUMBER, by[1]):
            left, right = by[1], left
        else:
            uncertain = True
    left, left_scope = _split_scope(left, subject=True)
    right, right_scope = _split_scope(right)
    right, trailing_significance = re.subn(r"\s+(?:statistically )?significantly$", "", right, flags=re.I)
    right = _EFFECT_SIZE.sub("", right)
    significant |= bool(trailing_significance)
    uncertain |= bool(negations and significant)
    conditions.extend(left_scope + right_scope)
    uncertain |= bool(_CLAUSE.search(core) or _UNRESOLVED.search(left) or _UNRESOLVED.search(right)
                      or _PREDICATE.search(masked[match.end():]))
    uncertain |= any(re.search(r"\b(?:or|nor|but|unless|except)\b", condition, re.I) for condition in conditions)
    return _Statement(left, relation, _clean(right), tuple(conditions), numbers,
                      uncertain or relation == "other", significant, degree)


def parse(claim):
    """Expose the parsed fields without internal confidence flags."""
    result = _parse(claim)
    return {"subject": result.subject, "relation": result.relation, "object": result.object,
            "conditions": list(result.conditions), "numbers": list(result.numbers)}


def _relation_label(claim, evidence):
    if claim == evidence:
        return "SUPPORT"
    if (claim == f"not_{evidence}" or evidence == f"not_{claim}"
            or {claim, evidence} == {"increase", "decrease"}
            or ("no_effect" in {claim, evidence} and {claim, evidence} & {"increase", "decrease"})
            or {claim, evidence} == {"associate_positive", "associate_negative"}
            or ("not_associate" in {claim, evidence}
                and {claim, evidence} & {"associate_positive", "associate_negative"})):
        return "CONTRADICT"
    if claim == "associate" and evidence in {"associate_positive", "associate_negative"}:
        return "SUPPORT"
    if claim in {"not_increase", "not_decrease"} and evidence == "no_effect":
        return "SUPPORT"
    return None


def _matches(claim, evidence, finding=None):
    for key in ("subject", "object"):
        first, second = getattr(claim, key), getattr(evidence, key)
        if _entities_match(first, second):
            continue
        aliases = set()
        if finding:
            aliases = {_entity(x) for x in [finding[key], *finding.get(f"{key}_aliases", [])]}
        if _entity(first) not in aliases or _entity(second) not in aliases:
            return False
    return True


def _finding_agrees(finding, text):
    relation = text.relation
    if relation in {"associate_negative", "associate_positive"}:
        relation = "associate"
    if relation != finding["relation"]:
        return False
    if not {_scope_key(x) for x in finding.get("conditions", [])} <= {_scope_key(x) for x in text.conditions}:
        return False
    if not {_number_key(x) for x in finding.get("numbers", [])} <= {_number_key(x) for x in text.numbers}:
        return False
    return all(
        _entity(getattr(text, key)) in {_entity(x) for x in [finding[key], *finding.get(f"{key}_aliases", [])]}
        for key in ("subject", "object")
    )


def _check(claim, candidate):
    text = _parse(candidate["text"])
    if text.uncertain or not text.subject or not text.object:
        return None, "原句含不确定表述、复杂分句或无法定位的论元。", 'unparsed'
    direct = _matches(claim, text)
    findings = candidate.get("findings", [])
    verified = [f for f in findings if _finding_agrees(f, text)]
    if not direct and not any(_matches(claim, text, f) for f in verified):
        if any(_matches(claim, _Statement(subject=f["subject"], object=f["object"]), f) for f in findings):
            return None, "图谱三元组匹配命题，原句未能复核相同的主客体与关系。", 'unverified'
        return None, "原句的主客体或其顺序与命题不匹配。", 'entities'
    claim_scope = {_scope_key(x) for x in claim.conditions}
    text_scope = {_scope_key(x) for x in text.conditions}
    if claim_scope != text_scope:
        return None, "命题与原句的人群、比较组、时间或其他限定不一致。", 'scope'
    if not {_number_key(x) for x in claim.numbers} <= {_number_key(x) for x in text.numbers}:
        return None, "原句未核实相同口径、单位和数值的定量限定。", 'quantity'
    if claim.significant and not text.significant:
        return None, "命题要求统计显著，原句未明确报告相应关系显著。", 'significance'
    if not claim.degree <= text.degree:
        return None, "原句未核实命题限定的效应程度或直接性。", 'degree'
    label = _relation_label(claim.relation, text.relation)
    if label is None:
        return None, "同一主客体下，原句关系不足以支持或反驳命题。", 'relation'
    if any(_matches(claim, text, finding) for finding in verified):
        basis = "原句与图谱的主客体和关系一致"
    elif findings:
        basis = "原句可以判定，未获原句验证的图谱记录已排除"
    else:
        basis = "原句可以直接判定"
    conclusion = "关系一致" if label == "SUPPORT" else "关系方向相反或明示否定"
    return label, f"{basis}，限定相符，{conclusion}。", "decisive"


def decide(claim, parsed, candidates):
    """Check every candidate and cite only decisive evidence indices."""
    statement = _parse(claim)
    statement.subject = parsed["subject"]
    statement.object = parsed["object"]
    statement.relation = parsed["relation"]
    statement.conditions = parsed["conditions"]
    statement.numbers = parsed["numbers"]
    if statement.uncertain or not statement.subject or not statement.object or statement.relation == "other":
        reason = "命题的主客体、关系或限定无法可靠解析。"
        return {"label": "NOINFO", "reason": reason, "citations": [], "checks": [reason for _ in candidates], "codes": ["unparsed"] * len(candidates)}
    citations = {"SUPPORT": [], "CONTRADICT": []}
    checks, codes = [], []
    for i, candidate in enumerate(candidates):
        label, check, code = _check(statement, candidate)
        checks.append(check)
        codes.append(code)
        if label:
            citations[label].append(i)
    support, contradict = citations["SUPPORT"], citations["CONTRADICT"]
    if support and contradict:
        label, reason = "NOINFO", "相同限定下存在支持与反驳证据，无法给出确定结论。"
    elif support:
        label, reason = "SUPPORT", "候选原句支持命题的主客体、关系及限定。"
    elif contradict:
        label, reason = "CONTRADICT", "相同主客体与限定下，候选原句给出相反关系或明确否定。"
    else:
        label, reason = "NOINFO", "没有候选原句同时核实命题的主客体、关系及限定。"
    return {"label": label, "reason": reason, "citations": citations.get(label, []), "checks": checks,
            "codes": codes, "conflict": bool(support and contradict)}
