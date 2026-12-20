"""Synthetic typed evidence and scope examples; no organizer or sponsor rows."""
import unittest
from test_ingest import example
from protocol2proof.ingest import load_protocol


def sample():
    p=example(); version=p['study']['versions'][0]
    concept=version['biomedicalConcepts'][0]
    placeholder=dict(code='C17649',codeSystem='urn:sample',codeSystemVersion='7')
    prop=dict(id='p',name='Dimension',label='Prism count',datatype='integer',isRequired=True,
              isEnabled=True,code={'standardCode':placeholder},responseCodes=[
                  dict(name='Estimated',isEnabled=True,code=dict(code='E',codeSystem='urn:answer',codeSystemVersion='9'))])
    concept.update(synonyms=['Sample scale'],properties=[prop],code={'standardCode':placeholder})
    return p


class SourceEvidenceTests(unittest.TestCase):
    def test_typed_sources_preserve_exact_pointer_and_placeholder_status(self):
        src=sample(); row=next(o for o in load_protocol(src)['obligations'] if o['concept_id']=='c1')
        self.assertEqual([('Sample scale','/study/versions/0/biomedicalConcepts/0/synonyms/0')],
            [(a['label'],a['evidence'][0]) for a in row['concept_synonyms']])
        code=row['concept_code']
        self.assertEqual(('C17649','urn:sample','7',False),tuple(code[k] for k in ['code','system','version','usable']))
        p,=row['concept_properties']
        self.assertEqual(('p','integer',True,True,'Prism count'),tuple(p[k] for k in ('id','datatype','required','enabled','label')))
        response,=p['response_codes'];self.assertEqual(('E','urn:answer','9'),tuple(response['code'][k] for k in ['code','system','version']))
        for ref in [*code['evidence'],*p['evidence'],*response['evidence']]:
            node=src
            for tok in ref[1:].split('/'): node=node[int(tok)] if isinstance(node,list) else node[tok]
            self.assertIsNotNone(node)

    def test_schedule_links_preserve_separate_identity_and_explicit_condition_scope(self):
        src=sample(); ver=src['study']['versions'][0]; ver['studyDesigns'][0]['scheduleTimelines'][0]['instances'][0]['defaultConditionId']='next'
        row=next(o for o in load_protocol(src)['obligations'] if o['concept_id']=='c1')
        self.assertEqual(('d','t','i','e'),tuple(row[k] for k in ['design_id','timeline_id','instance_id','encounter_id']))
        self.assertEqual(['co'],[c['id'] for c in row['condition_scopes']])
        self.assertEqual(['a'],row['condition_scopes'][0]['applies_to'])
