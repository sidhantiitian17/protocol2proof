"""Invented LANTERN software fixtures; not sponsor data or a clinical protocol."""

# The identifier namespace is the parser's wire-format convention, not a fetched resource.
def _ext(key, value):
    return {"url":"https://nest3.0/usdm-ext/" + key, "valueString":str(value)}


def protocol(version=1, *, study_id="SYNTH-LANTERN"):
    if version not in (1, 2):
        raise ValueError("The synthetic demo has versions 1 and 2 only.")
    items = [
        ("s","Comfort score","QS","COMFORT","points","reported","EDC"),
        ("l","Lantern assay","LB","LANTERN","u/L","serum","external vendor"),
        ("g","Twilight panel","LB","TWILIGHT","u/L","serum","external vendor"),
    ]
    if version == 2:
        items.append(("f","Follow-up score","QS","FOLLOWUP","points","reported","EDC"))
    concepts=[]; activities=[]
    for cid,name,domain,code,unit,specimen,source in items:
        concepts.append(dict(id=cid,name=name,extensionAttributes=[
            _ext("targetSdtmDomain",domain),_ext("proposedTestCode",code),
            _ext("specimen",specimen),_ext("protocolUnit",unit)]))
        activities.append(dict(id="a"+cid,name=name,description="Record " + name.lower() + ".",
                               biomedicalConceptIds=[cid],extensionAttributes=[_ext("dataSource",source)]))
    enc = [{"id":"intake","label":"Intake","extensionAttributes":[_ext("nominalStudyDay",1)]},
           {"id":"follow","label":"Follow-up","scheduledAtId":"timing"}]
    timeline = {"id":"timeline","instances":[
        {"id":"intake-visit","encounterId":"intake","activityIds":["as","al"]},
        {"id":"follow-visit","encounterId":"follow","activityIds":["as","ag"]+(["af"] if version==2 else [])}],
        "timings":[{"id":"timing","type":{"decode":"After"},"value":"P14D",
                    "windowLower":"P1D","windowUpper":"P2D" if version==1 else "P4D",
                    "relativeToScheduledInstanceId":"intake-visit","relativeFromScheduledInstanceId":"follow-visit"}]}
    return {"study":{"id":study_id,"versions":[{"versionIdentifier":f"{version}.0",
        "studyIdentifiers":[{"text":study_id}],"biomedicalConcepts":concepts,
        "conditions":[{"id":"co","text":"If the participant attends follow-up","appliesToIds":["ag"]}],
        "studyDesigns":[{"id":"design","activities":activities,"encounters":enc,
                         "scheduleTimelines":[timeline]}]}]}}


def library():
    """A tiny authored catalog. The missing Twilight vendor code is deliberate."""
    return {
        "collection":[{"id":"comfort-item","concept":"Comfort score","specimen":"reported",
            "unit":"points","domain":"QS","route":"EDC","test_code":"COMFORT",
            "form_oid":"LANTERN.QS","field_oid":"LANTERN.COMFORT","question":"Comfort score?",
            "cdash_variable":"QSORRES","sdtm_target":"QS.QSORRES","is_log":False,
            "library_level":"sponsor","evidence":["fixture:library/collection/comfort-item"]}],
        "vendor_tests":[{"id":"lantern-assay","concept":"Lantern assay","specimen":"serum",
            "unit":"u/L","domain":"LB","test_code":"LANTERN","vendor_code":"SYN-LAN-01",
            "source":"external vendor","evidence":["fixture:library/vendor_tests/lantern-assay"]}],
        "dmp":[{"id":"plan-comfort","concept":"Comfort score","report_id":"comfort-review",
            "threshold":None,"unit":"points","evidence":["fixture:library/dmp/plan-comfort"]}],
        "reports":[{"id":"comfort-review","label":"Comfort score review",
            "evidence":["fixture:library/reports/comfort-review"]}]}


def other_protocol():
    """Independently authored, smaller ORBIT study for cross-study tooling."""
    return {"study":{"id":"SYNTH-ORBIT","versions":[{"versionIdentifier":"1.0",
        "studyIdentifiers":[{"text":"SYNTH-ORBIT"}],
        "biomedicalConcepts":[{"id":"orbit-q","name":"Comfort score",
             "extensionAttributes":[_ext("targetSdtmDomain","QS"),_ext("protocolUnit","points"),
                 _ext("specimen","reported"),_ext("proposedTestCode","COMFORT")]}],
        "studyDesigns":[{"id":"orbit-design",
            "activities":[{"id":"orbit-assess","name":"Intake diary","biomedicalConceptIds":["orbit-q"],
                "extensionAttributes":[_ext("dataSource","EDC")]},
                {"id":"orbit-note","name":"Unscheduled diary note","description":"Track an unscheduled note.",
                 "extensionAttributes":[_ext("dataSource","EDC")]}],
            "encounters":[{"id":"orbit-start","label":"Intake","extensionAttributes":[_ext("nominalStudyDay",1)]}],
            "scheduleTimelines":[{"id":"orbit-timeline","instances":[
                {"id":"orbit-visit","encounterId":"orbit-start","activityIds":["orbit-assess"]}]}]}]}]}}
