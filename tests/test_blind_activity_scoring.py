"""Entirely synthetic evidence, not any protocol, actual prediction or expert judgment."""
import unittest
from protocol2proof.activity_packet import make_packet, review_template
from protocol2proof.blind_activity_scoring import score_bundle, score_provenance_bundle
from protocol2proof.recall_dev import canonical, digest, StudyScope
from test_activity_packet import source, FORMS


def fixture(activity_count=1):
    scope=StudyScope("SYN-100","1.0")
    doc=source()
    design=doc["study"]["versions"][0]["studyDesigns"][0]
    for i in range(2,activity_count+1):
        design["activities"].append(dict(design["activities"][0],id="A"+str(i)))
    packet=make_packet([(scope,doc)],[],FORMS,prior_exposure=["synthetic fixture"])
    key=packet["activities"][0]["key"]
    src=packet["activities"][0]["source_ref"]
    pin=digest(canonical(packet))
    manifest=dict(schema="private-activity-review-manifest/1",packet_sha256=pin,
        source_manifest=packet["source_manifest"],catalogue_sha256=packet["catalogue_sha256"],
        prior_exposure=packet["prior_exposure"],baseline_activity_count=activity_count,amendment_activity_count=0,
        review_status="pending")
    answer=dict(key=key,decision="library_only",library_forms=["L1"],new_form_titles=[])
    pred=dict(schema="blind-activity-prediction/1",packet_sha256=pin,
              prediction_origin="source_only_attested",answers=[dict(answer,key=row["key"]) for row in packet["activities"]])
    def voter(rid):
        base=review_template(packet)
        base.update(reviewer_id=rid,attests_independent_review=True,signed_at="2026-12-01T00:00:00Z",
                    answers=[dict(answer,key=row["key"],rationale="Independent synthetic test reason",
                                  evidence=[row["source_ref"],"library:1"]) for row in packet["activities"]])
        return base
    adj=voter("third")
    adj["schema"]="blind-activity-adjudication/1"
    adj["answers"]=[]
    return dict(packet=packet,manifest=manifest,prediction=pred,reviewer_a=voter("first"),
                reviewer_b=voter("second"),adjudication=adj)


def run(data, *, pins=None):
    raw={name:canonical(val) for name,val in data.items()}
    pins=pins or {name:digest(val) for name,val in raw.items()}
    return score_bundle(raw,pins)


def provenance(d, stages):
    return dict(schema="blind-activity-provenance/1",packet_sha256=digest(canonical(d["packet"])),
                prediction_sha256=digest(canonical(d["prediction"])),profile="no-bc-plus",
                rows=[dict(key=row["key"],tier=tier,rule=rule,decision_sha256=digest(canonical(row)))
                      for (tier,rule),row in zip(stages,d["prediction"]["answers"])])


def audit(d, p, pin=None):
    raw={name:canonical(value) for name,value in d.items()}
    prior={name:digest(data) for name,data in raw.items()}
    sidecar=canonical(p)
    return score_provenance_bundle(raw,prior,sidecar,pin or digest(sidecar))


class BlindActivityScoring(unittest.TestCase):
    def test_complete_agreement_is_not_clinical_signoff(self):
        report=run(fixture())
        self.assertTrue(report["software_gate_passed"])
        self.assertFalse(report["clinical_approval"])
        self.assertFalse(report["reviewer_identity_verified"])
        self.assertEqual(report["cohorts"]["baseline"]["library_links"]["tp"],1)
        self.assertEqual(report["cohorts"]["baseline"]["exact_positive_sets"],1)

    def test_changed_artifact_bytes_rejected_before_parse(self):
        data=fixture()
        pins={name:digest(canonical(val)) for name,val in data.items()}
        data["reviewer_a"]["answers"][0]["rationale"]="Alteration"
        with self.assertRaises(ValueError): run(data,pins=pins)

    def test_shape_scope_and_integrity_fail_closed(self):
        mutations=[
          ("prediction",lambda d:d["answers"].clear()),
          ("prediction",lambda d:d["answers"].append(d["answers"][0].copy())),
          ("prediction",lambda d:d["answers"][0].update(key="unknown")),
          ("prediction",lambda d:d["answers"][0].update(library_forms=["unknown"])),
          ("reviewer_a",lambda d:d["answers"].clear()),
          ("reviewer_a",lambda d:d["answers"][0].update(decision="mismatch")),
          ("reviewer_a",lambda d:d["answers"][0].update(evidence=[])),
          ("reviewer_b",lambda d:d.update(reviewer_id="FIRST")),
          ("adjudication",lambda d:d.update(reviewer_id="first")),
          ("manifest",lambda d:d.update(baseline_activity_count=2)),
          ("prediction",lambda d:d.update(packet_sha256="0"*64)),
        ]
        for name,change in mutations:
            data=fixture();change(data[name])
            with self.subTest(name=name),self.assertRaises(ValueError):run(data)

    def test_unadjudicated_disagreement_blocks_but_reports_why(self):
        d=fixture(); other=d["reviewer_b"]["answers"][0]
        other.update(decision="no_crf",library_forms=[], evidence=other["evidence"][:1])
        report=run(d)
        c=report["cohorts"]["baseline"]
        self.assertFalse(report["software_gate_passed"])
        self.assertEqual(c["rater_disagreements"],1)
        self.assertEqual(c["missing_adjudications"],1)
        self.assertIsNone(c["library_links"])

    def test_cited_adjudication_preserves_true_negative_and_disagreement(self):
        d=fixture(); other=d["reviewer_b"]["answers"][0]
        other.update(decision="no_crf",library_forms=[], evidence=other["evidence"][:1])
        d["adjudication"]["answers"]=[other.copy()]
        r=run(d)["cohorts"]["baseline"]
        self.assertEqual((r["rater_disagreements"],r["adjudicated"],r["explicit_negatives"]),(1,1,1))
        self.assertEqual((r["library_links"]["tp"],r["library_links"]["fp"]),(0,1))
        d["adjudication"]["answers"][0]["rationale"]="."
        with self.assertRaises(ValueError):run(d)

    def test_undetermined_is_not_negative(self):
        d=fixture()
        for name in ("reviewer_a","reviewer_b"):
            row=d[name]["answers"][0]
            row.update(decision="undetermined",library_forms=[],evidence=row["evidence"][:1])
        d["adjudication"]["answers"]=[d["reviewer_a"]["answers"][0].copy()]
        c=run(d)["cohorts"]["baseline"]
        self.assertEqual(c["undetermined"],1)
        self.assertEqual(c["explicit_negatives"],0)
        self.assertEqual(c["predictions_on_undetermined"],1)
        self.assertEqual(c["library_links"]["fp"],0)

    def test_exact_role_sets_do_not_credit_wrong_role_or_reuse_novel_title(self):
        d=fixture()
        for name in ("reviewer_a","reviewer_b"):
            d[name]["answers"][0].update(decision="mixed",new_form_titles=["L1"])
        c=run(d)["cohorts"]["baseline"]
        self.assertEqual(c["library_links"]["tp"],1)
        self.assertEqual(c["new_links"]["fn"],1)
        self.assertEqual(c["exact_positive_sets"],0)
        d["prediction"]["answers"][0].update(decision="mixed",new_form_titles=["L1","l1"])
        with self.assertRaises(ValueError):run(d)

    def test_no_third_attestation_needed_when_no_cases_are_adjudicated(self):
        d=fixture()
        d["adjudication"].update(reviewer_id=None,signed_at=None,attests_independent_review=False)
        self.assertTrue(run(d)["software_gate_passed"])
        other=d["reviewer_b"]["answers"][0]
        other.update(decision="no_crf",library_forms=[],evidence=other["evidence"][:1])
        self.assertFalse(run(d)["software_gate_passed"])
        d["adjudication"]["answers"]=[other.copy()]
        with self.assertRaises(ValueError):run(d)

    def test_unnamed_new_has_category_credit_but_no_exact_title(self):
        d=fixture()
        d["prediction"]["answers"][0].update(decision="new_only",library_forms=[])
        for name in ("reviewer_a","reviewer_b"):
            row=d[name]["answers"][0]
            row.update(decision="new_only",library_forms=[],new_form_titles=["Specific unnamed-draft role"],
                       evidence=row["evidence"][:1])
        report=run(d)
        c=report["cohorts"]["baseline"]
        self.assertEqual(c["new_category"]["tp"],1)
        self.assertEqual(c["unnamed_new_predictions"],1)
        self.assertEqual(c["new_links"]["fn"],1)
        self.assertEqual(c["new_links"]["tp"],0)
        self.assertEqual(c["exact_positive_sets"],0)
        d["reviewer_a"]["answers"][0]["new_form_titles"]=[]
        with self.assertRaises(ValueError):run(d)

    def test_equal_pinned_input_reproduces_aggregate_not_labels(self):
        d=fixture(); a=run(d); b=run(d)
        self.assertEqual(a,b)
        payload=canonical(a)
        self.assertNotIn(b'Independent synthetic test reason',payload)
        self.assertNotIn(b'"L1"',payload)
        key=d["packet"]["activities"][0]["key"]
        self.assertNotIn(key.encode(),payload)
        d["reviewer_b"]["packet_sha256"]="d"*64
        with self.assertRaises(ValueError):run(d)

    def test_unnamed_new_on_undetermined_gold_is_a_nomination(self):
        d=fixture()
        d["prediction"]["answers"][0].update(decision="new_only",library_forms=[])
        for name in ("reviewer_a","reviewer_b"):
            row=d[name]["answers"][0]
            row.update(decision="undetermined",library_forms=[],evidence=row["evidence"][:1])
        d["adjudication"]["answers"]=[d["reviewer_a"]["answers"][0].copy()]
        c=run(d)["cohorts"]["baseline"]
        self.assertEqual(c["predictions_on_undetermined"],1)
        self.assertEqual(c["negative_calls_on_undetermined"],0)
        d["prediction"]["answers"][0]["decision"]="no_crf"
        c=run(d)["cohorts"]["baseline"]
        self.assertEqual(c["predictions_on_undetermined"],0)
        self.assertEqual(c["negative_calls_on_undetermined"],1)

    def test_wrong_cited_demotes_cited_even_with_right_name(self):
        d=fixture(2)
        d["prediction"]["answers"][0].update(decision="new_only",library_forms=[])
        p=provenance(d,[("CITED","cited_new"),("NAME","name_contains")])
        scored=audit(d,p)
        c=scored["cohorts"]["baseline"]["tier_audit"]
        self.assertEqual(c["activities"],2)
        self.assertEqual(c["tiers"]["CITED"]["wrong_recommendations"],1)
        self.assertEqual(c["tiers"]["NAME"]["exact_correct"],1)
        self.assertEqual(scored["provenance_gate"]["mandatory_demotion_rules"],
                         [{"rule":"cited_new","tier":"CITED","wrong_recommendations":1,"frozen_rows":1}])
        self.assertFalse(scored["provenance_gate"]["promotion_eligible"])
        self.assertEqual(scored["artifact_sha256"]["prediction"],p["prediction_sha256"])
        self.assertNotIn(d["packet"]["activities"][0]["key"].encode(),canonical(scored))

    def test_wrong_name_demotes_and_partial_class_does_not_pass(self):
        d=fixture(2)
        d["prediction"]["answers"][0].update(decision="no_crf",library_forms=[])
        for name in ("reviewer_a","reviewer_b"):
            d[name]["answers"][1].update(decision="mixed",new_form_titles=["Targeted companion form"])
        p=provenance(d,[("NAME","name_contains"),("CLASS","class_procedure")])
        report=audit(d,p)
        self.assertEqual(report["cohorts"]["baseline"]["tier_audit"]["tiers"]["CLASS"]["partial_positive"],1)
        self.assertEqual(report["provenance_gate"]["mandatory_demotion_rules"][0]["rule"],"name_contains")
        self.assertFalse(report["provenance_gate"]["promotion_eligible"])

    def test_good_cited_and_pending_counts_never_pass_promotional_gate(self):
        d=fixture(2)
        d["prediction"]["answers"][1].update(decision="undetermined",library_forms=[])
        d["reviewer_a"]["answers"][1].update(decision="undetermined",library_forms=[],
            evidence=d["reviewer_a"]["answers"][1]["evidence"][:1])
        p=provenance(d,[("CITED","cited_section"),("PENDING","pending_tie")])
        report=audit(d,p)
        c=report["cohorts"]["baseline"]["tier_audit"]
        self.assertEqual(c["tiers"]["PENDING"]["review_pending"],1)
        self.assertEqual(c["tiers"]["PENDING"]["prediction_unsure"],1)
        self.assertEqual(c["tiers"]["CITED"]["exact_correct"],None)
        self.assertFalse(report["provenance_gate"]["promotion_eligible"])

    def test_sidecar_schema_and_independent_locks_fail_closed(self):
        d=fixture()
        p=provenance(d,[("NAME","name_contains")])
        exact=digest(canonical(p))
        report=audit(d,p)
        self.assertTrue(report["provenance_gate"]["promotion_eligible"])
        self.assertFalse(report["clinical_approval"])
        for change in (
            lambda a:a["rows"].clear(),
            lambda a:a["rows"].append(dict(a["rows"][0])),
            lambda a:a["rows"][0].update(key="unknown"),
            lambda a:a["rows"][0].update(rule="user free text"),
            lambda a:a["rows"][0].update(tier="CLASS"),
            lambda a:a["rows"][0].update(decision_sha256="1"*64),
            lambda a:a.update(packet_sha256="0"*64),
            lambda a:a.update(prediction_sha256="0"*64),
        ):
            invalid=provenance(d,[("NAME","name_contains")]);change(invalid)
            with self.assertRaises(ValueError):audit(d,invalid)
        good_elsewhere=provenance(d,[("CITED","cited_name")])
        with self.assertRaises(ValueError):audit(d,good_elsewhere,exact)

    def test_no_bc_auto_preserves_class_tier_for_shadow_abstention(self):
        d=fixture()
        d["prediction"]["answers"][0].update(decision="undetermined",library_forms=[])
        p=provenance(d,[("CLASS","class_intervention")])
        with self.assertRaises(ValueError): audit(d,p)
        p["profile"]="no-bc-auto"
        report=audit(d,p)
        bucket=report["cohorts"]["baseline"]["tier_audit"]["tiers"]["CLASS"]
        self.assertEqual((bucket["frozen_rows"],bucket["prediction_unsure"],bucket["missed_by_abstention"]),(1,1,1))
        self.assertFalse(report["provenance_gate"]["promotion_eligible"])
        with self.assertRaises(ValueError): audit(d,dict(p,rows=[]))
        d["prediction"]["answers"][0].update(decision="library_only",library_forms=["L1"])
        emitted=provenance(d,[("CLASS","class_intervention")])
        self.assertTrue(audit(d,emitted)["provenance_gate"]["promotion_eligible"])
        emitted["profile"]="no-bc-auto"
        with self.assertRaises(ValueError): audit(d,emitted)

    def test_sidecar_cannot_reuse_old_decision_when_prediction_changes(self):
        d=fixture(); p=provenance(d,[("NAME","name_contains")])
        d["prediction"]["answers"][0].update(decision="new_only",library_forms=[],new_form_titles=["Novel survival measure"])
        p["prediction_sha256"]=digest(canonical(d["prediction"]))
        with self.assertRaises(ValueError): audit(d,p)

    def test_no_override_of_consensus_or_apparent_placeholder(self):
        d=fixture();d["adjudication"]["answers"]=[d["reviewer_a"]["answers"][0].copy()]
        with self.assertRaises(ValueError):run(d)
        d=fixture();d["reviewer_a"]["answers"][0]["rationale"]="TBD"
        with self.assertRaises(ValueError):run(d)
