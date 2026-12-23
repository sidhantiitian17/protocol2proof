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


# ---- one statement, one source -------------------------------------------------------------
# A reworded sentence passes only when a single cited passage holds every fact in it, tied together the way the
# passage ties them. Unknown wording is refused: losing a true sentence costs less than showing a false one.

# Words that report a fact without changing it. States such as "suggested" or "optional" are facts, so they are not here.
REPORTING = {_stem(w) for w in """protocol activity activities item form forms schedule schedules visit visits done performed collected measured recorded taken takes place planned scheduled timed
    listed lists marked marks shown shows study also still yet currently following total window allowed allowing permitted side sides corresponding matching date number called named states says given
    used uses entry entries decision they their here there both either same check checks edit value applies text says states plans describes described holds covers summary reads
    agrees edit open library because assessed occurs specifies specified defines enrol enroll""".split()}
MUST = {_stem(w) for w in "must need needs require requires required mandatory".split()}
# Small words that carry meaning. If the sentence uses one, the source must too.
RELATIONS = {"before", "after", "during", "until", "within", "since", "without", "only", "always", "all", "every", "any", "each", "except", "unless", "if", "or", "may", "can", "should",
             "over", "under", "above", "below", "less", "more", "fewer", "lower", "higher", "greater", "least", "most", "up"}
QUALIFIERS = {"optional", "conditional", "pending", "if", "unless", "except", "only", "may", "removed", "applicable"}
LISTED = ("Schedule", "Decision", "Edit check", "Trial summary", "Open item", "Endpoint links", "Vendor test", "Count")
FIELD = re.compile(r"(?:^|(?<=\. )|(?<=\.\. ))(?=(?:Forms|Local rehearsal state|Protocol activity|Fields the protocol needs|Library form|Score|[A-Z][a-z]+(?: [a-z]+){0,4}): )")
FACT_FIELDS = ("Forms:", "Local rehearsal state:", "Protocol activity:", "Fields the protocol needs:", "Library form:")
IDENTIFIER = re.compile(r"\b[A-Z][A-Z0-9]*(?:[-.][A-Z0-9]+)*[-.][A-Z0-9]*\d?[A-Z0-9]*\b")
_PLACE = {"on", "at", "for", "in", "is", "are", "was", "were", "with", "to"}


def _tidy(text):
    text = re.sub(rf"\b({'|'.join(WORDS)})\b", lambda m: WORDS[m[1].lower()], plain(text), flags=re.I)
    return re.sub(r"\s*[–—−]\s*(?=[A-Za-z])", " – ", text)


def _run(text):
    """Words and numbers in order. A number keeps its decimals, and a minus sign that belongs to it."""
    text = re.sub(r"(?<=[a-z] )([A-WYZ])\b", r"\1_", text)                  # the A of "Drug A" is a name, not an article
    text = re.sub(r"\b(?:subject|patient)(s?)\b", r"participant\1", text, flags=re.I)
    found = re.findall(r"(?<!\w)-?\d+(?:[.,]\d+)*(?![A-Za-z])|[a-z][a-z0-9_]*|\d+[a-z]+", text.lower())
    return [w.replace(",", "") if _is_number(w) else w if w in STOP or len(w) < 4 else _stem(w) for w in found]


def _is_number(w):
    return w.lstrip("-")[:1].isdigit() and w[-1].isdigit()


def _days(text):
    """Study days as points, never as lengths of time: "Day 183" and "day: 183", but not "5 days"."""
    return points(text) | {(n, "day") for n in re.findall(r"\bday: (-?\d+)", text, re.I)}


COUNTER = {_stem(w) for w in ("day", "week", "month", "year", "visit", "cycle", "section", "amendment", "grade", "stage", "phase", "arm", "part", "version", "every")}
_LENGTH = re.compile(r"days allowed (?:before|after): (\d+)", re.I)


def _roles(run):
    """{number: what it counts}: ("cycle", 2) for "Cycle 2", (3, "visit") for "3 visits", (360, "per") for "360 participants per arm"."""
    out = {}
    for n, w in enumerate(run):
        if not _is_number(w):
            continue
        roles = out.setdefault(w, set())
        after = [x for x in run[n + 1:n + 4] if x not in STOP - {"per"} and (x not in REPORTING or x in COUNTER)]
        if n and run[n - 1] in COUNTER:
            roles.add(("in", run[n - 1]))
        elif after and not _is_number(after[0]):
            roles.add(("of", after[0]))
        roles.update(("scope", x) for x in run[n + 1:n + 5] if x in ("per", "total"))
        roles.update(("near", x) for x in run[max(0, n - 3):n] + run[n + 1:n + 3] if not _is_number(x))
    return out


def _wrong_role(mine, title, body):
    said, known = _roles(mine), _roles(_run(IDENTIFIER.sub(" ", f"{title} . {body}")))
    listed = re.match(r"visits: ([^;]*)", body)
    if listed:                                               # "done at 3 visits" may count the visits listed
        names = re.sub(r"\([^()]*\)", "", listed[1]).replace(", then ", " then ").split(", ")
        known.setdefault(str(len(names)), set()).add(("of", "visit"))
    for n in re.findall(r"\bday: (-?\d+)", body, re.I):
        known.setdefault(n, set()).add(("in", "day"))
    for n in _LENGTH.findall(body):
        known.setdefault(n, set()).add(("of", "day"))
    # "Planned participants | value: 540": the title says what the only number counts.
    alone = {("of", w) for w in _run(title)} | {("near", w) for w in _run(title)} if len({w for w in _run(body) if _is_number(w)}) == 1 else set()
    for n, roles in said.items():
        have = known.get(n, set()) | alone
        firm = {x for x in roles if x[0] != "near"}
        if firm - have or not firm and not roles & have:
            return True
    return False


_SPAN = re.compile(r"(?:(?<=between )|(?<=from )|\b)(Day|Week|Month|Cycle|Visit) (-?\d+) to (?:\1 )?(-?\d+)", re.I)


def _span_changed(text, held):
    real = {m[1:] for m in re.findall(r"((Day|Week|Month|Cycle|Visit) (-?\d+) (?:to|and) (?:\2 )?(-?\d+))", held)}
    between = re.findall(r"between (Day|Week|Month|Cycle|Visit) (-?\d+) and (?:\1 )?(-?\d+)", text, re.I)
    return any((m[0].capitalize(), m[1], m[2]) not in real for m in _SPAN.findall(text) + between)


def _window(body):
    """"Day 178 to Day 188" for a visit planned on Day 183 with 5 days allowed on each side."""
    got = [re.search(rf"\b{k}: (-?\d+)", body) for k in ("day", "days allowed before", "days allowed after")]
    return f"Day {int(got[0][1]) - int(got[1][1])} to Day {int(got[0][1]) + int(got[2][1])}" if all(got) else ""


def _marks(body):
    """Schedule cells: [(name, mark)]. Names may hold commas and colons."""
    listed = re.search(r"\d+ (?:visits|forms)(?: \(part \d+ of \d+\))?: (.*)", body, re.S)
    return re.findall(r"(.+?): (X|[A-Z][A-Z /]{2,})(?:, |\. |\.?$)", listed[1]) if listed else []


# For these machine-rendered records a field/tuple is the unit of evidence,
# not the vocabulary of the entire row. False is a terminal refusal: callers
# must not try the more permissive paraphrase path on the same passage.
_COLLECTION = ("done", "performed", "collected", "scheduled", "recorded")


def _same(a, b):
    return _claim_key(a) == _claim_key(b)


def _field_claim(text, title, label, value):
    return any(_same(text, x) for x in (
        f"{label}: {value}", f"{label} {value}", f"{label} is {value}", f"The {label} is {value}",
        f"The {label} for {title} is {value}", f"The {label} for the {title} is {value}",
        f"{title} has {label} {value}"))


def _schedule_claim(text, title, body):
    cells = _marks(body)
    if not cells:
        return False
    named = dict(cells)
    if len(named) != len(cells):  # duplicated names cannot identify a cell
        return False
    for name, mark in cells:
        if title.startswith("Schedule entries at "):
            form, visit = name, title.removeprefix("Schedule entries at ")
        elif title.startswith("Visits for "):
            form, visit = title.removeprefix("Visits for "), name
        else:
            return False
        predicates = _COLLECTION if mark == "X" else (mark.lower(),)
        if any(_same(text, f"{form} is {pred} at {visit}") for pred in predicates):
            return True
    # A complete enumerated list may summarize only plain cells. Partial pages
    # cannot establish a total. Preserve internal punctuation in visit names.
    if title.startswith("Visits for ") and all(m == "X" for _, m in cells):
        form = title.removeprefix("Visits for ")
        for sep in (", ", " and "):
            visits = sep.join(name for name, _ in cells)
            if any(_same(text, f"{form} is {pred} at {len(cells)} visits: {visits}")
                   for pred in _COLLECTION) and f"{len(cells)} visits: " in body and "(part " not in body:
                return True
    return False


def _typed_relation(text, passage):
    kind, title, body = passage.get("kind"), passage["title"].strip(), passage["text"].strip()
    if kind == "Schedule":
        return _same(text, body) or _schedule_claim(text, title, body)
    if kind in ("Protocol: Activity", "Protocol: Activities"):
        # Only a complete visit list including conditions can license collection.
        # Do not borrow a route, condition or treatment from another field.
        if _same(text, body):
            return True
        # One short subject paired with one plain status is a complete row.
        # No global title match, additional fields or inferred status vocabulary.
        pair = re.fullmatch(r"description: ([\w-]+(?: [\w-]+){0,7}); status: (scheduled|pending)", body, re.I)
        if pair:
            return any(_same(text, f"{article}{pair[1]} is {pair[2]}") for article in ("", "The "))
        visit = re.match(r"^visits: ([^;]+)(?:;|$)", body, re.I)
        if not visit:
            return False
        listed = visit[1].rstrip(".")
        # Don't paraphrase away qualifiers expressed in a sibling field.
        if body[visit.end():].strip().lower() not in ("", "data source: edc", "data source: ecrf"):
            return False
        return any(_same(text, f"{title} is {pred} at {visits}")
                   for pred in _COLLECTION for visits in (listed, listed.replace(", ", " and ")))
    if kind == "Edit check":
        logic = body.split(" Query: ", 1)[0]
        if _same(text, logic):
            return True
        # Never detach an obligation from its subject, population or modality.
        # The only non-verbatim rendering is a complete, positive visit-window check.
        window = re.fullmatch(r"(Visit [^.;!?]+) date must be between Day (-?\d+) and Day (-?\d+)\.?", logic)
        if not window:
            return False
        prefix, lower, upper = window.groups()
        return any(_same(text, f"Edit check {title} requires {subject} date to be between Day {lower} and Day {upper}")
                   for subject in ("the visit", prefix))
    if kind in ("Protocol: Endpoint", "Protocol: Endpoints"):
        if _same(text, body):
            return True
        fields = [part.partition(": ") for part in body.split("; ")]
        if (any(not sep or name not in ("level", "timepoint", "visits", "objective", "measured by") or not value
                for name, sep, value in fields) or len({name for name, _, _ in fields}) != len(fields)):
            return False
        return any(_field_claim(text, title, name, value) for name, _, value in fields)
    if kind in ("Protocol: Eligibility", "Protocol: Conditions", "Protocol: Objectives",
                "Protocol: Study design", "Protocol: Protocol text"):
        # Preserving the complete producer value avoids dropping eligibility scope.
        if _same(text, body) or _same(text, body.removeprefix("text: ")):
            return True
        if kind == "Protocol: Study design" and body.startswith("value: "):
            value = body.removeprefix("value: ")
            return any(_same(text, claim) for claim in (f"{title} is {value}", f"{title}: {value}"))
        return False
    if kind == "Data management plan":
        if _same(text, body):
            return True
        # Generated DMP fields have fixed names/order. Preserve the *whole*
        # review instruction (including any prerequisite) or one named value.
        if any(body.count(" " + name + ": ") != 1 for name in ("Limit", "Role", "Frequency")):
            return False
        matched = re.fullmatch(r"(.+?) Limit: (.+?)\. Role: (.+?)\. Frequency: (.+?)\.?", body, re.S)
        return bool(matched) and (_same(text, matched[1]) or any(
            _field_claim(text, title, name, value) for name, value in zip(("Limit", "Role", "Frequency"), matched.groups()[1:])))
    if kind in ("Endpoint links", "Vendor test"):
        if _same(text, body):
            return True
        # Never let an endpoint's visit, or a vendor's free-text rationale,
        # supply the value of a timepoint, specimen or test-code field.
        fields = re.split(r"(?<=[.!?])\s+", body)
        roles = ("Timepoint:", "Visits:", "Forms:") if kind == "Endpoint links" else ("Vendor test code", "Specimen", "Unit")
        for role, part in zip(roles, fields[1:]):
            if not part.startswith(role + " "):
                return False
            if _field_claim(text, title, role.rstrip(":"), part[len(role):].strip().removesuffix(".")):
                return True
        return False
    if kind == "Trial summary":
        if _same(text, body):
            return True
        fields = re.split(r"[.;,]\s+", body.rstrip("."))
        if len(fields) > 1 or ":" in body:
            pairs = [piece.partition(": ") for piece in fields]
            if not all(sep and label and value for label, sep, value in pairs):
                return False
            if len({label.casefold() for label, _, _ in pairs}) != len(pairs):
                return False
            return any(any(_same(text, c) for c in (f"{label}: {value}", f"{label} is {value}"))
                       for label, _, value in pairs)
    return None


def _parts(passage):
    """(text, is it a list of facts about the title?) for each part of a passage that can back a sentence alone."""
    kind, body = str(passage.get("kind") or ""), passage["text"].strip()
    if kind == "eCRF fields":
        return [(e, True) for e in re.split(r"(?<=\)); ", body)]
    fact_list = kind.startswith(LISTED) or kind.startswith("Protocol: ") and not re.match(r"text: ", body)
    if kind == "Decision":
        fields = [f.strip() for f in FIELD.split(body) if f.strip()]
        own = " ".join(f for f in fields if f.startswith(FACT_FIELDS))
        rest = [s for f in fields if not f.startswith(FACT_FIELDS) for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", f.partition(": ")[2] or f)]
        return [(own, True)] * bool(own) + [(s, False) for s in rest]
    if kind == "Edit check":
        return [(body.split(" Query: ")[0], True)]                     # the query describes a failed check
    if fact_list:
        return [(body, True)]
    return [(s, False) for s in re.split(r"(?<=[.!?;])\s+(?=[A-Z])", re.sub(r"^text: ", "", body))]


def _about(text, body):
    """With several numbered items in one passage, only the item the sentence names counts."""
    ids = [i for i in IDENTIFIER.findall(text) if any(c.isdigit() for c in i)]
    for i in ids:
        at = body.find(i + ":")
        if at >= 0:
            shape = re.escape(re.sub(r"\d+$", "", i))
            following = re.search(shape + r"\d+:", body[at + len(i) + 1:])
            head = re.split(shape + r"\d+:", body)[0]
            return head + (body[at:at + len(i) + 1 + following.start()] if following else body[at:])
    return body


def _tied(mine, theirs):
    """In prose, the shortest stretch holding the sentence's facts must not run through another fact."""
    need = [w for w in mine if w not in STOP and w not in REPORTING]
    places = [[n for n, w in enumerate(theirs) if w == x] for x in dict.fromkeys(need)]
    if not places or any(not p for p in places):
        return False
    best = min(((max(ends) - start, start, max(ends)) for start in sorted({n for p in places for n in p})
                for ends in [[next((n for n in p if n >= start), 10 ** 6) for p in places]]))
    stretch = theirs[best[1]:best[2] + 1]
    if best[2] >= 10 ** 6 or any(_is_number(w) and w not in mine for w in stretch):
        return False
    links = [w for w in stretch if w in _PLACE]
    if len(links) > sum(w in _PLACE for w in mine):
        return False
    if len(links) > 1:                                       # "A on form B, C on form D": keep the order
        n = 0
        for w in stretch:
            n += n < len(need) and w == need[n]
        return n == len(need)
    return True


def _unbacked(text, passage, body, fact_list):
    """Why this part of a passage does not back the sentence, or ""."""
    title, text = _tidy(passage["title"]), _tidy(text)
    body = _tidy(_about(text, body))
    held = f"{title}\n{body}"
    if _window(body):                                        # the first and last day, worked out from the passage
        text = re.sub(rf"\s*\(?{re.escape(_window(body))}\)?(?!\d)", "", text)
    text = re.sub(r"\bbefore or after\b", "before and after", text)
    mine, theirs = _run(text), _run(held)
    have = set(theirs)
    if set(mine) & MUST and not have & MUST:
        return "it says something is required"
    if re.match(r"visits: ", body):                          # _wrong_role counts the listed visits
        have |= {n for n, w in zip(mine, mine[1:]) if _is_number(n) and w in ("visit", _stem("scheduled"))}
    if any(w not in have and w not in STOP and w not in REPORTING and w not in MUST for w in mine) or not set(mine) - STOP - REPORTING:
        return "a word or fact the source does not have"
    # "The check requires" may reword "must"; "a mandatory check" may not.
    if re.search(r"\bmandatory\b|(?<!not )\brequired\b", text, re.I) and not re.search(r"\bmandatory\b|\brequired\b", held, re.I):
        return "it says something is required"
    if any(i not in held and i not in str(passage.get("source", "")) for i in IDENTIFIER.findall(text) if any(c.isdigit() for c in i)):
        return "an identifier the source does not have"
    said, known = limits(text), limits(held)
    if said - known or any(n in numbers(text) and (s, n) not in said for s, n in known - {("≤", n) for _, n in known if "BICR" in held}):
        return "a limit was changed or left out"
    raw, raw_held = set(re.findall(r"[a-z]+", text.lower())), set(re.findall(r"[a-z]+", held.lower()))
    if not said and raw & RELATIONS - raw_held:
        return "a word such as only, before or if"
    if unit_changed(text, held) or negation_flipped(text, held) or _days(text) - _days(held):
        return "a unit, day or meaning was changed"
    # "Visit 7 – Week 26" is one name. Its halves cannot come from two visits.
    names = [re.split(r" (?:is|are|has|was|date|with|form|and(?= (?:Visit|at|the|[A-Z][a-z]+(?:-| [A-Z]))))\b", m)[0].rstrip(" .:") for m in re.findall(r"\bVisit \w+ – [^,;()]+", text)]
    if any(name not in held for name in names) or any(s not in held for s in re.findall(r"\d+–\d+", text)):
        return "two visits were mixed"
    share = lambda s: {n for n in re.findall(r"(\d+) ?%", s)}
    if any(re.search(rf"(?<!\d){n}(?!\d| ?%)", text) and not re.search(rf"(?<!\d){n}(?!\d| ?%)", held) for n in share(held)):
        return "a number belongs to something else"
    if set(re.findall(r"[a-z]{4,} ± \d+", text)) - set(re.findall(r"[a-z]{4,} ± \d+", held)) or set(re.findall(r"-?\d+ ± \d+", text)) - set(re.findall(r"-?\d+ ± \d+", held)):
        return "a number belongs to something else"
    if _wrong_role(_run(IDENTIFIER.sub(" ", text)), title, body) or _span_changed(text, held):
        return "a number belongs to something else"
    if any(len(re.findall(rf"\bdays? (?:allowed )?{side}\b", text)) > 1 for side in ("before", "after")):
        return "the days before and after were changed"
    if "clinical approval" in text.lower() and not re.search(r"\b(?:not|no|never|without)\b[\w ]{0,14}clinical approval", text, re.I):
        return "it claims an approval"
    pairs = set(zip(theirs, theirs[1:]))
    if any(w in ("central", "local", "external", "regional") and (w, x) not in pairs for w, x in zip(mine, mine[1:]) if x not in STOP):
        return "a word was moved to another subject"
    for side in ("before", "after"):
        real = re.search(rf"days allowed {side}: (\d+)", body)
        if real and any(n != real[1] for n in re.findall(rf"(\d+) days?(?: \w+)? {side}\b", text)):
            return "the days before and after were changed"
    cells = _marks(body)
    if cells:
        named = [(name, mark) for name, mark in cells if name.lower() in text.lower()]
        if any(mark != "X" and _stem(mark.lower()) not in mine for _, mark in named or cells):
            return "a schedule cell is not a plain X"
        # A form and a visit that are both real still need a cell between them.
        if re.match(r"Schedule entries at ", title) and not named:
            return "no schedule cell joins them"
    if re.search(r"Blocks the reviewed download: No\b", body) and "block" in mine:
        return "it does not block the download"
    if not fact_list:
        if raw_held & QUALIFIERS & set(re.findall(r"[a-z]+", body.lower())) - raw:
            return "a condition was left out"
        inside = set(_run(body))
        return "" if _tied([w for w in mine if w in inside or w in _PLACE], _run(body)) else "the facts are not tied together in the source"
    return ""


def _neutral_heading(passage):
    """Closed producer label grammar; unknown or declarative titles stay in the source panel."""
    title, kind = passage["title"].strip().casefold(), passage.get("kind")
    if kind in ("Protocol: Study design", "Trial summary"):
        return title in {"planned participants", "planned number of participants", "planned number of subjects",
                         "minimum age", "maximum age", "sex", "phase", "blinding", "design model"}
    if kind in ("Protocol: Endpoints", "Protocol: Endpoint", "Endpoint links"):
        return title in {"response", "temperature response", "tumour response", "tumor response",
                         "treatment response", "objective response", "overall response"}
    if kind == "Schedule":
        return bool(re.fullmatch(r"schedule entries at (?:screening|baseline|follow-up|(?:day|week|month|visit) \d+)", title))
    return False


def bound_statement(text, cited):
    """Back a complete assertion with a single passage, never a union of unbound tokens."""
    key = _claim_key(text)
    if not key:
        return False
    # A title can itself be a clinical assertion whose scope is in its body.
    # Only known noun labels may be echoed alone. Reject before the generic
    # paraphrase path can mistake the heading's words for body evidence.
    headings = [p for p in cited if _same(text, p["title"])]
    if headings:
        return any(_same(text, p["text"]) or (text.strip() == p["title"].strip()
                   and _neutral_heading(p)) for p in headings)

    def backs(t, sources):
        for p in sources:
            typed = _typed_relation(t, p)
            if typed is not None:
                if typed:
                    return True
                continue
            title, body = p["title"].strip(), p["text"].strip()
            sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", body)
            if any(_same(t, s) for s in (body, title, *sentences) if s):
                return True
            if any(not _unbacked(t, p, part, listed) for part, listed in _parts(p)):
                return True
        return False

    if backs(text, cited):
        return True
    # Split a conjunction only across independently cited facts with the same
    # named source entity. Titles alone (or missing source identifiers) do not
    # make two clinical records about the same thing.
    halves = [h for h in re.split(r"(?:,|;)\s+(?:and |which |but )?(?=(?:the |this |it |is |blocks |with )|[a-z]+ is )|\s+and\s+(?=blocks )", text) if h.strip()]
    subjects = {(p["title"], p.get("source")) for p in cited}
    # draft_ask.passages emits the same item key for Decision and its Open
    # item. Other kinds expose container IDs (Collation, form OID, DTAID),
    # which may be shared by unrelated rows.
    kinds = {p.get("kind") for p in cited}
    if (len(cited) != 2 or kinds != {"Decision", "Open item"} or len(halves) < 2
            or len(subjects) != 1 or not cited[0].get("source")):
        return False
    return all(backs(h, cited) for h in halves)
