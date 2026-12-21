"""Supported normalized SDTM predicate: one domain-qualified exact TESTCD equality."""
import re

_EQUALITY = re.compile(r' *([A-Z]{2})TESTCD +(?:EQ|=) +"([A-Za-z0-9_]{1,64})" *')


def target_applies(record, obligation):
    if any(isinstance(k,str) and k.casefold().startswith("where") and k!="where" for k in record):
        return False
    if "where" not in record:
        return True
    clause = record["where"]
    if not isinstance(clause,str) or len(clause)>256:
        return False
    match = _EQUALITY.fullmatch(clause)
    return bool(match and match[1]==record.get("domain")==obligation.get("domain")
                and match[2]==obligation.get("test_code"))
