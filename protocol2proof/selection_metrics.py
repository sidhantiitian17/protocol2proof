"""Study-local descriptive comparison against a frozen partial reference, not clinical truth."""
from math import isfinite, sqrt


def _ratio(k, n):
    if not n:
        return {"numerator":k, "denominator":n, "fraction":None, "wilson95_descriptive":None}
    z = 1.959963984540054
    p = k / n
    d = 1 + z*z/n
    centre = (p + z*z/(2*n))/d
    margin = z*sqrt(p*(1-p)/n + z*z/(4*n*n))/d
    return {"numerator":k, "denominator":n, "fraction":p,
            "wilson95_descriptive":[max(0.,centre-margin),min(1.,centre+margin)]}


def _score(value):
    return type(value) in (float,int) and isfinite(value) and 0 <= value <= 1


def score_study(universe, reference, emitted, pending, thresholds):
    """Inputs are unique cell IDs in ONE study/version and its fixed scoring universe.
    Emitted maps cells to precomputed scores; pending maps non-emitted cells to citations.
    No clinical adjudication is inferred or accepted from a reference comparison.
    """
    universe, reference, called, flagged = map(set,(universe, reference, emitted, pending))
    thresholds = list(thresholds)
    if not (reference | called | flagged) <= universe or called & flagged:
        raise ValueError("invalid cell universe or conflicting decisions")
    if not all(_score(v) for v in [*emitted.values(),*thresholds]):
        raise ValueError("invalid score/threshold")
    if not all(isinstance(v,str) and v.strip() for v in pending.values()):
        raise ValueError("pending requires source citation")
    def measures(selected):
        matches = len(selected & reference)
        return {"reference_precision":_ratio(matches,len(selected)),
                "reference_recall":_ratio(matches,len(reference)),
                "coverage":_ratio(len(selected),len(universe))}
    missing = reference - called
    return {**measures(called), "reference_matches":len(reference & called),
            "emitted_unreferenced":len(called-reference),
            "reference_misses":{"cited_pending":len(missing & flagged),"silent":len(missing-flagged)},
            "clinical_judgments":{"unadjudicated":len(universe)},
            "selection_curve":[{"threshold":t,"retained":len(s),**measures(s)} for t in thresholds
                               for s in [{k for k,v in emitted.items() if v >= t}]]}


def manifest_digest(manifest):
    import hashlib
    import json
    canonical = json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",",":"), allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _text(value):
    return isinstance(value,str) and bool(value.strip())


def _unique_ids(values):
    if not isinstance(values,list) or not all(_text(v) for v in values) or len(set(values)) != len(values):
        raise ValueError("IDs must be unique nonblank strings")
    return set(values)


def score_manifest(manifest, expected_sha256):
    if manifest_digest(manifest) != expected_sha256:
        raise ValueError("scoring manifest differs from registered digest")
    if set(manifest) != {"studies","thresholds"} or not isinstance(manifest["studies"],list) or not manifest["studies"]:
        raise ValueError("register a study list and thresholds")
    thresholds = manifest["thresholds"]
    if (not isinstance(thresholds,list) or not all(_score(t) for t in thresholds)
            or len(thresholds)!=len(set(thresholds))):
        raise ValueError("register distinct numeric thresholds")
    studies, seen = [], set()
    for record in manifest["studies"]:
        if set(record) != {"study","version","universe","reference","emitted","pending","citationIndex"}:
            raise ValueError("unexpected study schema")
        identity = (record["study"],record["version"])
        if not all(_text(v) for v in identity) or identity in seen:
            raise ValueError("invalid or repeated study/version")
        seen.add(identity)
        universe = _unique_ids(record["universe"])
        reference = _unique_ids(record["reference"])
        citations = _unique_ids(record["citationIndex"])
        if not isinstance(record["emitted"],dict) or not isinstance(record["pending"],dict):
            raise ValueError("invalid decisions")
        cited = {}
        for cell, row in record["pending"].items():
            if (not isinstance(row,dict) or set(row)!={"reason","citation"}
                    or not _text(row["reason"]) or not _text(row["citation"]) or row["citation"] not in citations):
                raise ValueError("reason and indexed citation required")
            cited[cell] = row["citation"]
        stats = score_study(universe,reference,record["emitted"],cited,thresholds)
        studies.append({"study":identity[0],"version":identity[1],**stats})
    return {"schema":"reference-selection/1","manifest_sha256":expected_sha256,
            "authority":"partial-reference-only; no clinical adjudication",
            "studies":studies}


def _unique_object(items):
    obj = dict(items)
    if len(obj)!=len(items):
        raise ValueError("duplicate JSON object key")
    return obj


def main():
    import argparse
    import json
    import sys
    from pathlib import Path
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest",type=Path)
    parser.add_argument("--sha256",required=True,help="pre-registered canonical JSON SHA-256")
    args=parser.parse_args()
    try:
        manifest=json.loads(args.manifest.read_text(encoding="utf-8"),object_pairs_hook=_unique_object)
        report=score_manifest(manifest,args.sha256)
    except (OSError,ValueError,TypeError,KeyError) as error:
        print("Invalid metric manifest: "+str(error),file=sys.stderr)
        return 2
    print(json.dumps(report,sort_keys=True,allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
