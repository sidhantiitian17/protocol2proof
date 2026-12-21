"""Read-only engineering surface: exact study pin and loopback-only transient bytes."""
from hashlib import sha256
import unittest
from fastapi.testclient import TestClient
from protocol2proof.api import create_app

O="http://127.0.0.1:8765"
N="/api/local/narrative"
D="/api/local/dmp-report"

class LocalEngineering(unittest.TestCase):
    def setUp(self):
        self.app=create_app()
        self.c=TestClient(self.app,base_url=O,client=("127.0.0.1",54221))

    def test_real_text_bytes_produce_unreviewed_source_bound_candidates(self):
        b=b"The site must document sample collection."
        r=self.c.post(N,headers={"Origin":O,"Content-Type":"text/plain"},content=b)
        self.assertEqual(r.status_code,200,r.text)
        self.assertFalse(r.json()["approved_for_export"])
        self.assertEqual(r.json()["source_sha256"],sha256(b).hexdigest())
        self.assertIn("no-store",r.headers["cache-control"])
        self.assertEqual(r.json()["counts"]["candidate"],1)

    def test_no_foreign_or_missing_origin_remote_peer_encoded_body_or_multipart(self):
        for origin in (None,"https://127.0.0.1:8765","http://localhost:8765","null"):
            h={"Content-Type":"text/plain"}
            if origin: h["Origin"]=origin
            self.assertEqual(self.c.post(N,headers=h,content=b"test").status_code,403)
        remote=TestClient(self.app,base_url=O,client=("203.0.113.1",4444))
        self.assertEqual(remote.post(N,headers={"Origin":O,"Content-Type":"text/plain"},content=b"x").status_code,403)
        for h in ({"Content-Type":"multipart/form-data"},{"Content-Type":"text/plain","Content-Encoding":"gzip"}):
            self.assertEqual(self.c.post(N,headers={"Origin":O,**h},content=b"invalid").status_code,415)

    def test_declared_and_streamed_limit_before_parser_and_dmp_stale_scope(self):
        h={"Origin":O,"Content-Type":"text/plain"}
        self.assertEqual(self.c.post(N,headers={**h,"Content-Length":"99999999"},content=b"x").status_code,413)
        self.assertEqual(self.c.post(N,headers=h,content=iter([b"x"*(1<<20)]*9)).status_code,413)
        self.assertEqual(self.c.get(D,params={"study":"lantern","version":"1","build_id":"a"*64}).status_code,400)
        self.assertEqual(self.c.get(D,params={"study":"lantern-workbook","version":"1","build_id":"a"*64}).status_code,409)

    def test_no_review_dmp_is_never_positive(self):
        scope={"study":"lantern-workbook","version":"1"}
        pin=self.c.get("/api/crosswalk",params=scope).json()["build_id"]
        r=self.c.get(D,params={**scope,"build_id":pin})
        self.assertEqual(r.status_code,200,r.text)
        j=r.json()
        self.assertFalse(j["clinical_signoff"])
        self.assertEqual([v["status"] for v in j["results"]],["not_evaluable"]*5)
        self.assertEqual(j["reports"],[])

    def test_five_perspectives_question_and_lineage_are_current_source_only(self):
        c=self.c; scope={"study":"lantern","version":"1"}
        pin=c.get("/api/study",params=scope).json()["source_binding"]["protocol_sha256"]
        sc={**scope,"source_sha256":pin}
        for persona in ["clinical-data-manager","clinical-medical-experts","central-monitor","statistician","trial-leads"]:
            p=c.get("/api/local/persona",params={**sc,"persona":persona})
            self.assertEqual(p.status_code,200,p.text)
            self.assertFalse(p.json()["authorization_role"]); self.assertTrue(p.json()["rows"])
        q=dict(headers={"Origin":O,"Content-Type":"text/plain"},content=b"What is collected at Intake?")
        a=c.post("/api/local/question",params=sc,**q)
        self.assertEqual(a.json()["status"],"supported");self.assertTrue(a.json()["rows"][0]["citations"])
        g=c.get("/api/local/lineage",params={**sc,"build_sha256":a.json()["build_sha256"]}).json()
        self.assertTrue(g["edges"]);self.assertEqual(g["build_sha256"],a.json()["build_sha256"])
        self.assertEqual(c.get("/api/local/lineage",params={**sc,"build_sha256":"0"*64}).status_code,409)
        self.assertEqual(c.post("/api/local/question",params={**sc,"source_sha256":"0"*64},**q).status_code,409)
        a=c.post("/api/local/question",params=sc,headers=q["headers"],content=b"Make up a clinical cutoff")
        self.assertEqual(a.json()["status"],"unsupported");self.assertEqual(a.json()["rows"],[])

    def test_shared_service_has_no_local_routes(self):
        import tempfile
        from pathlib import Path
        from protocol2proof.shared_workbench import provision,create_shared_app
        with tempfile.TemporaryDirectory() as d:
            s=Path(d)/"state"
            provision(s,"user","viewer","workspace",["lantern:1"])
            routes={r.path for r in create_shared_app(s,"https://localhost:8443").routes}
            self.assertFalse(any(p.startswith("/api/local/") for p in routes))

    def test_narrative_preview_bound_spans_only_local_ephemeral(self):
        from protocol2proof.narrative import intake
        import json
        raw=b"Study ID: SYNTH-ASH\n\nVersion: 1.0\n\nThe site must record demo score at Intake."
        reading=intake(raw,"txt")
        def span(index,value):
            row=reading["units"][index]; start=row["quote"].index(value)
            return dict(unit_id=row["id"],locator=row["locator"],quote_sha256=row["quote_sha256"],start=start,end=start+len(value),text=value)
        plan=dict(schema="protocol2proof.narrative-mapping.v1",source_sha256=reading["source_sha256"],
                  study_id=span(0,"SYNTH-ASH"),version=span(1,"1.0"),
                  items=[dict(activity=span(-1,"record demo score"),concept=span(-1,"demo score"),visit=span(-1,"Intake"))])
        def post(p,headers):
            part=json.dumps(p).encode()
            return self.c.post(N+"-preview",headers=headers,content=len(part).to_bytes(4,"big")+part+raw)
        headers={"Origin":O,"Content-Type":"application/vnd.p2p.narrative-preview"}
        r=post(plan,headers);self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["status"],"compiled_pending_review")
        self.assertFalse(r.json()["clinical_approval"]);self.assertEqual(len(r.json()["source_links"]),1)
        self.assertNotIn("SYNTH-ASH",self.c.get("/api/studies").text)
        plan["source_sha256"]="0"*64
        self.assertEqual(post(plan,headers).status_code,400)
        self.assertEqual(post(plan,{**headers,"Origin":"https://other.test"}).status_code,403)
        self.assertEqual(self.c.post(N+"-preview",headers=headers,content=b"\xff"*4).status_code,400)

    def test_local_fixture_deliveries_are_verified_zip_downloads_not_shared_routes(self):
        import io
        import zipfile
        for kind in ("sponsor","define"):
            path="/api/demo/sponsor-delivery/"+kind
            r=self.c.get(path)
            self.assertEqual(r.status_code,200,r.text[:80])
            self.assertEqual(r.headers["Content-Type"],"application/zip")
            self.assertEqual(r.headers["X-Artifact-SHA256"],sha256(r.content).hexdigest())
            self.assertIn(f"synthetic-{kind}-demo.zip",r.headers["Content-Disposition"])
            with zipfile.ZipFile(io.BytesIO(r.content)) as z:self.assertIsNone(z.testzip())
            self.assertEqual(self.c.get(path+"?study=another").status_code,400)
        from protocol2proof.shared_workbench import create_shared_app,provision
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            s=Path(d)/"state";provision(s,"user","viewer","workspace",["lantern:1"])
            paths={r.path for r in create_shared_app(s,"https://localhost:8443").routes}
            self.assertFalse(any("sponsor-delivery" in p for p in paths))
