"""Local draft review only. Reviewer names are labels, never authenticated identities.

The SQLite database stores decisions and hashes, not protocols or clinical records.
Use :memory: for ephemeral sessions or a private local file for restart persistence.
"""
from contextlib import contextmanager
import hashlib
import json
import sqlite3
from threading import RLock

from .review import FAMILIES, approval_record, dependencies_for, verify


PERSONA = {"ecrf": "forms", "cdash": "standards", "collation": "forms", "dta": "vendors",
           "edit_checks": "data-management", "dmp": "data-management", "reports": "data-management",
           "sdtm": "standards"}


class WorkflowError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _hash(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _envelope(build):
    return {"ledger": build.get("ledger", build.get("study", {})),
            "artifacts": {k:build["artifacts"].get(k, []) for k in sorted(FAMILIES)},
            "library": build.get("library", {}), "dependencies": build.get("dependencies", {}),
            "source_binding":build.get("source_binding",{}), "raw_evidence_issues":build.get("raw_evidence_issues",[])}


def _projection_inputs(env, family, row):
    """Bind the exact source rows consumed by aggregate form/report/SDTM drafts."""
    refs = set(row.get("obligation_ids", []))
    source_family, matches = None, []
    if family == "collation":
        source_family = "ecrf"
        matches = [r for r in env["artifacts"][source_family] if r.get("form_oid") == row.get("form_oid")]
    elif family == "reports":
        source_family = "dmp"
        matches = [r for r in env["artifacts"][source_family]
                   if r.get("report_id") == row.get("report_id") and r.get("report_link_status") == "matched"]
    elif family == "sdtm":
        source_family = "cdash"
        wanted = set(row.get("source_row_ids", []))
        matches = [r for r in env["artifacts"][source_family] if r.get("id") in wanted]
    if source_family in {"ecrf","dmp"} and refs != {oid for r in matches for oid in r.get("obligation_ids", [])}:
        raise ValueError("Incomplete aggregation inputs")
    return {r["id"]: {"row":r, "dependencies":dependencies_for(env, source_family, r)} for r in matches}


def _assess(env, env_hash):
    issues = verify(env["ledger"], env["artifacts"], env["library"])["issues"] + env["raw_evidence_issues"]
    rows = {}
    for family, items in env["artifacts"].items():
        for r in items:
            rid = r.get("id")
            if not rid or (family,rid) in rows:
                raise WorkflowError("AMBIGUOUS_IDENTITY")
            blockers = {i["code"] for i in issues if
                        (i["family"] == family and i["row_id"] == rid) or
                        (i["obligation_id"] in r.get("obligation_ids", []) and i["family"] in (None, family))}
            source_binding=env.get("source_binding",{})
            blockers.update(source_binding.get("blockers", []))
            if r.get("review_state") != "pending":
                blockers.add("NOT_A_GENERATED_DRAFT")
            contributors=[]
            try:
                deps = dependencies_for(env, family, r)
                deps["projection_inputs"] = _projection_inputs(env, family, r)
                upstream={"collation":"ecrf","reports":"dmp","sdtm":"cdash"}.get(family)
                contributors=[(upstream,rid) for rid in deps["projection_inputs"]]
                approval_record(r, "validation", "draft eligibility only", deps)
            except ValueError:
                blockers.add("UNRESOLVED_OR_MISSING_DEPENDENCY")
                deps = {"inputs": env_hash}  # a rejected unknown cannot carry on uncertainty
            # Private packets retain byte-level identity. For pure synthetic USDM
            # demos, unchanged obligations may still carry across versioned builds.
            if source_binding.get("protocol_hash_basis")=="original_bytes":
                deps["private_source_binding"]=source_binding
            binding = _hash({"study_id": env["ledger"].get("study_id"), "family": family, "row":r,
                             "dependencies":deps, "blockers":sorted(blockers)})
            rows[family,rid] = {"family":family, "row_id":rid, "persona":PERSONA[family],
                              "classification":r.get("classification"), "evidence":r.get("evidence",[]),
                              "blockers":sorted(blockers), "binding":binding, "preview":r, "contributors":contributors}
    return rows


class ReviewStore:
    def __init__(self, path=":memory:"):
        self._lock = RLock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("""CREATE TABLE IF NOT EXISTS draft_decisions (
            seq INTEGER PRIMARY KEY, build_id TEXT NOT NULL, family TEXT NOT NULL, row_id TEXT NOT NULL,
            reviewer TEXT NOT NULL, reason TEXT NOT NULL, decision TEXT NOT NULL, classification TEXT,
            binding TEXT NOT NULL, carried_from TEXT, UNIQUE(build_id,family,row_id,binding,carried_from))""")

        self._db.execute("""CREATE TABLE IF NOT EXISTS crosswalk_attestations (
            build_id TEXT NOT NULL, review_key TEXT NOT NULL, reviewer TEXT NOT NULL, reason TEXT NOT NULL,
            PRIMARY KEY(build_id,review_key))""")

    def crosswalk_view(self, assessed):
        with self._lock:
            events = {r["review_key"]:dict(r) for r in self._db.execute(
                "SELECT * FROM crosswalk_attestations WHERE build_id=?", (assessed["build_id"],))}
        return {**assessed, "rows":[{**r, "local_attestation":events.get(r["review_key"]),
                "review_status":"sme_accepted_local_attestation" if r["review_key"] in events else r["state"]}
                for r in assessed["rows"]], "authenticated":False, "draft_only":True}

    def attest_crosswalk(self, assessed, *, build_id,review_key,reviewer,reason,attest):
        if not all(isinstance(v,str) and 0<len(v.strip())<=2048 for v in (build_id,review_key,reviewer,reason)) or attest is not True:
            raise WorkflowError("EXPLICIT_ATTRIBUTED_ATTESTATION_REQUIRED")
        if build_id!=assessed["build_id"]: raise WorkflowError("STALE_BUILD")
        row=next((r for r in assessed["rows"] if r["review_key"]==review_key),None)
        from .sponsor_usage import reviewable
        if not row or not reviewable(row) or assessed.get("blockers"):
            raise WorkflowError("BLOCKED_EVIDENCE")
        with self._transaction():
            try:
                self._db.execute("INSERT INTO crosswalk_attestations VALUES(?,?,?,?)",
                                 (build_id,review_key,reviewer.strip(),reason.strip()))
            except sqlite3.IntegrityError as exc:
                raise WorkflowError("DUPLICATE_DECISION") from exc
        return {"review_status":"sme_accepted_local_attestation","authenticated":False,"draft_only":True,
                "review_key":review_key,"build_id":build_id}

    def close(self):
        with self._lock:
            self._db.close()

    def _latest(self, bid):
        rows = self._db.execute("SELECT * FROM draft_decisions WHERE build_id=? ORDER BY seq", (bid,))
        return {(r["family"],r["row_id"]):dict(r) for r in rows}

    def _stale_marker(self, current):
        """A later review upstream breaks inherited consent, even after another carry.

        Sequence numbers are database-wide. Every valid source event predates
        its carry, so following an intact chain strictly decreases the sequence.
        Caller holds the store lock or a decision transaction.
        """
        while current and current["carried_from"]:
            source = self._db.execute(
                "SELECT seq, carried_from, family, row_id FROM draft_decisions "
                "WHERE build_id=? AND family=? AND row_id=? ORDER BY seq DESC LIMIT 1",
                (current["carried_from"], current["family"], current["row_id"]),
            ).fetchone()
            if source is None:
                return "missing-source"
            if source["seq"] >= current["seq"]:
                return source["seq"]
            current = source
        return None

    def _carried_projection_stale(self,data,event):
        # A later decision on an input in a previous build invalidates its inherited aggregate.
        while event and event["carried_from"]:
            latest=self._latest(event["carried_from"])
            prior=latest.get((data["family"],data["row_id"]))
            if not prior or prior["seq"]>=event["seq"]: return True
            for key in data["contributors"]:
                upstream=latest.get(key)
                if upstream and (upstream["seq"]>prior["seq"] or
                                 upstream["decision"]!="accept" or self._stale_marker(upstream) is not None):
                    return True
            event=prior
        return False

    def _effective(self, data, latest):
        """Evaluate recorded decisions and required contributor review in the same DB snapshot."""
        key=data["family"],data["row_id"]
        current=latest.get(key)
        stale=self._stale_marker(current)
        blockers=set(data["blockers"])
        changes=[]
        latest_seq=0
        for contributor in data["contributors"]:
            event=latest.get(contributor)
            if not event: continue
            marker=self._stale_marker(event)
            changes.append((contributor,event["seq"],marker))
            latest_seq=max(latest_seq,event["seq"])
            if marker is not None: blockers.add("UPSTREAM_REVIEW_STALE")
            elif event["decision"]=="reject": blockers.add("UPSTREAM_REVIEW_REJECTED")
            elif event["decision"]=="reclassify": blockers.add("UPSTREAM_REVIEW_RECLASSIFIED")
        if current and current["decision"]!="reject" and data["contributors"] and self._carried_projection_stale(data,current):
            stale=("UPSTREAM_REVIEW_CHANGED","carried-build")
        observed={**data,"blockers":sorted(blockers)}
        if current and current["decision"]!="reject" and changes and (
                latest_seq>current["seq"] or blockers!=set(data["blockers"])):
            stale=("UPSTREAM_REVIEW_CHANGED",sorted(changes))
        display=self._display(observed,current,stale)
        if changes:
            display["expected_token"]=_hash([display["expected_token"],sorted(changes)])
        if isinstance(stale,tuple): display["stale_reason"]=stale[0]
        return display

    @staticmethod
    def _display(data, current=None, stale_marker=None):
        d = {k:v for k,v in data.items() if k != "binding"}
        status = {"accept":"accepted", "reject":"rejected", "reclassify":"reclassified"}
        token_input = [data["binding"], current["seq"] if current else 0]
        if stale_marker is not None:
            token_input.append(stale_marker)
        d.update(expected_token=_hash(token_input),
                 state=status[current["decision"]] if current else "pending", record=current)
        if stale_marker is not None:
            d.update(state="stale",stale_reason="SOURCE_REVIEW_CHANGED")
        return d

    def queue(self, build, persona=None):
        env = _envelope(build)
        bid = _hash(env)
        with self._lock:
            current = self._latest(bid)
            rows=[self._effective(r,current) for r in _assess(env,bid).values()]
        return {"build_id": bid, "draft_only": True, "source_binding":env["source_binding"], "personas": sorted({r["persona"] for r in rows}),
                "rows": [r for r in rows if persona is None or r["persona"] == persona]}

    @contextmanager
    def _transaction(self):
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self._db.rollback()
                raise
            else:
                self._db.commit()

    def _insert(self, bid, data, reviewer, reason, decision, classification, carried_from=None):
        columns = "build_id,family,row_id,reviewer,reason,decision,classification,binding,carried_from"
        seq = self._db.execute(f"INSERT INTO draft_decisions ({columns}) VALUES (?,?,?,?,?,?,?,?,?)",
            (bid,data["family"],data["row_id"],reviewer,reason,decision,classification,
             data["binding"],carried_from)).lastrowid
        return dict(self._db.execute("SELECT * FROM draft_decisions WHERE seq=?", (seq,)).fetchone())

    def decide(self, build, *, build_id, family, row_id, expected_token, reviewer, reason,
               decision, classification=None):
        """Save a human-labelled design decision. Optimistic token is single use per row."""
        for value, err in ((reviewer,"REVIEWER_REQUIRED"),(reason,"REASON_REQUIRED")):
            if not isinstance(value,str) or not value.strip():
                raise WorkflowError(err)
        if decision not in ("accept", "reject", "reclassify"):
            raise WorkflowError("UNKNOWN_DECISION")
        if (decision == "reclassify" and classification not in ("New","Modified","Reused")
                or decision != "reclassify" and classification is not None):
            raise WorkflowError("INVALID_CLASSIFICATION")
        env = _envelope(build)
        if _hash(env) != build_id:
            raise WorkflowError("STALE_BUILD")
        key = (family, row_id)
        row = _assess(env, build_id).get(key)
        if not row:
            raise WorkflowError("UNKNOWN_ROW")
        if decision != "reject" and row["blockers"]:
            raise WorkflowError("BLOCKED_EVIDENCE")
        if decision == "reclassify" and classification == "Reused" and row["classification"] != "Reused":
            raise WorkflowError("UNSUPPORTED_REUSE")
        with self._transaction():
            latest=self._latest(build_id)
            current=latest.get(key)
            effective=self._effective(row,latest)
            if expected_token != effective["expected_token"]:
                raise WorkflowError("STALE_TOKEN")
            if decision!="reject" and effective["blockers"]:
                raise WorkflowError("BLOCKED_EVIDENCE")
            if current and effective["state"]!="stale" and (decision, classification) == (current["decision"], current["classification"]):
                raise WorkflowError("DUPLICATE_DECISION")
            return self._insert(build_id, row, reviewer.strip(), reason.strip(), decision, classification)

    def history(self, build):
        bid = _hash(_envelope(build))
        with self._lock:
            return [dict(r) for r in self._db.execute(
                "SELECT * FROM draft_decisions WHERE build_id=? ORDER BY seq", (bid,))]

    def amend(self, before, after):
        """Carry unchanged decisions onto a full rebuild. Never mutate either artifact set."""
        old, new = _envelope(before), _envelope(after)
        if not old["ledger"].get("study_id") or old["ledger"]["study_id"] != new["ledger"].get("study_id"):
            raise WorkflowError("DIFFERENT_STUDY")
        prior_id, bid = _hash(old), _hash(new)
        if prior_id == bid:
            raise WorkflowError("SAME_BUILD")
        previous, present = _assess(old, prior_id), _assess(new, bid)
        out = {"build_id": bid, "preserved": [], "stale": [], "superseded": [], "draft_only": True}
        with self._transaction():
            existing = self._latest(bid)
            prior=self._latest(prior_id)
            for key,event in prior.items():
                a, b = previous.get(key), present.get(key)
                detail = {"family":key[0], "row_id":key[1]}
                if a is None or b is None:
                    out["stale"].append({**detail, "reason":"ROW_REMOVED"})
                elif event["binding"] != a["binding"] or event["binding"] != b["binding"] or b["blockers"]:
                    out["stale"].append({**detail, "reason":"EVIDENCE_OR_DEPENDENCY_CHANGED"})
                elif key in existing and existing[key]["carried_from"] != prior_id:
                    out["superseded"].append({**detail, "reason":"TARGET_HAS_LOCAL_DECISION"})
                elif (self._effective(a,prior)["state"]=="stale" or
                      self._effective(b,existing)["state"]=="stale" or
                      (event["decision"]!="reject" and self._effective(b,existing)["blockers"])):
                    out["stale"].append({**detail,"reason":"SOURCE_REVIEW_CHANGED"})
                else:
                    if key not in existing:
                        self._insert(bid,b,event["reviewer"],event["reason"],event["decision"],
                                     event["classification"],prior_id)
                    out["preserved"].append(detail)
        return out
