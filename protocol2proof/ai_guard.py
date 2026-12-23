"""Meaning checks on what the model writes. They refuse; they never repair.

Three ways a fluent answer can be wrong while every number in it is real: the unit changed, a "not" appeared or
vanished, or a condition was dropped. Each check here looks for one of those. A refusal leaves the item open.
"""
import re

NUMBER = r"\d+(?:[.,]\d+)*"
# ---- quantities: a number with its unit ----
UNITS = {"d": r"days?", "wk": r"weeks?|wks?", "mo": r"months?", "y": r"years?|yrs?", "h": r"hours?|hrs?|h", "min": r"minutes?|mins?",
         "pct": r"%|per ?cent", "mg/dl": r"mg/dL", "g/dl": r"g/dL", "g/l": r"g/L", "mmol/l": r"mmol/L", "mmol/mol": r"mmol/mol", "pg/ml": r"pg/mL", "ng/ml": r"ng/mL",
         "u/l": r"U/L", "/l": r"/L", "ml/min": r"mL/min(?:/1\.73 ?m(?:2|²))?", "mmhg": r"mmHg", "bpm": r"bpm|beats per minute", "kg/m2": r"kg/m(?:2|²)", "uln": r"ULN|times the upper limit of normal",
         "kg": r"kg", "mg": r"mg", "ug": r"µg|mcg|ug", "g": r"g", "ml": r"mL", "l": r"L", "cm": r"cm", "mm": r"mm"}
_UNIT = "|".join(f"(?P<u{n}>{p})" for n, p in enumerate(UNITS.values()))
_JOIN = r"(?:\s*(?:×|x)\s*10\s*\^?\s*\d+)?\s*(?:×\s*|x\s+|-)?"
QUANTITY = re.compile(rf"(?P<n>{NUMBER}){_JOIN}(?:{_UNIT})(?![A-Za-z0-9])")
_RANGE = re.compile(rf"({NUMBER})\s*(?:–|-|to|and|or)\s*(?=({NUMBER}){_JOIN}(?:{_UNIT.replace('?P<u', '?P<v')})(?![A-Za-z0-9]))")
WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10", "twelve": "12"}
_ANY_WORD = re.compile(rf"\b({'|'.join(WORDS)})\b(?=[\s-](?:{'|'.join(UNITS[k] for k in ('d', 'wk', 'mo', 'y', 'h', 'min'))})\b)", re.I)


def plain(text):
    return _ANY_WORD.sub(lambda m: WORDS[m[1].lower()], str(text)).replace("\u00a0", " ")


def quantities(text):
    """{(number, unit)}. "2 to 5 cm" gives both numbers the unit; 10^9 is part of the unit, not a number of its own."""
    text, out, names = plain(text), set(), list(UNITS)
    for m in QUANTITY.finditer(text):
        unit = names[next(i for i in range(len(names)) if m[f"u{i}"])]
        out.add((m["n"].replace(",", ""), unit))
        if re.search(r"(?:±|\+/-)\s*$", text[:m.start()]):
            out.add(("±" + m["n"], unit))                  # "± 3 days" is not the "3" of "every 3 weeks"
    for m in _RANGE.finditer(text):
        out.add((m[1].replace(",", ""), names[next(i for i in range(len(names)) if m[f"v{i}"])]))
    return out


def unit_changed(text, source):
    """Quantities whose number is in the source with another unit, or that the source never gives in this unit."""
    said, known = quantities(text), quantities(source)
    units = {}
    for n, u in known:
        units.setdefault(n, set()).add(u)
    present = {u for _, u in known} | {k for k, p in UNITS.items() if re.search(rf"(?<![A-Za-z])(?:{p})(?![A-Za-z])", source)}
    return sorted((n, u) for n, u in said - known if n in units or u not in present)


_POINT = re.compile(r"\b(day|week|month|year|cycle)s?\s+(-?\d+(?:(?:\s*(?:,|and|or|to|through|–|-|&)\s*)+-?\d+)*)(?![.,]?\d)", re.I)


def points(text):
    """{(number, "week")} for study time points: "Week 8", "Weeks 4, 8 and 12"."""
    return {(n, m[1].lower()) for m in _POINT.finditer(str(text)) for n in re.findall(r"(?<!\d)-?\d+", m[2])}


def point_changed(text, source):
    """Time points whose number the source uses only with another unit: "Day 8" for "Week 8"."""
    known = points(source) | {(n, {"d": "day", "wk": "week", "mo": "month", "y": "year"}[u]) for n, u in quantities(source) if u in ("d", "wk", "mo", "y")}
    known |= {(n, "day") for n in re.findall(r"\w*day\w*\W{1,3}(-?\d+)", source, re.I)}
    taken = {n for n, _ in known}
    return sorted((n, u) for n, u in points(text) - known if n in taken)


# ---- negation ----
NEGATED = re.compile(r"\b(?:not|no|never|none|neither|nor|without|cannot|absence of|absent|excluded|excludes|prohibited|contraindicated|must not|free of)\b|n't\b|\bnon-|(?<=[A-Z])[-−](?=[\s,;.)]|$)", re.I)
STOP = set("the a an of in on at to for and or is are was were be been by with from this that these those it its as each every any all may can should must will has have had "
           "which who when where than then only also such per into over under between during after before not no never none neither nor without cannot lower higher more less fewer greater above below older younger least most up yet".split())


def words(text):
    return {re.sub(r"(?:ies|es|s|ed|ing)$", "", w) for w in re.findall(r"[a-z][a-z0-9]{2,}", str(text).lower()) if w not in STOP}


_NOT = re.compile(r"^(?:not|no|never|none|neither|nor|without|cannot|non|excluded|excludes|prohibited)$|n't$")
_BE = {"is", "are", "was", "were", "be", "been", "being", "remains", "remain"}


def _tokens(text):
    return re.findall(r"[a-z0-9]+(?:n't)?|[.;:|\n]", str(text).lower().replace("’", "'"))


def _stem(word):
    return re.sub(r"(?:ies|es|s|ed|ing|e)$", "", word)


def _negated(tokens):
    """(position, the next three content words) for each negating word."""
    out = []
    for n, w in enumerate(tokens):
        if _NOT.search(w):
            after = []
            for x in tokens[n + 1:n + 9]:
                if x in ".;:|\n":
                    break
                if x not in STOP and not _NOT.search(x):
                    after.append(_stem(x))
            out.append((n, after[:3]))
    return out


def _predicates(tokens):
    """Words asserted of something: "is reviewed", "are eligible". "The reviewed download" asserts nothing."""
    out = set()
    for n, w in enumerate(tokens):
        if w in _BE:
            for x in tokens[n + 1:n + 4]:
                if x in ".;:|\n" or _NOT.search(x):
                    break
                if x not in STOP and re.search(r"(?:ed|ible|able|ent|ant|ory|ary|ive|al)$", x):
                    out.add(_stem(x))
                    break
    return out


def negation_flipped(text, source):
    """The words whose "not" the text added or dropped, or "". Only what the source states can be judged."""
    mine, theirs = _tokens(text), _tokens(source)
    denied = [set(after) for _, after in _negated(theirs)]
    for _, after in _negated(mine):
        if after and not any(after[0] in d or len(set(after) & d) > 1 for d in denied):
            return "not " + " ".join(after)
    heads = {after[0] for _, after in _negated(theirs) if after}
    return next((w for w in sorted(_predicates(mine) & heads - _predicates(theirs))), "")


# ---- names ----
def invented_names(text, source):
    """Two or more capitalised words in a row, at least two of them not in the source: "University of Michigan Hospital"."""
    held = {_stem(w) for w in re.findall(r"[a-z0-9]+", str(source).lower())}
    out = []
    for m in re.finditer(r"\b[A-Z][a-z]{2,}(?:(?: (?:of|the|and|for|de|St))* [A-Z][a-z]{2,})+", str(text)):
        parts = re.findall(r"[A-Z][a-z]{2,}", m[0])
        if sum(_stem(w.lower()) not in held for w in parts) >= 2:
            out.append(m[0])
    return out


# ---- conditions ----
_COMPARE = ((r"\bat least\b|\bno (?:less|fewer) than\b|\bminimum(?: of)?\b|>=", "≥"), (r"\bat most\b|\bno more than\b|\bup to\b|\bmaximum(?: of)?\b|<=", "≤"),
            (r"\b(?:greater|more|higher) than\b|\babove\b|\bexceed(?:s|ing)?\b", ">"), (r"\b(?:less|lower|fewer) than\b|\bbelow\b|\bunder\b", "<"))


def limits(text):
    """{(sign, number)}. "At least 2", "2 or more" and "≥ 2" are the same limit."""
    text = re.sub(rf"\b({'|'.join(WORDS)})\b", lambda m: WORDS[m[1].lower()], plain(text), flags=re.I)
    text = re.sub(rf"({NUMBER})((?:\s*[^\s,;]+)?) or (?:more|higher|above|older|greater)\b", r"≥ \1\2", text, flags=re.I)
    text = re.sub(rf"({NUMBER})((?:\s*[^\s,;]+)?) or (?:less|lower|below|younger|fewer)\b", r"≤ \1\2", text, flags=re.I)
    for pattern, sign in _COMPARE:
        text = re.sub(pattern, sign, text, flags=re.I)
    return {(s, n.replace(",", "")) for s, n in re.findall(rf"([<>≤≥])\s*({NUMBER})", text)}


EXCEPTION = re.compile(r"\b(?:unless|except(?:ion)?|other than|provided|only if|if)\b", re.I)


SHORT = {"haemoglobin": "hb hgb", "hemoglobin": "hb hgb", "platelets": "plt", "bilirubin": "bili", "node": "n0 n+", "nodes": "n+", "positive": "+", "negative": "-", "chemotherapy": "chemo",
         "radiotherapy": "rt", "cardiovascular": "cv", "renin": "rasi", "angiotensin": "arni rasi arb", "sglt2": "sglt2i", "representative": "lar", "medical": "gdmt", "grade": "g1 g2 g3 g4"}


def _covered(item, short):
    """An item survives when one of its content words, its initials or a usual abbreviation is in the short form."""
    low = short.lower()
    tokens = re.findall(r"[a-z0-9+]+", low)
    mine = [w for w in re.findall(r"[a-z][a-z0-9]{2,}", item.lower()) if w not in STOP]
    if not mine or any(w[:5] == t[:5] for w in mine for t in tokens if len(t) > 2):
        return True
    initials = "".join(w[0] for w in re.findall(r"[a-z]+", item.lower()) if w not in STOP)
    return any(len(t) > 1 and (t in initials or t.rstrip("si") in initials and len(t) > 2) for t in tokens) or any(a in tokens or a in "+-" and a in low for w in mine for a in SHORT.get(w, "").split())


def lost_items(full, short):
    """List items with no trace in the short form: "HIV, hepatitis B or tuberculosis" must keep all three."""
    items = re.split(r"[,;:]\s*|\s+(?:and|or)\s+", re.sub(r"[()]", ",", full))
    return [i.strip() for i in items if not _covered(i, short)]


def numbers(text):
    text = re.sub(r"\bN0\b", "node-negative", re.sub(r"\bG(\d)\b", r"grade \1", plain(text)))
    text = re.sub(rf"\b({'|'.join(WORDS)})\b", lambda m: WORDS[m[1].lower()], text, flags=re.I)
    return {n.replace(",", "") for n in re.findall(NUMBER, text)}


def lost_conditions(full, short):
    """What the short form leaves out that could change who is eligible. Bracketed examples may go; everything else must leave a trace."""
    bare = re.sub(r"\((?:for example|e\.g\.|such as)[^()<>≤≥]*\)", " ", full, flags=re.I)
    out = [f"{s} {n}" for s, n in sorted(limits(bare) - limits(short))]
    # An OR is a branching condition. Without a parsed logic tree, don't permit rewriting around it.
    # "4 or more nodes" and "grade 1 or lower" express a numeric bound, not alternative criteria.
    # limits() above and added() still check the bound itself, including strictness and direction.
    def logical_or(t):
        numeric_or = rf"(?<!\w){NUMBER}\s+or\s+(?:more|higher|above|older|greater|less|lower|below|younger|fewer)\b"
        return re.search(r"\bor\b", re.sub(numeric_or, " ", t, flags=re.I), re.I)
    if (logical_or(bare) or logical_or(short)) and _claim_key(bare) != _claim_key(short):
        out.append("unverified alternative or changed logical grouping")
    kept = quantities(short)
    out += [f"{n} {u}" for n, u in sorted(quantities(bare) - kept) if not any(x.endswith(f" {n}") for x in out)]
    out += [n for n in sorted(numbers(bare) - numbers(short)) if not any(re.search(rf"\b{re.escape(n)}\b", x) for x in out)]
    if EXCEPTION.search(bare) and not EXCEPTION.search(short):
        out.append("an exception (" + EXCEPTION.search(bare)[0].lower() + ")")
    if len(NEGATED.findall(bare)) > 0 and not NEGATED.search(short):
        out.append("a negation")
    return out + [f"“{i}”" for i in lost_items(bare, short)]


def added(full, short):
    """What the short form says that the full text does not."""
    out = [f"{s} {n}" for s, n in sorted(limits(short) - limits(full))]
    out += [f"{n} {u}" for n, u in unit_changed(short, full)]
    out += [n for n in sorted(numbers(short) - numbers(full)) if not any(re.search(rf"\b{re.escape(n)}\b", x) for x in out)]
    if NEGATED.search(short) and not NEGATED.search(full):
        out.append("a negation")
    return out


# ---- CDASH ----
# SDTM variable fragment -> CDASH fragments that collect it (CDASHIG naming).
COLLECTS = {"ORRES": {"ORRES", "RES"}, "STRESC": {"ORRES", "RES"}, "DTC": {"DAT", "TIM", "DTC"}, "STDTC": {"STDAT", "STTIM", "STDTC"}, "ENDTC": {"ENDAT", "ENTIM", "ENDTC"},
            "STAT": {"STAT", "PERF", "YN"}, "OCCUR": {"OCCUR", "YN"}, "PRESP": {"PRESP", "YN"}, "ENRTPT": {"ONGO", "ENRTPT"}, "ENRF": {"ONGO", "ENRF"}, "ORRESU": {"ORRESU", "RESU"},
            "DOSE": {"DOSE", "DSTXT", "DOSTXT"}, "DOSTXT": {"DOSTXT", "DSTXT"}}


def cdash_related(cdash, domain, variable, known=()):
    """Whether this CDASH variable can collect that SDTM target. ``known`` holds the library's own (cdash, domain, variable)."""
    if (cdash, domain, variable) in known or cdash == variable:
        return True
    home = domain[4:] if domain.startswith("SUPP") else domain
    if not home or not cdash.startswith(home):
        return False
    asked, target = cdash[len(home):], variable[len(home):] if variable.startswith(home) else variable
    return asked == target or asked in COLLECTS.get(target, ()) or any(target == t and asked.endswith("_" + a) for t, s in COLLECTS.items() for a in s)


def _claim_key(text):
    """Small equivalence whitelist, not general entailment. Keep token order and clinical unit case."""
    # Normalize case only in ordinary title-cased words; abbreviations and mixed-case units stay literal.
    text = re.sub(r"\b[A-Z][a-z]{2,}\b", lambda m: m[0].lower(), text.strip())
    text = re.sub(r"\bmandatory\b", "required", text)
    for phrase, sign in (("at least", "≥"), ("at most", "≤"), (">=", "≥"), ("<=", "≤")):
        text = text.replace(phrase, sign) if not phrase[0].isalpha() else re.sub(rf"\b{phrase}\b", sign, text)
    text = re.sub(r"\s*([≥≤])\s*", r" \1 ", text)
    return " ".join(text.removesuffix(".").split())


def bound_statement(text, cited):
    """Back a complete assertion with a single passage, never a union of unbound tokens."""
    key = _claim_key(text)
    if not key:
        return False
    for p in cited:
        title, body = p["title"].strip(), p["text"].strip()
        # Only complete sentences qualify, not comma/semicolon fragments or fragments of decimals.
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", body)
        if any(key == _claim_key(s) for s in (body, title, *sentences) if s):
            return True
        # An exact positive named form/visit cell can be rendered as a sentence. Don't
        # infer collection from prose, a blank/conditional cell, or a different visit.
        if p.get("kind") == "Schedule" and p.get("source") == "Collation":
            visit = re.fullmatch(r"Schedule entries at (.+)", title)
            cells = re.fullmatch(r"(\d+) forms: (.+)", body)
            rows = [c.rpartition(": ") for c in cells[2].split(", ")] if cells else []
            # Skip partial/chunked or ambiguous inventories (including a comma inside a form name).
            if visit and rows and str(len(rows)) == cells[1] and all(f and sep and m for f, sep, m in rows):
                for form, _, mark in rows:
                    if form and mark == "X" and key == _claim_key(f"{form} is collected at {visit[1]}"):
                        return True
        # An explicit schedule value in the body can be reported with its own visit title.
        day = re.fullmatch(r"(Day -?\d+)(?:\s*±\s*\d+ days?)?\.?", body, re.I)
        if day and re.fullmatch(r"(?:Week|Visit|Month|Day) \d+", title, re.I):
            if key == _claim_key(f"{title} is {day[1]}"):
                return True
    return False
