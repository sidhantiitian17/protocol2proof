"""Metadata-only workbook. No R evaluation, patient observations or sponsor approval."""
from io import BytesIO
from openpyxl import Workbook
from .export import _add_sheet

# Documented draft metadata dictionary (sdtm.oak 0.2.0), not an executable schema.
OAK_COLUMNS = """study_number raw_source_model raw_dataset raw_dataset_ordinal raw_dataset_label
raw_variable raw_variable_label raw_variable_ordinal raw_variable_type raw_data_format study_specific
annotation_ordinal mapping_is_dataset annotation_text target_domain target_sdtm_variable
target_sdtm_variable_role target_sdtm_variable_codelist_code target_sdtm_variable_controlled_terms_or_format
target_sdtm_variable_ordinal origin mapping_algorithm sub_algorithm target_hardcoded_value target_term_value
condition_add_raw_dat condition_add_tgt_dat merge_type merge_left merge_right merge_condition unduplicate_keys groupby_keys""".split()
DECLARED = frozenset("""raw_dataset raw_variable raw_variable_type raw_data_format annotation_ordinal
mapping_is_dataset target_sdtm_variable_role target_sdtm_variable_codelist_code target_sdtm_variable_ordinal
mapping_algorithm sub_algorithm condition_add_raw_dat""".split())
TEXT = DECLARED - {"annotation_ordinal", "mapping_is_dataset", "target_sdtm_variable_codelist_code",
                   "target_sdtm_variable_ordinal"}
LAB = ("dta_id","vendor_code","test_code","specimen","unit","visit","collection_timepoint","transfer_frequency",
       "transfer_agreement","condition","where","mapping_id","build_id","vendor_registry_sha256")
PROOF = ("mapping_row","build_id","study_version","mapping_id","decision_id","mapping_source_sha256",
         "review_key","attestation","acquisition_id","anchor","occurrence_scope","where","origin","method","source_evidence","clinical_signoff")


def declared_metadata(row):
    spec = row.get("oak_metadata")
    if spec is None:
        return None, "oak_metadata_not_declared"
    if not isinstance(spec,dict) or spec.keys() != DECLARED:
        return None, "unsupported_metadata_shape"
    if (any(not isinstance(spec[k],str) or not spec[k].strip() for k in TEXT)
        or any(type(spec[k]) is not int or spec[k] < 1 for k in ("annotation_ordinal","target_sdtm_variable_ordinal"))
        or spec["mapping_is_dataset"] is not False):
        return None, "invalid_metadata_value"
    # Deliberately narrow: file metadata only, not a general OAK interpreter.
    if spec["mapping_algorithm"] != "condition_add" or spec["sub_algorithm"] not in ("assign_no_ct","assign_ct"):
        return None, "unsupported_algorithm"
    code = spec["target_sdtm_variable_codelist_code"]
    if spec["sub_algorithm"] == "assign_ct" and (not isinstance(code,str) or not code.strip()):
        return None, "required_codelist_not_declared"
    if spec["sub_algorithm"] == "assign_no_ct" and code is not None:
        return None, "codelist_incompatible_with_assign_no_ct"
    return spec, None


def workbook(draft):
    book = Workbook()
    book.remove(book.active)
    mappings, labs, evidence, gaps = [], [], [], []
    build = draft["build_id"]
    pins = draft["source_manifest"]
    for row in draft["rows"]:  # Materialized by existing server-side review gate only.
        if row["state"] != "evidence_checked":
            continue
        mid = row["mapping_id"]
        if row["channel"] == "vendor" and row["target"].startswith("LB."):
            labs.append({**row.get("lab_metadata",{}), "dta_id":row["dta_id"], "vendor_code":row["vendor_code"],
                         "visit":row["anchor"].get("encounter_id"), "condition":row["anchor"].get("condition"),
                         "where":row.get("where"), "transfer_agreement":"not_specified","mapping_id":mid,
                         "build_id":build,"vendor_registry_sha256":pins["vendor_registry"]["sha256"]})
        spec, reason = declared_metadata(row)
        if reason:
            gaps.append({"mapping_id":mid,"reason":reason,"target":row["target"],"build_id":build})
            continue
        domain, variable = row["target"].split(".")
        mappings.append(dict(spec,study_number=draft["study_id"],target_domain=domain,target_sdtm_variable=variable,
                             raw_source_model="e-CRF" if row["channel"]=="EDC" else "eDT"))
        evidence.append({**{k:row.get(k) for k in PROOF},"build_id":build,"study_version":draft["version"],
                         "mapping_row":len(mappings)+1,"mapping_source_sha256":pins["mapping_spec"]["sha256"],
                         "acquisition_id":row["component_id"],"clinical_signoff":False})
    _add_sheet(book,"Study mappings",OAK_COLUMNS,mappings)
    _add_sheet(book,"Row evidence",PROOF,evidence)
    _add_sheet(book,"Transfer draft",LAB,labs)
    _add_sheet(book,"Unresolved",("mapping_id","target","reason","build_id"),gaps)
    _add_sheet(book,"Status",("study_id","version","build_id","scope","draft_only","clinical_signoff"),[draft])
    output = BytesIO()
    book.save(output)
    book.close()
    return output.getvalue()
