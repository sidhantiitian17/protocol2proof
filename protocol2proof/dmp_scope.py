"""Study-specific DMP applicability, from operator-supplied evidence, not text similarity.

A reviewed link is a supplied decision record, not authentication of its author.
No participant workbook, source narrative or threshold is invented by this seam.
"""


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _refs(values):
    return isinstance(values, list) and bool(values) and all(_text(v) for v in values)


def resolve_link(item, ob, study_id, version):
    """Return the single attributable decision for this exact study/version/obligation."""
    links = item.get("applicability_links")
    if not isinstance(links, list) or not all(_text(v) for v in (study_id,version,ob.get("id"),item.get("id"))):
        return None
    relevant = [x for x in links if isinstance(x,dict) and
                (x.get("study_id"),x.get("version"),x.get("obligation_id")) == (study_id,version,ob["id"])]
    if len(relevant) != 1:
        return None
    link = relevant[0]
    if (not _text(ob.get("concept")) or link.get("concept") != ob["concept"] or
        (item.get("concept") and item.get("concept") != ob["concept"]) or
        not _refs(ob.get("evidence")) or link.get("source_ref") not in ob["evidence"] or
        not _refs(item.get("evidence")) or link.get("item_ref") not in item["evidence"] or
        not _refs(link.get("evidence"))):
        return None
    if link.get("basis") == "reviewed_crosswalk" and _text(link.get("reviewer")):
        return link
    if link.get("basis") == "protocol_explicit" and isinstance(ob.get("dmp_item_refs"),list):
        ref = {"item_id":item["id"], "pointer":link["source_ref"]}
        if ref in ob["dmp_item_refs"]:
            return link
    return None


def threshold_context(item):
    """Presence of a number in sponsor prose is not an executable threshold."""
    x = item.get("threshold_context")
    if (not isinstance(x,dict) or x.get("operator") not in ("<","<=","=",">=",">") or
        not all(_text(x.get(k)) for k in ("population","time_window","basis")) or
        not _refs(x.get("evidence")) or not _refs(item.get("evidence")) or
        not set(x["evidence"]).issubset(item["evidence"])):
        return None
    return x
