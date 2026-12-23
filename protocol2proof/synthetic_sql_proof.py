"""Reproducible synthetic-only SQL-engine rehearsal. Does not launch CORE or take study input.

From Protocol2Proof: python -m protocol2proof.synthetic_sql_proof prepare baseline /new/baseline
Repeat with mutation /new/mutation. In a separately verified disposable, non-root environment
with Python 3.12, a private temporary PostgreSQL capability and pinned engine dependencies/cache,
use a fresh environment (no DATABASE_* or .env; never point at an existing database).
From Verisian CORE v1.0.0 (4a734105540a83f1df80d061df5049bd4b6bda4d):
python core.py validate -mem -s sdtmig -v 3-4 -ct sdtmct-2025-09-26 -ft xpt -rr -of JSON -d /new/baseline/xpt -o /new/baseline/core
Repeat with mutation paths. See https://github.com/verisianHQ/cdisc-rules-engine/tree/v1.0.0
Return only raw synthetic JSON. Compare findings by rule and domain, not an exit code alone:
python -m protocol2proof.synthetic_sql_proof summarise baseline /new/baseline/core.json
A matched baseline is not guaranteed to have no findings. Without independent supervision a
returned report cannot establish which files the engine actually processed.
"""
import argparse
import hashlib
import json
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from .draft_design import DESIGN
from .draft_quality import datasets

_CASES = ("baseline", "mutation")


def fixture_archive(case):
    if case not in _CASES:
        raise ValueError("Only authored baseline and mutation cases are supported")
    study = "SYNTH-DESIGN"
    by_domain = {
        "TA": dict(ARMCD="A", ARM="Arm A", TAETORD=1, ETCD="EL01" if case == "baseline" else "EL99",
                   ELEMENT="Observation", EPOCH="TREATMENT"),
        "TE": dict(ETCD="EL01", ELEMENT="Observation", TESTRL="Entry", TEENRL="Completion", TEDUR="P7D"),
        "TV": dict(ARMCD="A", VISITNUM=1, VISIT="Entry", VISITDY=1, TVSTRL="Entry"),
        "TI": dict(IETESTCD="INC01", IETEST="Synthetic criterion", IECAT="INCLUSION", TIVERS="1"),
        "TS": dict(TSSEQ=1, TSPARMCD="NARMS", TSPARM="Planned Number of Arms", TSVAL="1"),
    }
    tables = {"SDTM_"+d: (DESIGN["SDTM_"+d], [dict(STUDYID=study, DOMAIN=d, **row)])
              for d, row in by_domain.items()}
    return datasets(study, "1", tables)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("prepare", "summarise"))
    parser.add_argument("case", choices=_CASES)
    parser.add_argument("path", type=Path, help="new output directory for prepare, local raw synthetic JSON for summarise")
    a = parser.parse_args(argv)
    raw = fixture_archive(a.case)
    if a.mode == "prepare":
        from .xpt_bridge import convert_archive
        files, manifest = convert_archive(raw)
        a.path.mkdir(mode=0o700, exist_ok=False)
        target = a.path / "xpt"
        target.mkdir()
        for name, data in files.items():
            (target / name).write_bytes(data)
        (a.path / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2)+"\n")
        (a.path / "dataset-json.zip").write_bytes(raw)
        print(json.dumps({"case": a.case, "input_zip_sha256": hashlib.sha256(raw).hexdigest(), "prepared_only": True}))
    else:
        from .core_sql_report import summarise_sql
        with a.path.open("rb") as handle:
            data = handle.read(64 * 1024 * 1024 + 1)
        if len(data) > 64 * 1024 * 1024:
            parser.error("raw synthetic report exceeds 64 MiB")
        with ZipFile(BytesIO(raw)) as source:
            expected = {Path(n).stem.upper(): json.loads(source.read(n))["records"] for n in source.namelist()}
        def unique(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError("duplicate raw report key")
            return result
        summary = summarise_sql(json.loads(data, object_pairs_hook=unique), expected,
                                version="3-4", terminology="sdtmct-2025-09-26")
        print(json.dumps({"claimed_case": a.case, "synthetic_fixture_sha256": hashlib.sha256(raw).hexdigest(),
                          "raw_report_sha256": hashlib.sha256(data).hexdigest(), "run_binding_verified": False,
                          "summary": summary}, indent=2, sort_keys=True))
        return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}[summary["verdict"]]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
