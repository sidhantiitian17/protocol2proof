"""Read-only, descriptive comparison between different study designs."""
from collections import Counter
from .service import FAMILIES


def _profile(build):
    ledger = build["ledger"]
    coordinates = ledger.get("source_coordinates") or {}
    origins, routes, domains = {}, Counter(), Counter()
    for row in ledger["obligations"]:
        oid = row["id"]
        if not oid or oid in origins:
            raise ValueError("Ambiguous obligation identity")
        origins[oid] = {p for p in row.get("evidence", ()) if coordinates.get(p)}
        routes[str(row.get("route") or "unknown").casefold()] += 1
        domains[str(row.get("domain") or "unknown").upper()] += 1
    families = {}
    for family in FAMILIES:
        rows = build["artifacts"].get(family)
        if rows is None:
            families[family] = {"total":None, "witness_linked":None}
            continue
        linked = 0
        for row in rows:
            refs = row.get("obligation_ids") or []
            pointers = set(row.get("evidence") or [])
            # Every named obligation must share a non-null pointer witness with
            # this draft row. That supports a trace, not the row's clinical meaning.
            if refs and all(origins.get(oid,set()) & pointers for oid in refs):
                linked += 1
        families[family] = {"total":len(rows), "witness_linked":linked}
    return {"study_id":ledger["study_id"], "version":ledger["version"],
            "obligations":len(origins), "witnessed_obligations":sum(bool(p) for p in origins.values()),
            "routes":dict(sorted(routes.items())), "domains":dict(sorted(domains.items())), "families":families}


def compare_profiles(left,right):
    if not left["ledger"].get("study_id") or not right["ledger"].get("study_id") or left["ledger"]["study_id"] == right["ledger"]["study_id"]:
        raise ValueError("Profile comparison requires two different named studies")
    a,b = _profile(left), _profile(right)
    deltas = {}
    for f in FAMILIES:
        l,r = a["families"][f]["total"], b["families"][f]["total"]
        deltas[f] = r-l if l is not None and r is not None else None
    return {"left":a, "right":b, "artifact_deltas":deltas,
            "basis":"Counts describe draft outputs and cited obligations; a shared shape is not clinical equivalence.",
            "approval_transfer":False, "clinical_equivalence":False}
