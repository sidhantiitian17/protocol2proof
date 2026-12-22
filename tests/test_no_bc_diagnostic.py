"""Synthetic no-BC diagnostic controls; no participant labels."""
import unittest
from protocol2proof.no_bc_diagnostic import Resolver, sources, load_routes
from protocol2proof.recall_dev import canonical, digest

def form(name, domain="ZZ", keywords=""):
    return dict(name=name,domain=domain,keywords=keywords,description="")
def act(name, category="Safety", section="1"):
    fields={"category":category,"m11Section":section,"dataSource":"Site / EDC"}
    return dict(id="synthetic-1",name=name,extensionAttributes=[
        dict(url="https://nest3.0/usdm-ext/"+k,valueString=v) for k,v in fields.items()])
def doc(text, section="1", nid="paragraph"):
    return {"study":{"documentedBy":[{"versions":[{"contents":[{"contentItemId":nid,"sectionNumber":section}]}]}],
                     "versions":[{"narrativeContentItems":[{"id":nid,"text":text}]}]}}
class Diagnostic(unittest.TestCase):
    def setUp(self):
        self.forms={"ALPHA":form("Amber amber tone"),"SURVEY":form("Whisker procedure","PR","survey"),
                    "X":form("Dose vehicle","EX")}
        self.routes={"roles":{"exposure":"X"},"background_sections":["77"]}
    def run_case(self,a,d=None):
        m=Resolver(self.forms,self.routes,sources(d or doc("")))
        return m.resolve(a)
    def test_name_and_cited_have_no_authority_and_keep_provenance(self):
        a=act("Amber tone")
        self.assertEqual(self.run_case(a)["tier"],"NAME")
        d=doc("Record reading on the Amber tone form.",section="9")
        r=self.run_case(a,d)
        self.assertEqual((r["tier"],r["forms"]),("CITED",["ALPHA"]))
        self.assertFalse(r["qualified"]);self.assertEqual(r["citation"]["item_id"],"paragraph")
        self.assertEqual(r["citation"]["section"],"9")
    def test_class_and_abstention(self):
        self.assertEqual(self.run_case(act("Unknown survey"))["tier"],"CLASS")
        self.assertEqual(self.run_case(act("Entirely unfamiliar"))["forms"],[])
        self.assertEqual(self.run_case(act("Administer vehicle","Intervention","77.1"))["tier"],"PENDING")
    def test_different_names_tie_does_not_bind(self):
        self.forms["TWIN"]=form("Tone amber")
        r=self.run_case(act("Amber tone"));self.assertEqual(r["tier"],"PENDING");self.assertFalse(r["forms"])
    def test_citation_own_form_is_proposal_not_real_oid(self):
        r=self.run_case(act("Cloud veil"),doc("Cloud veil on its own form."))
        self.assertEqual(r["forms"],["NEW:synthetic-1"]);self.assertFalse(r["qualified"])
    def test_route_pin_and_invalid_provider(self):
        alias={k:"Z"+k for k in ("exposure","accountability","dose_modification","cycle","dosimetry","adherence","conmed")}
        raw=canonical(dict(schema="diagnostic-routes/1",citation="synthetic",roles=alias,background_sections=["7.8"]))
        self.assertEqual(load_routes(raw,digest(raw))["roles"],alias)
        with self.assertRaises(ValueError):load_routes(raw,"0"*64)
        with self.assertRaises(ValueError):Resolver({},load_routes(raw,digest(raw)),[])

    def test_packet_covers_pending_and_class_even_when_not_emitted(self):
        from protocol2proof.nomination_compat import diagnostic_activity_report
        from protocol2proof.recall_dev import StudyScope
        d=doc("Record readings using the Dose vehicle form.","44")
        acts=[dict(act(n),id=str(ix)) for ix,n in enumerate(("Amber tone","Unknown survey","Entirely unfamiliar"))]
        design={"id":"design","activities":acts,"encounters":[{"id":"v"}],
                "scheduleTimelines":[{"instances":[{"encounterId":"v","activityIds":[a["id"] for a in acts]}]}]}
        d["study"]["name"]="S";d["study"]["versions"][0].update(versionIdentifier="1",studyDesigns=[design])
        scope=StudyScope("S","1")
        rows,orphans=diagnostic_activity_report(d,self.forms,{},scope=scope,routes=self.routes,include_class=False)
        self.assertEqual([r["tier"] for r in rows],["NAME","CLASS","PENDING"])
        self.assertEqual([r["emitted_forms"] for r in rows],[["ALPHA"],[],[]])
        self.assertEqual(orphans[0]["form"],"X");self.assertTrue(all(r["decision_sha256"] for r in rows))
        more,_=diagnostic_activity_report(d,self.forms,{},scope=scope,routes=self.routes,include_class=True)
        self.assertEqual(more[1]["emitted_forms"],["SURVEY"])
        self.assertNotEqual(more[1]["decision_sha256"],rows[1]["decision_sha256"])

    def test_refusal_to_treat_citation_or_name_as_consent_or_safe_selection(self):
        # Diagnostic compatibility intentionally reproduces this weak lexical match:
        # a negated instruction in a different section is *not* clinical authorization.
        r=self.run_case(act("Amber tone"),doc("Never record a reading on the Amber tone form.","44"))
        self.assertEqual(r["tier"],"CITED")
        self.assertNotEqual(r["citation"]["section"],"1")
        self.assertFalse(r["qualified"]);self.assertFalse(r["clinical_signoff"])
        self.assertFalse(self.run_case(act("Amber tone"))["clinical_signoff"])

    def test_wrong_namespace_does_not_enable_intervention_class(self):
        a=act("Administer material","Intervention")
        for e in a["extensionAttributes"]:e["url"]=e["url"].replace("https://nest3.0","https://other.invalid")
        self.assertEqual(self.run_case(a)["tier"],"PENDING")
