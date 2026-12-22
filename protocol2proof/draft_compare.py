"""What two different studies share, from their drafts."""
PARTS = (  # name, output, identity, label
    ("Library forms", "Forms", lambda r: r["FormOID"] if r["Classification"] != "New" else None, "FormName"),
    ("New forms", "Forms", lambda r: r["FormName"].lower() if r["Classification"] == "New" else None, "FormName"),
    ("Edit checks", "EditChecks", lambda r: r["Check ID"] if r["Classification"] != "New" else None, "Condition / Logic (Plain English)"),
    ("Review items", "DMP_Items", lambda r: None if str(r["ItemID"]).startswith("STUDY-") else r["ItemID"], "Data Review Check"),
    ("Review reports", "ReviewReports", lambda r: r["ReportID"], "Report"), ("Vendor transfers", "DTA_Summary", lambda r: r["DTAID"], "Vendor data"),
    ("Vendor tests", "DTA_Concepts", lambda r: (r["DTAID"], str(r["ConceptName"]).lower()), "ConceptName"), ("SDTM datasets", "SDTM_Datasets", lambda r: r["Dataset"], "Description"))


def compare(left, right):
    """Shared and differing components. The same library item in both is shared; that is not a clinical match."""
    out = []
    for name, table, key, label in PARTS:
        a, b = ({key(r): str(r.get(label) or key(r)) for r in t[table][1] if key(r) is not None} for t in (left, right))
        out.append({"part": name, "shared": sorted(a[k] for k in a.keys() & b.keys()), "left": sorted(a[k] for k in a.keys() - b.keys()), "right": sorted(b[k] for k in b.keys() - a.keys())})
    sizes = [{"part": n, "left": len(left[t][1]) if t != "SDTM_TA" else len({r["ARMCD"] for r in left[t][1]}), "right": len(right[t][1]) if t != "SDTM_TA" else len({r["ARMCD"] for r in right[t][1]})}
             for n, t in (("Visits", "Visits"), ("Endpoints", "Endpoints"), ("Eligibility criteria", "SDTM_TI"), ("Arms", "SDTM_TA"))]
    return {"parts": out, "sizes": sizes}
