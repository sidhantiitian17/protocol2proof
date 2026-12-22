import hashlib
import unittest
from protocol2proof.define_metadata import read_define

ODM="http://www.cdisc.org/ns/odm/v1.3"
DEF="http://www.cdisc.org/ns/def/v2.0"
SYN=f'''<ODM xmlns="{ODM}" xmlns:def="{DEF}" xmlns:xlink="http://www.w3.org/1999/xlink">
<Study OID="S"><BasicDefinitions><MeasurementUnit OID="U" Name="fictional unit"/></BasicDefinitions>
<MetaDataVersion OID="M" def:DefineVersion="2.0.0">
<def:AnnotatedCRF><def:DocumentRef leafID="leafCRF"/></def:AnnotatedCRF>
<def:leaf ID="leafCRF" xlink:href="doc/acrf.pdf"/>
<ItemGroupDef OID="G" Name="QS"><ItemRef ItemOID="RESULT"/><ItemRef ItemOID="CODE"/></ItemGroupDef>
<ItemDef OID="RESULT" Name="QSORRES" DataType="text"><def:ValueListRef ValueListOID="VL"/></ItemDef>
<ItemDef OID="VALUE" Name="Comfort" DataType="text">
 <CodeListRef CodeListOID="CT"/><MeasurementUnitRef MeasurementUnitOID="U"/>
 <def:Origin Type="CRF"><def:DocumentRef leafID="leafCRF"><def:PDFPageRef PageRefs="3 5" Type="PhysicalRef"/></def:DocumentRef></def:Origin>
</ItemDef><ItemDef OID="CODE" Name="QSTESTCD" DataType="text"/>
<CodeList OID="CT" Name="Example" DataType="text"><EnumeratedItem CodedValue="ILLUSTRATIVE"/></CodeList>
<def:ValueListDef OID="VL"><ItemRef ItemOID="VALUE"><def:WhereClauseRef WhereClauseOID="WC"/></ItemRef></def:ValueListDef>
<def:WhereClauseDef OID="WC"><RangeCheck def:ItemOID="CODE" Comparator="EQ" SoftHard="Soft"><CheckValue>COMFORT</CheckValue></RangeCheck></def:WhereClauseDef>
</MetaDataVersion></Study></ODM>'''.encode()

def load(raw, **kw):
    return read_define(raw,hashlib.sha256(raw).hexdigest(),study_oid="S",metadata_oid="M",**kw)

class DefineMetadata(unittest.TestCase):
    def test_actual_join_keys_and_ceiling(self):
        out=load(SYN)
        self.assertEqual(["RESULT","CODE"],out["datasets"]["G"]["item_oids"])
        self.assertEqual(["VL"],out["items"]["RESULT"]["value_list_oids"])
        self.assertEqual([{"item_oid":"VALUE","where_oids":["WC"]}],out["value_lists"]["VL"])
        self.assertEqual([{"item_oid":"CODE","comparator":"EQ","values":["COMFORT"]}],out["where_clauses"]["WC"])
        row=out["items"]["VALUE"]
        self.assertEqual(["U"],row["unit_oids"]);self.assertEqual(["CT"],row["codelist_oids"])
        self.assertEqual("fictional unit",out["units"]["U"])
        self.assertEqual(["ILLUSTRATIVE"],out["codelists"]["CT"]["coded_values"])
        self.assertEqual({"leaf_id":"leafCRF","declared_acrf":True,"pages":[{"Type":"PhysicalRef","PageRefs":"3 5"}]},row["origins"][0]["documents"][0])
        self.assertEqual([],out["visit_form_occurrences"])
        self.assertFalse(out["clinical_signoff"])
        self.assertEqual("2.0.0",out["define_version"])
    def test_integrity_schema_and_scope_refusals(self):
        for raw in (SYN.replace(b'ItemOID="RESULT"',b'ItemOID="NONEXISTENT"',1),
                    SYN.replace(b'OID="VALUE"',b'OID="CODE"',1),
                    SYN.replace(b'</ODM>',b'<ClinicalData StudyOID="S"/></ODM>'),
                    b'<!DOCTYPE ODM [<!ENTITY x "safe">]>'+SYN,
                    SYN.replace(b'<CodeListRef CodeListOID="CT"',b'<CodeListRef CodeListOID="missing"')):
            with self.subTest(example=raw[:40]), self.assertRaises(ValueError):load(raw)
        with self.assertRaises(ValueError):read_define(SYN,"0"*64,study_oid="S",metadata_oid="M")
        with self.assertRaises(ValueError):read_define(SYN,hashlib.sha256(SYN).hexdigest(),study_oid="other",metadata_oid="M")

    def test_v21_multiple_studies_and_group_item_predicate(self):
        raw=(SYN.replace(b"v2.0",b"v2.1").replace(b'2.0.0',b'2.1.0')
             .replace(b'<ItemRef ItemOID="RESULT"/>',
                      b'<ItemRef ItemOID="RESULT"><def:WhereClauseRef WhereClauseOID="WC"/></ItemRef>')
             .replace(b'</ODM>',b'<Study OID="other"><MetaDataVersion OID="M"/></Study></ODM>'))
        out=load(raw)
        self.assertEqual("2.1.0",out["define_version"])
        self.assertEqual(["WC"],out["datasets"]["G"]["item_refs"][0]["where_oids"])
        self.assertEqual("doc/acrf.pdf",out["document_leaves"]["leafCRF"]["href"])
    def test_document_refs_never_grant_form_or_visit_and_dtd_encoding(self):
        for raw in (SYN.replace(b'leafID="leafCRF"',b'leafID="unknown"',1),
                    (b'<!DOCTYPE ODM>'+SYN).decode().encode('utf-16')):
            with self.assertRaises(ValueError):load(raw)
        raw=SYN.replace(b'<def:AnnotatedCRF><def:DocumentRef leafID="leafCRF"/></def:AnnotatedCRF>',b'')
        out=load(raw)
        self.assertFalse(out['items']['VALUE']['origins'][0]['documents'][0]['declared_acrf'])
        self.assertEqual([],out["visit_form_occurrences"])

    def test_legacy_page_label_is_not_a_v2_document_link_or_a_form(self):
        raw=(SYN.replace(b'/odm/v1.3',b'/odm/v1.2').replace(b'/def/v2.0',b'/def/v1.0')
             .replace(b'2.0.0',b'1.0.0').replace(b'<ItemDef OID="CODE"',b'<ItemDef Origin="CRF Page 7" OID="CODE"'))
        out=load(raw)
        self.assertEqual('CRF Page 7',out['items']['CODE']['legacy_origin'])
        self.assertEqual([],out['items']['CODE']['origins'])
        self.assertEqual([],out['visit_form_occurrences'])
        self.assertEqual(['leafCRF'],out['acrf_leaf_ids'])
