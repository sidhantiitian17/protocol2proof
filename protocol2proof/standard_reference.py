"""Read-only trace from participant library metadata into a pinned CDISC specialization catalogue.

No inferred study applicability, sponsor approval, visit applicability, or data conversion.
Each CSV reference is one-based logical record number, with the header counted as record 1.
"""
import argparse
import csv
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

SOURCE_COMMIT = "153668c560a9f85d9a2f1a2ec72584ebfa06c2b5"
SOURCE_PATH = "export/archive/cdisc_sdtm_dataset_specializations_20261216.csv"
SOURCE_URL = "https://github.com/cdisc-org/COSMoS/blob/" + SOURCE_COMMIT + "/" + SOURCE_PATH
PIN = "cf956d5f550697ae2b7bc6a6f14b64ac78289efa92eb89f71bfdeb3eab2308f6"
KEEP = """domain vlm_group_id bc_id package_date sdtmig_start_version sdtmig_end_version sdtm_variable
comparator assigned_value codelist codelist_submission_value assigned_term value_list data_type origin_type
origin_source vlm_target""".split()
PRED = re.compile(r'([A-Z]{2})TESTCD (?:EQ|=) "([A-Za-z0-9_]{1,64})"')

class PinnedSpecializations:
    def __init__(self, raw, expected_sha256):
        self.digest = hashlib.sha256(raw).hexdigest()
        if len(raw)>16*1024*1024 or self.digest != expected_sha256:
            raise ValueError("External reference size or SHA-256 mismatch")
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        keys = reader.fieldnames or []
        if not set(KEEP)<=set(keys) or len(set(keys))!=len(keys):
            raise ValueError("Unsupported or ambiguous specialization schema")
        groups=defaultdict(list)
        self.row_count=0
        for n,row in enumerate(reader,2):
            if None in row or any(row[k] is None for k in KEEP):
                raise ValueError("Malformed standard CSV record")
            self.row_count+=1
            if self.row_count>90000:
                raise ValueError("Too many external metadata records")
            if all(row[k] for k in ("domain","vlm_group_id","package_date","sdtm_variable","bc_id")):
                groups[(row["domain"],row["vlm_group_id"],row["bc_id"],row["package_date"],row["sdtmig_start_version"],row["sdtmig_end_version"])].append(
                    {**{k:row[k] for k in KEEP},"csv_record":n})
        self.index=defaultdict(list)
        for key,items in groups.items():
            d=key[0]; codes=[r for r in items if r['sdtm_variable']==d+'TESTCD']
            if len(codes)==1 and codes[0]['comparator']=='EQ' and codes[0]['assigned_value']:
                self.index[(d,codes[0]['assigned_value'])].append((key,items,codes[0]))

def lookup(index, domain, code, variable, specimen=None, unit=None):
    """Exact case-sensitive TESTCD + target variable; explicit supplied qualifiers must be documented."""
    out=dict(standard_sha256=index.digest,scope="standard_reference_only",sponsor_verified=False,
             study_applicable=False,importable=False,candidates=[],skipped={})
    skipped=Counter()
    groups=index.index.get((domain,code),[])
    out["test_code_group_count"]=len(groups)
    for key,rows,code_row in sorted(groups):
        target=[r for r in rows if r["sdtm_variable"]==variable]
        if len(target)!=1:
            skipped["missing_or_duplicate_target"]+=1;continue
        qualifiers=[]
        for suffix,expected in (("SPEC",specimen),("ORRESU",unit)):
            if expected is None:continue
            qr=[r for r in rows if r["sdtm_variable"]==domain+suffix]
            if len(qr)!=1 or not isinstance(expected,str) or not expected.strip():
                skipped["unconfirmed_"+suffix]+=1;break
            r=qr[0]
            allowed={r["assigned_value"]} if r["assigned_value"] else set(r["value_list"].split(";"))
            if expected not in allowed:
                skipped["unconfirmed_"+suffix]+=1;break
            qualifiers.append(r)
        else:
            out["candidates"].append(dict(group=key[1],test_code=code_row,variable=target[0],confirmed_qualifiers=qualifiers,
                remaining_predicates=[r for r in rows if r["comparator"] and r not in [*qualifiers,code_row]]))
    out["skipped"]=dict(skipped)
    out["status"]={0:"abstain",1:"unique_reference"}.get(len(out["candidates"]),"ambiguous")
    return out

def _refs(lib,row):
    refs=[]
    for pointer in row.get("evidence",[]):
        name=pointer.split("#",1)[0]
        digest=lib.get("files",{}).get(name)
        if isinstance(digest,str) and re.fullmatch(r'[0-9a-f]{64}',digest):
            refs.append(dict(pointer=pointer,sha256=digest))
    return refs

def catalogue_dossiers(lib, index):
    """Private reviewer packets. Generic/unsupported WHERE rows are never assigned a test code."""
    result=[]
    fields=defaultdict(list)
    for field in lib.get("collection",[]):
        refs=_refs(lib,field)
        if field.get("sdtm_target") and refs:
            fields[field["sdtm_target"]].append(dict(field=field["id"],input_refs=refs,predicate_verified=False))
    for row in lib.get("sdtm",[]):
        cond=row.get("where"); m=PRED.fullmatch(cond) if isinstance(cond,str) else None
        refs=_refs(lib,row)
        if not m or m[1]!=row.get("domain") or not refs:continue
        o=lookup(index,m[1],m[2],row.get("variable"))
        result.append(dict(input_kind="participant_sdtm_where",input_refs=refs,field=row.get("id"),
                           target_only_fields=fields.get(row.get("id"),[]),**o))
    for row in lib.get("vendor_tests",[]):
        domain=row.get("domain");code=row.get("test_code");refs=_refs(lib,row)
        if not domain or not code or len(refs)<2:continue
        # Only explicit DTA registrations. Missing specimen/unit is not positive evidence.
        # Compare terms literally; no unsafe unit case-fold or unrecorded conversions.
        o=lookup(index,domain,code,domain+"TESTCD",row.get("specimen"),row.get("unit"))
        result.append(dict(input_kind="participant_vendor_registration",input_refs=refs,field=row.get("id"),**o))
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("participant_kit");parser.add_argument("cosmos_csv")
    args=parser.parse_args()
    from .library import load_library_zip
    with Path(args.cosmos_csv).open("rb") as f:
        index=PinnedSpecializations(f.read(16*1024*1024+1),PIN)
    lib=load_library_zip(args.participant_kit)
    rows=catalogue_dossiers(lib,index)
    counts={k:dict(Counter(x["status"] for x in rows if x["input_kind"]==k))
            for k in ("participant_sdtm_where","participant_vendor_registration")}
    print(json.dumps(dict(standard_url=SOURCE_URL,standard_sha256=index.digest,standard_records=index.row_count,
        participant_rows={"sdtm":len(lib["sdtm"]),"vendor":len(lib["vendor_tests"])},
        comparisons=counts,
        distinct_collection_fields_with_same_target_only=len({f["field"] for r in rows for f in r.get("target_only_fields",[])}),
        vendor_rows_with_code_hit_before_qualifier_check=sum(r["test_code_group_count"]>0 for r in rows if r["input_kind"]=="participant_vendor_registration"),
        independently_approved_study_mappings=0),sort_keys=True))

if __name__=="__main__":main()
