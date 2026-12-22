"""Shared boundary acceptance tests. Only fictional studies, all keys generated."""
from concurrent.futures import ThreadPoolExecutor
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

from protocol2proof import shared_workbench as shared

ORIGIN = "https://localhost:8443"

class WorkspaceReview(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "state"
        self.keys = {}
        for name, role, workspace in [("one","reviewer","red"),("two","viewer","red"),("three","reviewer","blue")]:
            self.keys[name] = shared.provision(self.root, name, role, workspace, ["lantern:1"])
        self.clock = [1000]
        self.app = shared.create_shared_app(self.root, ORIGIN, now=lambda:self.clock[0])
    def test_account_study_order_preserved_with_scoped_neighbors(self):
        from contextlib import closing
        # Existing state may predate normalized enrollment order.
        with closing(shared._db(self.root)) as db,db:
            db.execute("UPDATE accounts SET studies=? WHERE user='one'", ('["orbit:1","lantern:2","lantern:1"]',))
        c,_=self.login()
        self.assertEqual(c.get('/shared/me').json()['studies'],[
            {'key':'orbit:1'},{'key':'lantern:2'},{'key':'lantern:1','next_version':'2'}])
    def client(self):
        return TestClient(self.app, base_url=ORIGIN)
    def login(self, name="one"):
        c = self.client()
        r = c.post("/shared/session",json={"user":name,"key":self.keys[name]},headers={"Origin":ORIGIN})
        self.assertEqual(r.status_code,200,r.text)
        for flag in ("httponly","secure","samesite=strict"): self.assertIn(flag,r.headers["set-cookie"].lower())
        return c, {"Origin":ORIGIN,"X-P2P-CSRF":r.json()["csrf"]}
    def mint_decision(self, c):
        response=c.get("/shared/lantern/1/queue")
        self.assertEqual(response.status_code,200,response.text)
        q=response.json(); row=next(r for r in q["rows"] if not r["blockers"])
        return {"build_id":q["build_id"],"family":row["family"],"row_id":row["row_id"],
                "expected_token":row["expected_token"],"decision":"accept","reason":"Checked synthetic draft."}
    def test_decision_controls_have_exact_explicit_labels(self):
        from lxml import html
        response=self.client().get("/")
        self.assertEqual(response.status_code,200)
        doc=html.fromstring(response.text)
        for target, expected in (("action", "Decision"),("reason", "Review rationale")):
            labels=doc.xpath(f"//label[@for='{target}']")
            self.assertEqual(len(labels),1)
            self.assertEqual(labels[0].text_content().strip(),expected)
            self.assertEqual(len(doc.xpath(f"//*[@id='{target}']")),1)

    def test_anonymous_invalid_credentials_and_legacy_routes(self):
        c=self.client()
        self.assertEqual(c.get("/shared/lantern/1/queue").status_code,401)
        self.assertEqual(c.post("/shared/session",json={"user":"one","key":"wrong"},headers={"Origin":ORIGIN}).status_code,401)
        self.assertEqual(c.get("/api/studies").status_code,404)
    def test_scoping_role_csrf_attribution_and_separate_workspaces(self):
        c,h=self.login(); viewer,vh=self.login("two"); blue,bh=self.login("three")
        self.assertEqual([s["key"] for s in c.get("/shared/me").json()["studies"]],["lantern:1"])
        for path in ["/shared/orbit/1/queue","/shared/lantern/2/export.xlsx"]:
            self.assertEqual(c.get(path).status_code,403)
        p=self.mint_decision(c); path="/shared/lantern/1/decision"
        self.assertEqual(viewer.post(path,json=p,headers=vh).status_code,403)
        for invalid in [{"Origin":ORIGIN},{**h,"Origin":"https://other.test"}]:
            self.assertEqual(c.post(path,json=p,headers=invalid).status_code,403)
        self.assertEqual(c.post(path,json={**p,"reviewer":"three"},headers=h).status_code,400)
        self.assertEqual(c.get("/shared/lantern/1/history").json(),[])
        self.assertEqual(c.post(path,json=p,headers=h).json()["reviewer"],"one")
        self.assertEqual(viewer.get("/shared/lantern/1/history").json()[0]["reviewer"],"one")
        self.assertEqual(blue.get("/shared/lantern/1/history").json(),[])
        self.assertEqual(blue.post(path,json=p,headers=bh).json()["reviewer"],"three")
        self.assertEqual(viewer.get("/shared/lantern/1/export.xlsx").content[:2],b"PK")
    def test_only_exportable_unicode_is_recorded_in_history(self):
        c,h=self.login(); p=self.mint_decision(c)
        for reason in ("\u0001","\uffff","\ud800"):
            r=c.post("/shared/lantern/1/decision",headers={**h,"Content-Type":"application/json"},
                     content=__import__("json").dumps({**p,"reason":reason}))
            self.assertEqual(r.status_code,400)
        self.assertEqual(c.get("/shared/lantern/1/history").json(),[])

    def test_logout_expiry_restart_and_revocation(self):
        c,h=self.login(); value=c.cookies.get("__Host-p2p_session")
        self.assertEqual(c.post("/shared/logout",headers=h).status_code,200)
        c.cookies.set("__Host-p2p_session",value)
        self.assertEqual(c.get("/shared/me").status_code,401)
        c,h=self.login(); self.clock[0]+=shared.SESSION_TTL
        self.assertEqual(c.get("/shared/me").status_code,401)
        c,h=self.login(); c.post("/shared/lantern/1/decision",json=self.mint_decision(c),headers=h)
        self.app=shared.create_shared_app(self.root,ORIGIN)
        new=self.client(); new.cookies.set("__Host-p2p_session",c.cookies.get("__Host-p2p_session"))
        self.assertEqual(new.get("/shared/me").status_code,401)
        new,h=self.login()
        self.assertEqual(len(new.get("/shared/lantern/1/history").json()),1)
        shared.revoke(self.root,"one")
        self.assertEqual(new.get("/shared/me").status_code,401)
        self.assertEqual(new.post("/shared/session",json={"user":"one","key":self.keys["one"]},headers={"Origin":ORIGIN}).status_code,401)
    def test_same_version_parallel_decisions_commit_once(self):
        c,h=self.login(); p=self.mint_decision(c)
        with ThreadPoolExecutor(max_workers=2) as ex:
            results=list(ex.map(lambda _: c.post("/shared/lantern/1/decision",json=p,headers=h).status_code,range(2)))
        self.assertEqual(sorted(results),[200,409])
        self.assertEqual(len(c.get("/shared/lantern/1/history").json()),1)
    def test_secure_host_transport_and_ignored_private_configuration(self):
        with self.assertRaises(ValueError): shared.create_shared_app(self.root,"http://localhost:8443")
        with patch.dict("os.environ",{"P2P_LOCAL_KIT":"/private/nonexistent.zip"}):
            app=shared.create_shared_app(self.root,ORIGIN)
        self.assertEqual(TestClient(app,base_url="http://localhost:8443").get("/").status_code,403)
        self.assertEqual(TestClient(app,base_url="https://other.test").get("/").status_code,403)
        self.assertEqual(self.client().get("/").status_code,200)
        self.assertEqual(self.client().get("/openapi.json").status_code,404)
        with self.assertRaises(ValueError): shared.provision(self.root,"rogue","reviewer","blue",["private-study:1"])

class SharedEvidenceReview(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.state=Path(self.tmp.name)/"state"
        grants={"owner":["lantern:1","lantern:2","orbit:1","lantern-workbook:1"],
                "reader":["lantern:1"],"current":["lantern:2"],"other":["lantern:1","lantern:2"]}
        keys={n:shared.provision(self.state,n,"viewer" if n=="reader" else "reviewer",
                                 "blue" if n=="other" else "red",g) for n,g in grants.items()}
        app=shared.create_shared_app(self.state,ORIGIN)
        self.clients={};self.headers={}
        for n,k in keys.items():
            c=TestClient(app,base_url=ORIGIN); self.clients[n]=c
            self.headers[n]={"Origin":ORIGIN,"X-P2P-CSRF":c.post("/shared/session",
                headers={"Origin":ORIGIN},json={"user":n,"key":k}).json()["csrf"]}

    def test_authenticated_source_trace_and_both_sides_of_compare_and_amend(self):
        owner,reader=self.clients["owner"],self.clients["reader"]
        a="/shared/lantern/1"; b="/shared/lantern/2"
        for user,bad in [(reader,b+"/comparison/lantern/1"),(reader,a+"/comparison/lantern/2")]:
            self.assertEqual(user.get(bad).status_code,403)
        self.assertEqual(owner.get(a+"/comparison/orbit/1").json()["comparison_kind"],"cross_study")
        qa=owner.get(a+"/queue").json(); qb=owner.get(b+"/queue").json()
        self.assertEqual(reader.get(a+"/source",params={"pointer":"/not/a/cited/pointer"}).status_code,404)
        valid=next(p for r in qa["rows"] for p in r["evidence"] if p.startswith("/study"))
        self.assertEqual(reader.get(a+"/source",params={"pointer":valid}).status_code,200)
        pin=qa["source_binding"]["protocol_sha256"]
        trace=reader.get(a+"/cell-trace",params={"protocol_sha256":pin})
        self.assertEqual(trace.status_code,200,trace.text)
        self.assertIs(trace.json()["clinical_signoff"],False)
        self.assertEqual(reader.get(a+"/cell-trace",params={"protocol_sha256":"0"*64}).status_code,409)
        body={"from_build_id":qa["build_id"],"to_build_id":qb["build_id"],"confirm":"carry_draft_decisions"}
        path=a+"/amend/2"
        self.assertEqual(reader.post(path,json=body,headers=self.headers["reader"]).status_code,403)
        self.assertEqual(owner.post(path,json={**body,"to_build_id":"stale"},headers=self.headers["owner"]).status_code,409)
        self.assertEqual(owner.post(b+"/amend/1",json=body,headers=self.headers["owner"]).status_code,400)
        r=owner.post(path,json=body,headers=self.headers["owner"])
        self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()["requested_by"],"owner")

    def test_scoped_crosswalk_attestation_and_draft_download(self):
        c=self.clients["owner"]; h=self.headers["owner"]
        base="/shared/lantern-workbook/1"
        self.assertEqual(self.clients["reader"].get(base+"/crosswalk").status_code,403)
        result=c.get(base+"/crosswalk")
        self.assertEqual(result.status_code,200,result.text)
        v=result.json()
        row=next(r for r in v["rows"] if r["state"]=="evidence_checked" or r.get("review_status")=="evidence_checked")
        p={"build_id":v["build_id"],"review_key":row["review_key"],"reason":"Checked fictional linkage.","confirm":"record_draft_attestation"}
        self.assertEqual(c.post(base+"/crosswalk-review",headers=h,json={**p,"reviewer":"other"}).status_code,400)
        self.assertEqual(c.post(base+"/crosswalk-review",headers=h,json=p).status_code,200)
        reviewed=next(r for r in c.get(base+"/crosswalk").json()["rows"] if r["review_key"]==row["review_key"])
        self.assertEqual(reviewed["local_attestation"]["reviewer"],"owner")
        self.assertEqual(c.get(base+"/sponsor.xlsx",params={"build_id":v["build_id"]}).content[:2],b"PK")

    def test_scoped_persona_qna_and_lineage_no_writes(self):
        viewer=self.clients["reader"]
        base="/shared/lantern/1"
        for route in ("/personas/central-monitor","/questions?q=Visit","/lineage"):
            self.assertEqual(viewer.get("/shared/orbit/1"+route).status_code,403)
            self.assertEqual(viewer.post(base+route,headers=self.headers["reader"]).status_code,405)
        view=viewer.get(base+"/personas/central-monitor")
        self.assertEqual(view.status_code,200,view.text)
        self.assertIs(view.json()["authorization_role"],False)
        self.assertEqual(viewer.get(base+"/personas/central-monitor",params={"expected_view_sha256":"0"*64}).status_code,409)
        q=viewer.get(base+"/questions",params={"q":"What is collected at Intake?"})
        self.assertEqual(q.status_code,200,q.text); self.assertEqual(q.json()["status"],"supported")
        self.assertTrue(q.json()["rows"])
        pin=q.json()["source_sha256"]; build=q.json()["build_sha256"]
        controls={"expected_sha256":pin,"expected_build_sha256":build}
        lineage=viewer.get(base+"/lineage",params=controls)
        self.assertEqual(lineage.status_code,200,lineage.text); self.assertTrue(lineage.json()["edges"])
        stale=viewer.get(base+"/questions",params={"q":"What is collected at Intake?","expected_sha256":"0"*64})
        self.assertEqual(stale.status_code,409)
        self.assertEqual(viewer.get(base+"/history").json(),[])

    def test_v2_only_view_never_computes_v1_comparison(self):
        from protocol2proof.service import StudyCatalog
        base="/shared/lantern/2"
        current=self.clients["current"]; owner=self.clients["owner"]
        with patch.object(StudyCatalog,"compare",side_effect=AssertionError("Attempted unauthorized previous-version read")):
            view=current.get(base+"/view")
            self.assertEqual(view.status_code,200,view.text); self.assertFalse(view.json().get("comparison"))
            self.assertEqual(current.get(base+"/export.xlsx").content[:2],b"PK")
            desk=current.get(base+"/personas/trial-leads").json()
            self.assertTrue(desk["rows"])
            self.assertTrue(all(r["facts"]["amendment_changed"] is None for r in desk["rows"]))
            self.assertEqual(current.get(base+"/lineage").json()["version"],"2.0")
            self.assertEqual(current.get("/shared/lantern/1/source",params={"pointer":"/study"}).status_code,403)
            self.assertEqual(current.get(base+"/comparison/lantern/1").status_code,403)
        self.assertEqual(current.get(base+"/personas/trial-leads?include_amendment=true").status_code,403)
        permitted=owner.get(base+"/personas/trial-leads?include_amendment=true").json()
        self.assertTrue(any(r["facts"]["amendment_changed"] is not None for r in permitted["rows"]))
