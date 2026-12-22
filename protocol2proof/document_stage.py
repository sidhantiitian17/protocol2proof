"""Short-lived local previews. Only server-observed uploads receive document provenance."""
from collections import OrderedDict
from hashlib import sha256
import json
from secrets import token_urlsafe
from threading import Lock
from time import monotonic
from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool
from .draft_intake import read_protocol, open_protocol, IntakeRefused, MAX_BYTES


class StageRefused(ValueError):
    pass


class DocumentStage:
    def __init__(self):
        self.lock=Lock()
        self.entries=OrderedDict()

    def preview(self,raw,reader):
        if not raw or len(raw)>MAX_BYTES:raise StageRefused("Document size not supported.")
        payload,report=reader(raw)
        data=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode()
        _,study,version=read_protocol(data)
        return self.hold(raw,study,version,data,report)

    def hold(self,raw,study,version,data,report):
        key=token_urlsafe(24)
        fields={"study":study,"version":version,"source_sha256":sha256(raw).hexdigest(),"preview_id":key}
        with self.lock:
            while len(self.entries)>=4:self.entries.popitem(last=False)
            self.entries[key]=(monotonic(),fields.copy(),data)
        return {**fields,"report":report,"confirmable":True,"local_rehearsal":True,"clinical_signoff":False}

    def confirm(self,body,register):
        keys={"study","version","source_sha256","preview_id"}
        if not isinstance(body,dict) or set(body)!=keys|{"confirm"} or body["confirm"] is not True or not all(isinstance(body[k],str) for k in keys):
            raise StageRefused("Confirm this exact document preview.")
        with self.lock:
            record=self.entries.get(body["preview_id"])
            if not record or monotonic()-record[0]>600 or record[1]!={k:body[k] for k in keys}:
                raise StageRefused("Preview expired or does not match this source and version.")
            del self.entries[body["preview_id"]]
        return register(record[2],record[1]["source_sha256"])


def attach_documents(app,catalog,read_json,read_body,check):
    stage=DocumentStage()
    @app.post("/api/study-draft/document/preview")
    async def preview_document(request:Request):
        from .draft_document import read_document,DocumentRefused
        raw=await read_body(request,8*1024*1024,"Protocol document",types=("application/octet-stream","application/pdf","application/vnd.openxmlformats-officedocument.wordprocessingml.document"))
        if not catalog._kit:raise HTTPException(409,"Select a local library before opening a document.")
        def inspect():
            from .paired_document import preview_pair
            pair=preview_pair(catalog,raw)
            if pair is not None:
                return stage.hold(raw,pair["study"],pair["version"],(raw,pair["study"],pair["version"],pair["receipt_sha256"]),pair)
            try:return stage.preview(raw,read_document)
            except DocumentRefused as original:
                from .draft_document import inspect_partial_document
                report=inspect_partial_document(raw)
                return {"study":report["study"],"version":report["version"],"source_sha256":sha256(raw).hexdigest(),
                        "confirmable":False,"mode":"inventory_only","report":report,
                        "reason":str(original),"local_rehearsal":True,"clinical_signoff":False}
        try:return await run_in_threadpool(inspect)
        except (ValueError,StageRefused,IntakeRefused) as e:raise HTTPException(400,str(e)) from e

    @app.post("/api/study-draft/document/confirm")
    async def confirm_document(request:Request):
        body=await read_json(request)
        def register(data,pin):
            if isinstance(data,tuple):
                from .paired_document import confirm_pair
                raw,s,v,receipt=data
                try: attestation=confirm_pair(catalog,raw,study=s,version=v,receipt_sha256=receipt)
                except ValueError as exc:raise StageRefused("Registered source changed. Preview again.") from exc
                return {"study":s,"version":v,"added":False,"mode":"registered_kit_companion_with_USDM",
                        "source_sha256":pin,"attestation":attestation,"clinical_signoff":False}
            out=open_protocol(catalog,data,check,document_sha256=pin)
            return {**out,"source_sha256":pin,"clinical_signoff":False}
        try:return await run_in_threadpool(stage.confirm,body,register)
        except (StageRefused,IntakeRefused) as e:raise HTTPException(409,str(e)) from e
