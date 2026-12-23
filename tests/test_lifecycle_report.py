"""A human decision must remain traceable to the same scope and current evidence."""

from datetime import timedelta
from pathlib import Path
import unittest

import test_professional_scope as inventory
import session
from display import render_current_quality, render_obligation_artifact


class LifecycleReportTest(unittest.TestCase):
    def setUp(self):
        self.work = inventory.ProfessionalScopeTest()
        self.work.setUp()
        self.addCleanup(self.work.doCleanups)

    def render(self, view, topic='Verify sealed pickup.'):
        return render_current_quality(dict(
            mission='example', candidate=self.work.candidate, request=topic,
            businessObligations=view, status='DESIGN_RECEIVED', acceptance='OPEN', verdict=view['verdict']
        )).split('<div id="work">', 1)

    def test_reviewed_impact_and_time_limit_stay_distinct_from_execution(self):
        from datetime import timedelta
        w = self.work
        item = w.defined()
        item['reason'] = 'A shared rule affects both pickup channels.'
        scope = w.scope([item], professional=w.professional())
        scope['reason'] = 'Release rules changed. Exclude unrelated address editing. <unsafe>'
        w.project(register_scope=scope, review_witness='a'*64)
        _, passed = w.verify_pass(w.plan('pickup'))
        results, process = self.render(passed)
        self.assertIn('Release rules changed. Exclude unrelated address editing.', process)
        self.assertNotIn('<unsafe>', process)
        self.assertIn(item['reason'], process)
        self.assertIn('60 s', process)
        self.assertIn('Current evidence', process)
        w.clock += timedelta(seconds=61)
        expired = w.project()[0]
        self.assertEqual(expired['verdict'], 'NOT_VERIFIED')
        self.assertIn('Evidence expired', self.render(expired)[1])
        w.candidate = dict(commit='8'*40, tree='9'*40)
        later = w.project()[0]
        later_process = self.render(later)[1]
        self.assertIn('Earlier scope only', later_process)
        self.assertNotIn('Current evidence · C01', later_process)
        self.assertNotIn('Release rules changed. Exclude unrelated address editing.', later_process.split('Earlier scope only')[0])

    def test_one_requirement_can_fail_while_both_are_verified(self):
        w = self.work
        shipping = w.defined()
        handoff = w.defined('parcel')
        handoff['case']['id'] = 'C02'
        handoff['definition'].update(requirementIds=['handoff_rule'], businessTitle='Handoff to an authorized collector',
                                     priority='P00', primaryTestType='API')
        w.project(register_scope=w.scope([shipping, handoff], professional=w.professional(uncovered=True)),
                  review_witness='a'*64)
        w.verify_pass(w.plan('pickup'))
        plan = w.plan('parcel')
        challenge = w.project(freeze=plan)[0]['action']
        view = w.project(verify=w.evidence(plan, challenge, good=False))[0]
        outcome, work = self.render(view)
        self.assertIn('Requirements verified</span><b>2/2 (100.0%)', outcome)
        self.assertIn('Requirements met</span><b>1/2 (50.0%)', outcome)
        self.assertIn('Pass rate of decided cases</span><b>1/2 (50.0%)', outcome)
        self.assertIn('Trace the first expected vs. actual difference for C02', outcome)
        self.assertLess(outcome.index('C02 · Handoff'),outcome.index('C01 · Check sealed'))
        self.assertIn('Release requires a sealed box.',work)
        self.assertIn('State needs separate readback.', work)
        self.assertIn('Quality Process',work)
        from display import _COPY_TASK
        from base64 import b64encode
        from hashlib import sha256
        pin = b64encode(sha256(_COPY_TASK.encode()).digest()).decode('ascii')
        self.assertEqual((outcome+work).count('<script'), 1)
        self.assertIn('<script>'+_COPY_TASK+'</script>', work)
        self.assertIn("script-src 'sha256-"+pin+"'", outcome)
        self.assertNotIn("script-src 'unsafe-inline'", outcome)

    def test_scope_gap_never_becomes_delivery_recommendation(self):
        w = self.work
        item = w.defined()
        item['definition']['businessTitle'] = 'Do not run <script>test()</script>'
        w.project(register_scope=w.scope([item],professional=w.professional(uncovered=True)), review_witness='b'*64)
        _, view = w.verify_pass(w.plan('pickup'))
        result = dict(candidate=w.candidate,missionVerdict=view['verdict'])
        handoff = session.assurance_handoff(result, view, dict(status='NONE'))
        self.assertNotEqual('COMPLETED',handoff['state'])
        outcome, _ = self.render(view)
        self.assertIn('Handoff needs a receipt.', outcome)
        self.assertIn('&lt;script&gt;',outcome)
        self.assertNotIn('<script>',outcome)
        self.assertIn('1/2 (50.0%)',outcome)
        self.assertNotIn('This focused check passed',outcome)

    def test_topic_is_the_request_and_not_the_local_skill_link(self):
        w = self.work
        w.project(register_scope=w.scope([w.defined()],professional=w.professional()), review_witness='a'*64)
        _, view = w.verify_pass(w.plan('pickup'))
        topic = '[$poochon](/home/synthetic/.agents/skills/poochon/SKILL.md)&#x20;\nVerify release eligibility.'
        outcome, work = self.render(view, topic)
        self.assertIn('Check sealed pickup',outcome)
        self.assertNotIn('Verify release eligibility.',outcome)
        self.assertIn('Verify release eligibility.',work)
        self.assertNotIn('/home/synthetic',outcome)
        self.assertIn('/home/synthetic',work)
        self.assertIn('This focused check passed',outcome)
        w.clock += timedelta(seconds=62)
        expired, _ = self.render(w.project()[0])
        self.assertIn('0/1 (0.0%)', expired)
        self.assertIn('Pass rate of decided cases</span><b>Unknown',expired)
        self.assertNotIn('1/1 (100.0%)',expired)

    def test_frozen_plan_remains_identical_after_evidence_expiry(self):
        w = self.work
        w.project(register_scope=w.scope([w.defined()],professional=w.professional()), review_witness='a'*64)
        _, view = w.verify_pass(w.plan('pickup'))
        def artifacts(current):
            return session.obligation_artifacts(w.root,dict(mission='example',original='Check pickup.'),w.candidate,current)
        fresh = artifacts(view)
        w.clock += timedelta(seconds=62)
        stale = artifacts(w.project()[0])
        self.assertEqual(fresh['TEST_PLAN'],stale['TEST_PLAN'])
        self.assertNotEqual(fresh['EXECUTION_EVIDENCE'],stale['EXECUTION_EVIDENCE'])
        self.assertIn('Only the sealed package',Path(stale['TEST_PLAN']['path']).read_text())

    def test_declared_method_cannot_be_substituted_after_registration(self):
        w = self.work
        w.project(register_scope=w.scope([w.defined()], professional=w.professional()),review_witness='a'*64)
        with self.assertRaises(ValueError):
            w.project(freeze=w.plan('pickup',method='CONTROLLED_COMPARISON'))

    def test_optional_risk_can_hold_release_without_reversing_required_pass(self):
        w = self.work
        item = w.defined()
        extra = w.defined("parcel")
        extra["case"]["id"] = "C02"
        extra["scopeStatus"] = "OPTIONAL"
        extra["definition"].update(priority="P00", businessTitle="A second collector")
        w.project(register_scope=w.scope([item, extra],professional=w.professional()), review_witness="a"*64)
        w.verify_pass(w.plan("pickup"))
        plan = w.plan("parcel", required=False)
        challenge = w.project(freeze=plan)[0]["action"]
        view = w.project(verify=w.evidence(plan, challenge, good=False))[0]
        self.assertEqual(view["verdict"], "PASS")
        outcome, _ = self.render(view)
        for phrase in ("Optional checks failed", "P00 C02", "Hold release", "1/1 (100.0%)"):
            self.assertIn(phrase, outcome)
        self.assertNotIn('data-handoff-role="codex"', outcome)
