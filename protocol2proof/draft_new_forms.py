"""Field-design evidence is not CDASH/SDTM mapping authority."""
import re

PENDING = "PENDING"
FIELD_COLUMNS = ("Field Design Basis", "Source Domain Nomination", "Variable Status")
SDTM_PAIR = ("SDTM Target Domain", "SDTM Target Variable")


def field_authority(basis, domain=None):
    # Even a syntactically valid declared domain is evidence only.
    hint = domain if isinstance(domain,str) and re.fullmatch(r"[A-Z]{2}",domain) else PENDING
    return {"Field Design Basis":basis, "Source Domain Nomination":hint,
            "Variable Status":"Pending separate field-value review",
            "CDASH Variable":PENDING, **dict.fromkeys(SDTM_PAIR,PENDING)}


def field_value_authority(values, *, reviewed_export, pair_counts):
    """Only allow a separate reviewed, exact, unique catalogue pair in export.

    A catalogue match annotates metadata compatibility, not clinical use.
    Draft entries are visible to the editor; they grant no reviewed authority.
    """
    values = dict(values)
    pair = tuple(values.get(key) for key in SDTM_PAIR)
    if reviewed_export and not standard_cdash_name(values.get("CDASH Variable"), pair, pair_counts):
        # A local code is not a CDASH name, so it stays in the audit sheet only.
        values.pop("CDASH Variable",None)
    if reviewed_export and pair_counts.get(pair,0)!=1:
        for key in SDTM_PAIR:
            values.pop(key,None)
    if not values:
        return {}
    status = ("Separate local field-value review (not clinical sign-off)" if reviewed_export
              else "Entered locally; not reviewed mapping authority")
    return {**values,"Variable Status":status}


def standard_cdash_name(name, pair, pair_counts):
    """The target is one library variable, and the name is its domain with a standard CDASH ending."""
    from .draft_proposals import RULES
    domain = pair[0]
    endings = {rule[3] for rule in RULES} | {"ORRES"}
    return bool(name and domain and pair_counts.get(pair,0)==1 and str(name).startswith(domain) and str(name)[len(domain):] in endings)
