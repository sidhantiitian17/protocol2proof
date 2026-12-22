"""Form×encounter reference agreement, not clinical approval or held-out evidence.

Call only after freezing source-only predictions. Novel identity alignment never
uses visit cells, sponsor OIDs, fuzzy labels, or opportunistic tie-breaking.
"""
from collections import defaultdict
from collections.abc import Mapping


def _text(value):
    return isinstance(value, str) and bool(value) and value == value.strip()


def _ids(value, label):
    if not isinstance(value, (list, tuple, set, frozenset)) or not all(map(_text, value)):
        raise ValueError(f"{label} must contain nonblank identifiers")
    if len(set(value)) != len(value):
        raise ValueError(f"{label} contains duplicate identifiers")
    return frozenset(value)


def _forms(rows, study, version, new_kind):
    if not isinstance(rows, (list, tuple)):
        raise ValueError("expected a sequence of forms")
    result = {}
    for row in rows:
        if not isinstance(row, Mapping) or not _text(row.get("id")) or row["id"] in result:
            raise ValueError("each form ID must be present and unique")
        if row.get("kind") not in ("library", new_kind):
            raise ValueError("invalid form kind")
        if row.get("study", study) != study or row.get("version", version) != version:
            raise ValueError("study/version mismatch")
        activities = _ids(row.get("activities", ()), "activities")
        cells = _ids(row.get("cells"), "cells")
        pending = _ids(row.get("pending", ()), "pending")
        if cells & pending or (pending and new_kind == "new"):
            raise ValueError("invalid pending cells")
        scope = []
        for key in ("domain", "role"):
            value = row.get(key)
            if value is not None and not _text(value):
                raise ValueError(f"invalid {key}")
            norm = " ".join(value.casefold().split()) if value else None
            # Placeholder or missing classification is absence of evidence,
            # not a discriminator.
            scope.append(None if norm in ("unknown", "n/a", "c17649") else norm)
        result[row["id"]] = (row["kind"], activities, cells, pending, tuple(scope))
    return result


def _agreement(emitted, reference):
    tp = len(emitted & reference)
    return {
        "tp": tp, "fp": len(emitted) - tp, "fn": len(reference) - tp,
        "support": len(reference), "predicted": len(emitted),
        "recall": tp / len(reference) if reference else None,
        "precision": tp / len(emitted) if emitted else None,
    }


def _group_novel(rows, novel_kind):
    groups = defaultdict(list)
    for oid, (kind, activities, _cells, _pending, scope) in rows.items():
        if kind == novel_kind and activities:
            groups[activities].append((oid, scope))
    return groups


def _novel_pairs(predicted, reference):
    pg = _group_novel(predicted, "proposed_new")
    rg = _group_novel(reference, "new")
    pairs = {}
    for key in pg.keys() & rg.keys():
        possible_right = defaultdict(list)
        possible_left = defaultdict(list)
        for p, left in pg[key]:
            for r, right in rg[key]:
                if not any(a is not None and b is not None and a != b for a, b in zip(left, right)):
                    possible_right[p].append((r, left, right))
                    possible_left[r].append(p)
        for p, options in possible_right.items():
            if len(options) != 1:
                continue
            r, left, right = options[0]
            if len(possible_left[r]) != 1:
                continue
            if (len(pg[key]) > 1 or len(rg[key]) > 1) and not any(
                a is not None and a == b for a, b in zip(left, right)
            ):
                continue
            pairs[p] = r
    return pairs


def _coords(rows, kind=None):
    return {(form, cell) for form, data in rows.items()
            if kind is None or data[0] == kind for cell in data[2]}


def score_forms(predictions, reference, *, study, version):
    """Score one study/version; caller ensures domain/role values are source-bound.

    Proposed IDs are not official OIDs, even if their strings collide.
    Keep all gold positives in exact and aligned metrics, even when unmatched
    or pending. Strict-library retains only library-kind forms on both sides.
    Precision is reference agreement and does not adjudicate non-reference cells.
    """
    if not _text(study) or not _text(version):
        raise ValueError("study and version are required")
    pred = _forms(predictions, study, version, "proposed_new")
    gold = _forms(reference, study, version, "new")
    novel = _novel_pairs(pred, gold)
    mapped = {
        **novel,
        **{oid: oid for oid, data in pred.items() if data[0] == "library"
           and oid in gold and gold[oid][0] == "library"},
    }
    def projected(mapping, kind=None, novel_kind=None, log=None):
        predicted = {
            ("reference", mapping[oid], cell) if oid in mapping else ("unmatched", oid, cell)
            for oid, cell in _coords(pred, kind) if log is None or (cell == "LOGS") == log
        }
        expected = {
            ("reference", oid, cell) for oid, cell in _coords(gold, novel_kind or kind)
            if log is None or (cell == "LOGS") == log
        }
        return _agreement(predicted, expected)

    confirmed = {p: r for p, r in mapped.items() if p not in novel or
                 (pred[p][4][0] is not None and pred[p][4][0] == gold[r][4][0])}
    return {
        "study": study, "version": version,
        "exact_oid": _agreement(
            {("proposed" if pred[oid][0] == "proposed_new" else "official", oid, cell)
             for oid, cell in _coords(pred)},
            {("official", oid, cell) for oid, cell in _coords(gold)},
        ),
        "strict_library": _agreement(_coords(pred, "library"), _coords(gold, "library")),
        "aligned": projected(mapped),
        "aligned_library": projected(mapped, "library"),
        "aligned_new": projected(mapped, "proposed_new", "new"),
        "aligned_schedule": projected(mapped, log=False),
        "aligned_logs": projected(mapped, log=True),
        "aligned_domain_confirmed": projected(confirmed),
        "pending_cells": sum(len(data[3]) for data in pred.values()),
        "aligned_novel_forms": len(novel),
        "unaligned_proposed_forms": sum(data[0] == "proposed_new" for data in pred.values()) - len(novel),
        "unaligned_reference_new_forms": sum(data[0] == "new" for data in gold.values()) - len(novel),
    }
