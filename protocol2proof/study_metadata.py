"""Inspect source-pinned USDM scheduling metadata, not form or clinical accuracy."""
import argparse
import hashlib
import json
from pathlib import Path

from .occurrence_scope import build_occurrence_graph


def inspect_file(path, expected_sha256, selector):
    raw = Path(path).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected_sha256:
        raise ValueError("input bytes do not match expected SHA-256")
    graph = build_occurrence_graph(json.loads(raw), study_identifier=selector)
    pairs = {(r["activity_id"], r["encounter_id"]) for r in graph["occurrences"].values()
             if {"activity_id", "encounter_id"} <= r["facts"].keys()}
    return dict(study_id=graph["study_id"], version=graph["version"],
                study_identity=graph["study_identity"], input_sha256=digest,
                canonical_sha256=graph["source_sha256"], obligations=len(graph["occurrences"]),
                cited_direct_activity_encounter_pairs=len(pairs))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path")
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--identifier", nargs=2, metavar=("SCOPE_ID", "TEXT"))
    args = parser.parse_args()
    try:
        result = inspect_file(args.path, args.sha256, tuple(args.identifier) if args.identifier else None)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"metadata refused: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
