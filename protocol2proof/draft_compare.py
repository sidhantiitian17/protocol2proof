"""Descriptive overlap of two source-only builds. Not clinical or sponsor equivalence."""
from collections import defaultdict

# Display names do not identify sponsor equivalence. Only compare catalogue-keyed records.
PARTS = (
    ("Library forms","Forms",("FormOID",),"FormName"),
    ("New forms","Forms",(),"FormName"),
    ("Library fields","Fields",("FormOID","FieldOID"),"Question Text"),
    ("Edit checks","EditChecks",("Check ID",),"Condition / Logic (Plain English)"),
    ("Review items","DMP_Items",("ItemID",),"Data Review Check"),
    ("Review reports","ReviewReports",("ReportID",),"Report"),
    ("Vendor transfers","DTA_Summary",("DTAID",),"Vendor data"),
    ("Vendor tests","DTA_Concepts",("DTAID","VendorTestCode","ConceptID","Specimen","ReportedUnit"),"ConceptName"),
    ("SDTM datasets","SDTM_Datasets",("Dataset",),"Description"),
)


def _index(tables, table, name, keys, display):
    idx=defaultdict(list)
    private_names=[]
    incomplete=[]
    for row in tables.get(table, ((),()))[1]:
        new=row.get("Classification")=="New"
        if name=="New forms" and not new or name in {"Library forms","Library fields","Edit checks"} and new:
            continue
        if name=="Review items" and str(row.get("ItemID")).startswith("STUDY-"):
            continue
        ident=tuple(row.get(k) for k in keys)
        if name=="Vendor tests":
            # A transfer template is not necessarily a collection or reporting route.
            explicit_routes=tuple((k,row[k]) for k in ("Route","CollectionRoute","ReportingRoute","Data Source") if row.get(k))
            if not explicit_routes:
                incomplete.append(str(row.get(display) or "(unnamed)"))
                continue
            ident+=tuple(f"{k}:{v}" for k,v in explicit_routes)
        label=str(row.get(display) or " / ".join(str(x) for x in ident if x) or "(unnamed)")
        if name=="New forms": private_names.append(label)
        elif not all(isinstance(x,str) and x.strip() and x.upper()!="PENDING" for x in ident): incomplete.append(label)
        else: idx[ident].append(label)
    return idx,private_names,incomplete


def compare(left,right):
    parts=[]
    for name,table,keys,label in PARTS:
        a,only_a,missing_a=_index(left,table,name,keys,label)
        b,only_b,missing_b=_index(right,table,name,keys,label)
        shared=[]; ambiguous=missing_a+missing_b
        for ident in sorted(a.keys()|b.keys()):
            x,y=a.get(ident,[]),b.get(ident,[])
            if max(len(x),len(y))>1 or (x and y and x!=y):
                ambiguous.extend(x+y)
            elif x and y: shared.extend(x)
            elif x: only_a.extend(x)
            else: only_b.extend(y)
        parts.append(dict(part=name,shared=sorted(shared),left=sorted(only_a),right=sorted(only_b),
                          ambiguous=sorted(ambiguous)))
    def count(t,name):
        rows=t.get(name,((),()))[1]
        return len({r["ARMCD"] for r in rows}) if name=="SDTM_TA" else len(rows)
    sizes=[dict(part=label,left=count(left,t),right=count(right,t)) for label,t in
           (("Visits","Visits"),("Endpoints","Endpoints"),("Eligibility criteria","SDTM_TI"),("Arms","SDTM_TA"))]
    return dict(parts=parts,sizes=sizes,scope="Source catalogue identity only; no clinical equivalence or approvals.")
