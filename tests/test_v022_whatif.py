import unittest
from copy import deepcopy
from test_study_drafts import protocol, STUDY
from protocol2proof import draft_whatif as w
from protocol2proof.recall_dev import canonical,digest
class Preview(unittest.TestCase):
    def test_stateless(self):
        doc=protocol(); raw=canonical(doc); pin=digest(raw)
        body={"kind":"participants","count":180}
        a=w.preview(doc,STUDY,"1.0",body,source_sha256=pin)
        self.assertEqual(a,w.preview(deepcopy(doc),STUDY,"1.0",body,source_sha256=pin))
        self.assertEqual(raw,canonical(doc))
        self.assertEqual(a["document"]["study"]["versions"][0]["versionIdentifier"],"1.0")
        for who,version,sha in [(STUDY,"2.0",pin),("Other","1.0",pin),(STUDY,"1.0","old")]:
            with self.assertRaises(w.WhatIfRefused):w.preview(doc,who,version,body,source_sha256=sha)
    def test_ambiguous_instance(self):
        doc=protocol(); d=doc["study"]["versions"][0]["studyDesigns"][0]
        instances=d["scheduleTimelines"][0]["instances"]; instances.append(dict(instances[0],id="parallel"))
        with self.assertRaises(w.WhatIfRefused):
            w.preview(doc,STUDY,"1.0",dict(kind="activity",id="ACT-01",visit="ENC-01",change="remove"),source_sha256=digest(canonical(doc)))
    def test_endpoint_no_shared_schedule_changes(self):
        doc=protocol(); d=doc["study"]["versions"][0]["studyDesigns"][0]
        a=w.preview(doc,STUDY,"1.0",dict(kind="endpoint",id="EP-1",visit="ENC-01"),source_sha256=digest(canonical(doc)))
        self.assertEqual(d["scheduleTimelines"],a["document"]["study"]["versions"][0]["studyDesigns"][0]["scheduleTimelines"])
        e=d["objectives"][0]["endpoints"][0]
        next(x for x in e["extensionAttributes"] if x["url"].endswith("assessedAtEncounterIds"))["valueString"]="ENC-01;ENC-02"
        with self.assertRaises(w.WhatIfRefused):w.preview(doc,STUDY,"1.0",dict(kind="endpoint",id="EP-1",visit="ENC-01"),source_sha256=digest(canonical(doc)))
    def test_restart_no_revival(self):
        import importlib
        doc=protocol()
        args=(doc,STUDY,"1.0",dict(kind="participants",count=450))
        a=w.preview(*args,source_sha256=digest(canonical(doc)))
        importlib.reload(w)
        self.assertEqual(a,w.preview(*args,source_sha256=digest(canonical(doc))))
        self.assertFalse(any(k in a for k in ("approval","history","executable")))
    def test_ambiguous_source_semantics_are_refused(self):
        for fault in ["event","duration","dependent","bad-window","duplicate","conditional","conflicting"]:
            doc=protocol(); d=doc["study"]["versions"][0]["studyDesigns"][0]; enc=d["encounters"][0]
            tl=d["scheduleTimelines"][0]; t=tl["timings"][0]
            body=dict(kind="visit",id=enc["id"],day=4,before=2,after=2)
            if fault=="event":enc["label"]="Unscheduled visit"
            elif fault=="duration":t["value"]="P2D";t["valueLabel"]="Day 2"
            elif fault=="dependent":t["relativeToScheduledInstanceId"]="SAI-01"
            elif fault=="bad-window":t["windowUpper"]="Next cycle"
            elif fault=="duplicate":enc["extensionAttributes"]*=2
            elif fault=="conditional":
                body=dict(kind="activity",id="ACT-06",visit=enc["id"],change="add")
                tl["instances"][0]["conditionId"]="If needed"
            else:
                body=dict(kind="endpoint",id="EP-1",visit=enc["id"])
                d["objectives"][0]["endpoints"][0]["measuredByActivityIds"]=["ACT-06"]
            with self.subTest(fault=fault),self.assertRaises(w.WhatIfRefused):
                w.preview(doc,STUDY,"1.0",body,source_sha256=digest(canonical(doc)))
