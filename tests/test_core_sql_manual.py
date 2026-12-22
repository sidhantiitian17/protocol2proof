import unittest
from unittest.mock import patch
from hashlib import sha256
from pathlib import Path
from protocol2proof.synthetic_sql_compare import compare,target


class ManualProof(unittest.TestCase):
    def test_missing_result_different_domain_and_new_ta_finding(self):
        def endpoint(items):
            return dict(report_errors={},verdict='FAIL' if items else 'INCOMPLETE',coverage='INCOMPLETE',
                        findings=[dict(rule=r,domain=d,issue_records=n) for r,d,n in items])
        a=endpoint([('CORE-100','TE',1)])
        self.assertEqual(compare(a,a)['mutation_control'],'INCONCLUSIVE')
        self.assertEqual(compare(a,endpoint([('CORE-101','TV',1)]))['mutation_control'],'INCONCLUSIVE')
        b=endpoint([('CORE-100','TE',1),('CORE-000173','TA',1)])
        self.assertEqual(compare(a,b,'PASSED','FINDING')['mutation_control'],'PREDECLARED_TA_RULE_DETECTED')
        self.assertEqual(compare(a,b)['mutation_control'],'INCONCLUSIVE')
        self.assertEqual(compare(a,b)['baseline_coverage'],'INCOMPLETE')
        b['report_errors']={'DATASET_INVENTORY_MISMATCH':1}
        self.assertEqual(compare(a,b)['mutation_control'],'INCONCLUSIVE')

    def test_no_shared_db_or_writable_host_mount(self):
        s=(Path(__file__).parents[1]/'tools/core-sql-manual.sh').read_text()
        for pin in ('--network none','--pull never','--user 65534:65534','--read-only',
                    '--cap-drop ALL','no-new-privileges','--require-hashes','--no-index','--entrypoint /usr/bin/env',
                    '4a734105540a83f1df80d061df5049bd4b6bda4d','--mount','readonly','-mem'):
            self.assertIn(pin,s)
        for forbidden in ('--privileged','--network host','docker.sock','docker push','sudo','--env-file'):
            self.assertNotIn(forbidden,s)

    def test_rule_roster_and_target_status_are_both_required(self):
        ids=[f"CORE-{n:06}" for n in range(562)]
        raw={"results_data":[{"id":r,"results":[dict(dataset="ta.xpt",executionStatus="success",errors=[])]} for r in ids]}
        self.assertEqual(target(raw),"NOT_ESTABLISHED")  # wrong roster despite plausible rule count
        with patch("protocol2proof.synthetic_sql_compare.ROSTER_SHA",sha256(("\n".join(ids)+"\n").encode()).hexdigest()):
            self.assertEqual(target(raw),"PASSED")
            row=raw["results_data"][173]["results"][0]
            row["errors"]=[{"x":"synthetic"}]
            self.assertEqual(target(raw),"FINDING")
            row["executionStatus"]="skipped"
            self.assertEqual(target(raw),"NOT_ESTABLISHED")
            raw["results_data"].pop()
            self.assertEqual(target(raw),"NOT_ESTABLISHED")

    def test_receipts_and_single_xpt_delta_required(self):
        import tempfile,json
        from unittest.mock import patch
        from types import ModuleType
        import sys
        from protocol2proof.synthetic_sql_compare import verify_inputs
        from protocol2proof.synthetic_sql_proof import fixture_archive
        from protocol2proof import __name__ as pkg
        module=ModuleType(pkg+'.xpt_bridge')
        def convert(raw):
            files={n+'.xpt':b'non-TA unchanged' for n in ('ta','te','ti','ts','tv')}
            files['ta.xpt']=sha256(raw).digest()
            return files,{'src':sha256(raw).hexdigest()}
        module.convert_archive=convert
        with tempfile.TemporaryDirectory() as t, patch.dict(sys.modules,{module.__name__:module}):
            root=Path(t)
            for case in ('baseline','mutation'):
                d=root/case
                (d/'xpt').mkdir(parents=True)
                raw=fixture_archive(case); (d/'dataset-json.zip').write_bytes(raw)
                files,manifest=convert(raw)
                (d/'manifest.json').write_text(json.dumps(manifest))
                for n,v in files.items(): (d/'xpt'/n).write_bytes(v)
            self.assertEqual(set(verify_inputs(root)),{'baseline','mutation'})
            (root/'mutation'/'xpt'/'te.xpt').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'XPT contents'):
                verify_inputs(root)
            (root/'mutation'/'manifest.json').write_text('{}')
            with self.assertRaisesRegex(ValueError,'receipt'):
                verify_inputs(root)

    def test_failed_or_missing_report_does_not_drop_completed_case(self):
        from contextlib import redirect_stdout
        from io import StringIO
        import json
        import tempfile
        from protocol2proof.synthetic_sql_compare import main
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for failed in ("baseline","mutation"):
                valid=next(c for c in ("baseline","mutation") if c!=failed)
                for name in (failed,valid):
                    out=root/name
                    (out/"report").mkdir(parents=True,exist_ok=True)
                    (out/"report"/"core.json").unlink(missing_ok=True)
                    (out/"engine.status").write_text("completed")
                (root/valid/"report"/"core.json").write_text("{}")
                for process_state,category in (("engine_process_failed","engine_process_failed"),
                                                ("completed","report_missing")):
                    (root/failed/"engine.status").write_text(process_state)
                    log=StringIO()
                    with patch("protocol2proof.synthetic_sql_compare.verify_case",return_value={"ta.xpt":"fake"}),redirect_stdout(log):
                        self.assertEqual(main(root),3)
                    lines=[json.loads(s) for s in log.getvalue().splitlines()]
                    cases={r["case"]:r for r in lines if "case" in r}
                    self.assertEqual(len(lines),3)
                    self.assertEqual(cases[failed]["reason"],category)
                    self.assertIsNone(cases[failed]["summary"])
                    self.assertIsNotNone(cases[valid]["summary"])
                    self.assertEqual(lines[-1]["mutation_control"],"INCONCLUSIVE")
