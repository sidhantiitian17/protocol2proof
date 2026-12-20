"""Local pipeline orchestration. An evidence issue is data, not a passing result."""
from dataclasses import dataclass
from typing import Callable
from . import demo

FAMILIES = ("ecrf","cdash","collation","dta","edit_checks","dmp","reports","sdtm")


@dataclass(frozen=True)
class Stages:
    ingest: Callable
    collection: Callable
    downstream: Callable
    verify: Callable
    compare: Callable


def _production_stages():
    from .ingest import load_protocol
    from .collection import build_collection
    from .downstream import build_downstream
    from .review import verify, compare
    return Stages(load_protocol, build_collection, build_downstream, verify, compare)


def compile_study(payload, library, *, stages=None):
    """Compile one nested protocol using a normalized local library, never issue approvals."""
    ops = stages or _production_stages()
    ledger = ops.ingest(payload)
    collection = ops.collection(ledger, library)
    downstream = ops.downstream(ledger, collection, library)
    artifacts = {k: list(collection.get(k, [])) + list(downstream.get(k, [])) for k in FAMILIES}
    artifacts["warnings"] = [w for group in (ledger, collection, downstream)
                             for w in group.get("warnings", [])]
    return {"study":ledger, "artifacts":artifacts, "verification":ops.verify(ledger, {k:artifacts[k] for k in FAMILIES}),
            "comparison":None}


def compile_demo(version=1, *, stages=None):
    ops = stages or _production_stages()
    library = demo.library()
    result = compile_study(demo.protocol(version), library, stages=ops)
    if version == 2:
        prior = compile_study(demo.protocol(1), library, stages=ops)
        def envelope(r):
            return {"ledger":r["study"], "artifacts":{k:r["artifacts"][k] for k in FAMILIES}}
        result["comparison"] = ops.compare(envelope(prior), envelope(result))
    return result


if __name__ == "__main__":
    import argparse
    import json
    parser = argparse.ArgumentParser(description="Compile an entirely synthetic Protocol2Proof study")
    parser.add_argument("--demo", type=int, choices=(1,2), default=1)
    args = parser.parse_args()
    print(json.dumps(compile_demo(args.demo), indent=2, ensure_ascii=False))
