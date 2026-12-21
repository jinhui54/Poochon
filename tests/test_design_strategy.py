"""The opted-in design reader does not add authority to remote advice."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'poochon'))
import session


class DesignStrategyTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.version = '1' * 40
        self.install = '2' * 32
        self.request = dict(mission='one-abstract-check', candidate='a' * 40)
        self.revision = dict(commit='a' * 40, tree='b' * 40)
        self.brief = dict(action='review the saved record', expected='reader sees the saved revision',
                          mechanism='only one authorized baseline and a separate reader are available',
                          observables=['saved_revision'])
        self.packet = session.project_packet(self.request,self.install,self.brief,self.revision,
                                             design_version=self.version)
        self.result = dict(requestSha256='c' * 64, attachmentGaps=[], verdict='NOT_VERIFIED')
        self.args = SimpleNamespace(design=False, design_strategy=False, recover=False, brief=None,
                                    freeze=None, verify=None, retry_execution=None, extend=None, extension=None)
        self.advice = dict(strategy='INDEPENDENT_READBACK', interpretation='Only one baseline is available.',
                           risk='A stale view may be displayed.', investigation='Which source owns the saved revision?',
                           observation='Read the same object from a separate session.',
                           oracleDesign='Compare the authoritative revision to the fresh view.',
                           next='Confirm separate read authority.', knowledgeIds=['state-persistence@1.3.1'])

    def advice_reply(self, packet, proposal):
        reply = {key: packet[key] for key in ('v','mission','candidate','requestId','contractDigest')}
        if 'designFormat' in packet:
            reply['designFormat'] = packet['designFormat']
        key, = proposal['knowledgeIds']
        return session.Delivered(reply, proposal=proposal, mode='REMOTE_LLM', version=self.version,
                                 requestSha256=session.digest(packet),
                                 adviceTrace=dict(subject='DESIGN_ONLY', designDigest=session.digest(proposal),
                                                  uses=[dict(id=key, why='Compare both reads of the saved revision.')]),
                                 inference=[dict(actualModel='gpt-6.2-sol',providerRequestId='req_fixture',
                                                 fallback=False,jev=False,usage=dict(input_tokens=30,output_tokens=30,
                                                                                     total_tokens=60))])

    def test_shape_is_bound_to_negotiated_format_and_service_revision(self):
        accepted = self.advice_reply(self.packet,self.advice)
        self.assertEqual(session.check_design(accepted,self.packet,self.version),self.advice)
        legacy = session.project_packet(self.request,self.install,self.brief,self.revision)
        self.assertNotEqual(legacy['requestId'],self.packet['requestId'])
        with self.assertRaises(ValueError):
            session.check_design(self.advice_reply(legacy,self.advice),legacy,self.version)
        with self.assertRaises(ValueError):
            session.check_design(dict(accepted,designFormat='other'),self.packet,self.version)
        with self.assertRaises(ValueError):
            session.check_design(self.advice_reply(self.packet,dict(self.advice,checks=[])),self.packet,self.version)

    def test_old_or_stale_service_never_creates_a_claim_or_dispatches(self):
        self.args.design = self.args.design_strategy = True
        self.args.brief = self.folder/'brief.json'
        self.args.brief.write_bytes(session.wire(self.brief))
        with patch.object(session,'installation',return_value=dict(install=self.install)), \
                patch.object(session,'activate_anonymous',return_value=dict(install=self.install,token='case',
                                                                           version=self.version)), \
                patch.object(session,'connect') as capabilities, patch.object(session,'remote') as remote:
            for response in (dict(v=1,version=self.version,formats=[]),
                             dict(v=1,version='4'*40,formats=['strategy-1'])):
                capabilities.return_value = response
                self.assertIsNone(session.get_plan(self.folder,self.request,self.revision,self.result,
                                                   self.args,lambda *_: self.revision))
                self.assertEqual(self.result['dispatch'],'NOT_SENT')
                self.assertFalse((self.folder/'dispatch.json').exists())
            remote.assert_not_called()

    def test_readback_returns_typed_advice_without_a_pair_anchor(self):
        event = dict(v=1,packet=self.packet,version=self.version,target=self.revision,
                     request=self.result['requestSha256'],anonymous=True)
        reply = self.advice_reply(self.packet,self.advice)
        session.save(self.folder/'dispatch.json',session.wire(event))
        session.save(self.folder/'design.json',session.wire(dict(v=1,dispatch=session.digest(event),reply=reply)))
        session.save(self.folder/'design-pin',session.digest(reply).encode('ascii'))
        with patch.object(session,'remote') as remote:
            _,_,plan = session.get_plan(self.folder,self.request,self.revision,self.result,self.args,lambda: self.revision)
            self.assertIsNone(plan)
            self.assertEqual(self.result['strategyAdvice'],self.advice)
            self.assertEqual(self.result['status'],'ADVISORY_STRATEGY_RECEIVED')
            self.assertEqual(self.result['verdict'],'NOT_VERIFIED')
            for operation in ('freeze','verify','retry_execution','extend','extension'):
                with self.subTest(operation=operation), self.assertRaises(ValueError):
                    args = SimpleNamespace(**(vars(self.args) | {operation: True}))
                    session.get_plan(self.folder,self.request,self.revision,self.result,args,lambda: self.revision)
            remote.assert_not_called()
        self.assertFalse((self.folder/'runs.json').exists())
