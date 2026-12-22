"""Authored fictional workshop studies; no participant or organizer records."""
from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from openpyxl import Workbook

STUDY, OTHER = "DEMO-901", "DEMO-902"
TITLE = {STUDY:"SYNTHETIC · Windowlight workshop", OTHER:"SYNTHETIC · Deskshade workshop"}
PREFIX = "Protocols/Protocols/NEST3.0_Digital_Protocols/"
EXT = "https://nest3.0/usdm-ext/"


def _put(archive, name, raw):
    member=ZipInfo(name,(1980,1,1,0,0,0)); member.compress_type=ZIP_DEFLATED
    archive.writestr(member,raw)


def _book(**sheets):
    book=Workbook()
    book.remove(book.active)
    book.properties.title="Fictional workshop catalogue; no standards claim"
    book.properties.creator="Protocol2Proof synthetic demo"
    book.properties.created=datetime(2000,1,1,tzinfo=timezone.utc)
    for name,rows in sheets.items():
        tab=book.create_sheet(name)
        for row in rows:tab.append(row)
    raw=BytesIO();book.save(raw);book.close()
    frozen=BytesIO()
    with ZipFile(raw) as src, ZipFile(frozen,"w") as dest:
        for name in sorted(src.namelist()):
            payload=src.read(name)
            if name=="docProps/core.xml":
                payload=re.sub(rb'(\<dcterms:modified[^>]*>)[^<]*(</dcterms:modified>)',
                               rb'\g<1>2000-01-01T00:00:00Z\g<2>',payload)
            _put(dest,name,payload)
    return frozen.getvalue()


def _books():
    roles=(
        ("DEMO.COLLECT","Specimen Collection","LB"),("DEMO.TREAT","Study Intervention Administration","EX"),
        ("DEMO.ACC","Workshop Kit Accountability","DA"),("DEMO.MOD","Dose Modification Notes","EX"),
        ("DEMO.CYCLE","Treatment Cycle Record","EX"),("DEMO.RAD","Radiofrequency Administration","EX"),
        ("DEMO.ADH","Workshop Adherence","DA"),("DEMO.MED","Concomitant Medications","CM"),
        ("DEMO.EVENT","Adverse Events","AE"),("DEMO.VISIT","Subject Visit","SV"),
        ("DEMO.PULSE","Seated pulse recording","VS"),
    )
    return {
        "eCRF_Specification":_book(
            Forms=[["FormOID","FormName","Primary SDTM Domain","LibraryLevel","IsLog","Description","Keywords"],
                   *[[oid,name,domain,"Global","Yes" if domain in {"AE","CM"} else "No",
                      "Authored fictional demonstration only",name] for oid,name,domain in roles]],
            Fields=[["FormOID","FieldOID","Question Text","Short Question Text","CDASH Variable","Data Type",
                     "Codelist/Unit","SDTM Target Domain","SDTM Target Variable","LibraryLevel"],
                    ["DEMO.VISIT","VISDAT","What is the date of visit?","Visit date",None,"date",None,"SV","SVSTDTC","Global"],
                    ["DEMO.PULSE","PULSENUM","Seated pulse reading","Seated pulse reading",None,"integer","beats/min","VS","VSORRES","Global"]],
            Codelists=[["CodelistID","CodedValue","Decode","Order"]]),
        "CDASH_Metadata":_book(Form_Templates=[["Template","CDASH Variable","Question Text"]]),
        "Data_Transfer_Agreement":_book(**{
            "1_Study_Selection":[["DTAID","Attribute","Value"]],
            "2_DTA_Data_Type":[["DTAID","Source / Data Type","TypicalFrequency","LibraryLevel"]],
            "3_Biomedical_Concepts":[["DTAID","ConceptID","ConceptName","Specimen","VendorTestCode","ReportedUnit","Dataset Specialization"]],
            "6_Transfer_Requirements":[["DTAID","Attribute","Value"]],
            "6a_Transfer_Variables":[["DTAID","Variable"]],
            "6b_Reconciliation":[["DTAID","Rule","Description"]],
            "6c_Unit_Conversions":[["ConversionID","Test Code","Test","Linked Concept ID"]]}),
        "Edit_Check_Specification":_book(EditChecks=[
            ["Check ID","Target Field","CRF Form OID","Condition / Logic (Plain English)","Query / Message Text"],
            ["DEMO-CK-1","VISDAT","DEMO.VISIT","Visit date must not be in the future.","Review the reported date."]]),
        "Data_Management_Plan":_book(DMP_Items=[
            ["ItemID","LibraryLevel","Type","PrimaryDomain","Cross Form","CrossDomains","ReportID","Role","Data Review Check"],
            ["DEMO-DMP-1","Global","Manual Review","VS",None,None,"DEMO-REP-1","Data reviewer","Confirm each reading has a visit."]]),
        "Report_List":_book(ReviewReports=[["ReportID","Report"],["DEMO-REP-1","Fictional pulse completeness"]]),
        "SDTM_Metadata":_book(Datasets=[["Dataset","Description"],["VS","Vital signs metadata example"]],
            Variables=[["Domain","Variable","Label / Description","Controlled Terminology","Origin / Source / Method / Comment"],
                       ["VS","VSORRES","Original reading",None,"Collected | CRF: DEMO.PULSE.PULSENUM"]],
            Codelists=[["CodelistID","Term (Submission Value)","Decoded Value"]])}


def _ext(**values):
    return [{"url":EXT+key,"valueString":value} for key,value in values.items()]


def protocol(study, version):
    if study not in TITLE or version not in (("1.0","2.0") if study==STUDY else ("1.0",)):
        raise ValueError("Unknown fictional study/version")
    day = 22 if version=="2.0" else 15 if study==STUDY else 8
    journal="Window comfort note" if study==STUDY else "Desk shade note"
    activities=[
        dict(id="PULSE",name="Seated pulse recording",biomedicalConceptIds=["BC-PULSE"],
             extensionAttributes=_ext(dataSource="EDC",category="Efficacy",m11Section="8.1")),
        dict(id="JOURNAL",name=journal,biomedicalConceptIds=["BC-JOURNAL"],
             extensionAttributes=_ext(dataSource="EDC",category="Efficacy",m11Section="8.2")),
        dict(id="BLANK",name="Unspecified workspace reflection",biomedicalConceptIds=[],
             extensionAttributes=_ext(dataSource="EDC",category="Exploratory",m11Section="8.3"))]
    concept=lambda id_, name, prop, kind, **kw:dict(id=id_,name=name,extensionAttributes=_ext(**kw),
        properties=[dict(id=id_+"-VALUE",name=prop,label=prop,datatype=kind,isEnabled=True,isRequired=True)])
    coordinates=(("ENTRY","Entry visit",1),("RETURN","Return visit",day))
    design=dict(id="DESIGN",activities=activities,encounters=[
            dict(id=id_,label=label,scheduledAtId="T-"+id_,description=f"Day {when} ± 1 day",
                 extensionAttributes=_ext(nominalStudyDay=str(when))) for id_,label,when in coordinates],
        scheduleTimelines=[dict(id="TIMELINE",timings=[dict(id="T-"+key,windowLower="P1D",windowUpper="P1D")
                                                      for key,_,_ in coordinates],instances=[
            dict(id="I-ENTRY",encounterId="ENTRY",activityIds=["PULSE"]),
            dict(id="I-RETURN",encounterId="RETURN",activityIds=["PULSE","JOURNAL","BLANK"])])],
        objectives=[dict(id="OBJ-1",text="Observe the fictional workshop pulse recording process",
            level={"decode":"Primary Objective"},endpoints=[dict(id="END-1",text="Seated pulse reading at Return visit",
               level={"decode":"Primary Endpoint"},extensionAttributes=_ext(
                   measuredByActivityIds="PULSE",assessedAtEncounterIds="RETURN",analysisTimepoint="Return visit"))])],
        arms=[dict(id="ARM-WORKSHOP",name="Workshop")],epochs=[dict(id="EPOCH-WORKSHOP",name="Workshop observation")],
        elements=[dict(id="ELEMENT-WORKSHOP",name="Fictional workshop",
            transitionStartRule={"text":"Entry visit completed"},transitionEndRule={"text":"Return visit completed"})],
        studyCells=[dict(id="CELL",armId="ARM-WORKSHOP",epochId="EPOCH-WORKSHOP",elementIds=["ELEMENT-WORKSHOP"])],
        eligibilityCriteria=[dict(id="INC-1",name="INC-1",criterionItemId="CRITERION")],
        population=dict(plannedEnrollmentNumber={"value":24 if version=="2.0" else 18},
                        includesHealthySubjects=True))
    return {"study":{"id":study,"name":study,"label":TITLE[study],"versions":[dict(id="VERSION-"+version,
        versionIdentifier=version,studyIdentifiers=[dict(id="WORKSHOP-ID",text=study)],studyDesigns=[design],
        biomedicalConcepts=[concept("BC-PULSE","Seated pulse recording","Seated pulse reading","integer",targetSdtmDomain="VS",protocolUnit="beats/min"),
                            concept("BC-JOURNAL",journal,"Write a brief observation about the workshop space","string")],
        eligibilityCriterionItems=[dict(id="CRITERION",text="Able to attend the fictional workshop sessions.")],
        conditions=[])]}}


def write(path):
    """Write a deterministic new kit to the caller-owned path; refuses overwrite."""
    dest=Path(path)
    with ZipFile(dest,"x") as archive:
        for study,versions in ((STUDY,("1.0","2.0")),(OTHER,("1.0",))):
            for version in versions:
                _put(archive,f"{PREFIX}{study}_USDM_v4_Protocol_V{version}.json",
                     json.dumps(protocol(study,version),sort_keys=True,separators=(",",":")).encode())
        for kind,raw in _books().items():
            _put(archive,f"Library/Library/Library_{kind}.xlsx",raw)
    return dest
