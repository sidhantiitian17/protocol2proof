"""Static, authored fictional registrations. Do not refresh pins from live study data."""
import json
from pathlib import Path

KEY=("SYNTH-LANTERN-WORKBOOK","1.0")
ROOT=Path(__file__).with_name("fixtures")/"workbook"


def inputs():
    registered=json.loads((ROOT/"registration.json").read_bytes())
    package=registered["crosswalk"]
    registry={}
    for kind in ("form_dictionary","vendor_registry","mapping_spec","standards","terminology"):
        pin=package["sources"][kind]
        registry[pin["id"]]={**pin,"kind":kind,"synthetic":True,"data":(ROOT/(kind+".json")).read_bytes()}
    return (package,registry),(registered["rule_source"],(ROOT/"rules.json").read_bytes())
