"""Synthetic professional inventory and current-evidence accounting."""

import copy
from datetime import timedelta
import unittest

import test_mission_scope as fixture


class ProfessionalScopeTest(unittest.TestCase):
    setUp = fixture.MissionScopeTest.setUp
    write = fixture.MissionScopeTest.write
    project = fixture.MissionScopeTest.project
    plan = fixture.MissionScopeTest.plan
    evidence = fixture.MissionScopeTest.evidence
    entry = fixture.MissionScopeTest.entry
    scope = fixture.MissionScopeTest.scope
    verify_pass = fixture.MissionScopeTest.verify_pass

    def professional(self, *, complete=True, uncovered=False, empty_risks=False):
        requirements = [dict(id='release_rule', title='Release requires a sealed box.',
                             sourceRefs=['policy:release'])]
        if uncovered:
            requirements.append(dict(id='handoff_rule', title='Handoff needs a receipt.',
                                     sourceRefs=['policy:handoff']))
        risks = [] if empty_risks else [dict(id='unsafe_release', title='Unsafe release', priority='P0',
                                            sourceRefs=['risk:release'])]
        core = dict(confirmedComplete=complete, sourceRefs=['review:core-risk-inventory'], items=risks)
        if empty_risks:
            core['emptyReason'] = 'No P00 or P0 risk applies to this bounded fixture.'
        return dict(strategy='FOCUSED',
                    requirements=dict(confirmedComplete=complete, sourceRefs=['review:requirement-inventory'],
                                      items=requirements), coreRisks=core)

    def defined(self, key='pickup', *, risk=True):
        item = self.entry(key, 'C01')
        item['definition'] = dict(businessTitle='Check sealed pickup',
                                  expected='Only the sealed package may be released.',
                                  purpose='Detect unauthorized package release.',
                                  data='Synthetic package and sealed policy.', priority='P0', version=1,
                                  primaryTestType='DATA',
                                  method=dict(name='SINGLE_EXECUTION', reason='State needs separate readback.',
                                              sourceRefs=['review:method']),
                                  requirementIds=['release_rule'], coreRiskIds=['unsafe_release'] if risk else [],
                                  executableRef='tests/test_business_obligations.py')
        return item

    def test_complete_inventory_tracks_current_case_and_unknown_to_pass(self):
        item = self.defined()
        value = self.scope([item], professional=self.professional())
        with self.assertRaises(ValueError):
            self.project(register_scope=value)
        initial = self.project(register_scope=value, review_witness='a' * 64)[0]
        self.assertEqual('NOT_VERIFIED', initial['verdict'])
        p = initial['professional']
        self.assertEqual('UNKNOWN', p['cases']['adjudicatedPass']['status'])
        self.assertEqual((0, 1), (p['requirements']['satisfaction']['numerator'],
                                  p['requirements']['satisfaction']['denominator']))
        self.assertEqual('NOT_VERIFIED', p['coreRisks']['items'][0]['status'])
        self.assertEqual(item['definition'], initial['obligations'][0]['definition'])
        _, passed = self.verify_pass(self.plan('pickup'))
        self.assertEqual('PASS', passed['verdict'])
        self.assertEqual((1, 1, 100.0), tuple(passed['professional']['requirements']['satisfaction'][key]
                                              for key in ('numerator', 'denominator', 'percent')))
        self.assertEqual('PASS', passed['professional']['coreRisks']['items'][0]['status'])
        self.assertEqual(1, passed['professional']['cases']['requiredCompletion']['numerator'])

    def test_uncovered_and_incomplete_denominators_cannot_claim_full_pass(self):
        item = self.defined()
        value = self.scope([item], professional=self.professional(uncovered=True))
        self.project(register_scope=value, review_witness='a' * 64)
        _, view = self.verify_pass(self.plan('pickup'))
        self.assertEqual('PARTIAL', view['verdict'])
        self.assertEqual('NOT_VERIFIED', view['professional']['requirements']['items'][1]['status'])
        self.assertEqual((0, 2), (view['professional']['requirements']['designCoverage']['numerator'],
                                  view['professional']['requirements']['designCoverage']['denominator']))
        first = view['scope']['pin']
        incomplete = self.scope([item], revision=2, previous=first,
                                professional=self.professional(complete=False, uncovered=True))
        with self.assertRaises(ValueError):
            self.project(register_scope=incomplete, review_witness='b' * 64)

    def test_empty_confirmed_high_risk_is_not_applicable_and_history_stays_honest(self):
        old = self.project(register_scope=self.scope([self.entry('pickup', 'C01')]))[0]
        self.assertNotIn('professional', old)
        _, passed = self.verify_pass(self.plan('pickup'))
        self.assertEqual('PASS', passed['verdict'])
        item = self.defined(risk=False)
        successor = self.scope([item], revision=2, previous=passed['scope']['pin'],
                               professional=self.professional(empty_risks=True))
        view = self.project(register_scope=successor, review_witness='b' * 64)[0]
        self.assertEqual('NOT_VERIFIED', view['verdict'])
        self.assertEqual('NOT_APPLICABLE', view['professional']['coreRisks']['verificationCoverage']['status'])
        self.assertEqual('NOT_VERIFIED', view['professional']['requirements']['items'][0]['status'])
        self.assertEqual(0, view['admittedCount'])
        self.assertEqual(1, len(view['history']))
        self.assertNotIn('definition', view['history'][0])
        self.assertNotIn('professional', view['scopeHistory'][0])
        self.assertEqual({'C01': 'UNKNOWN'}, view['scopeCaseChanges'])
        frozen = copy.deepcopy(self.state)
        corrupt = copy.deepcopy(successor)
        corrupt['professional']['requirements']['items'][0]['title'] = 'Different source claim'
        corrupt['revision'] = 3
        corrupt['previous'] = view['scope']['pin']
        with self.assertRaises(ValueError):
            self.project(register_scope=corrupt, review_witness='c' * 64)
        self.assertEqual(frozen, self.state)

    def test_candidate_bound_case_changes_preserve_prior_evidence(self):
        pickup = self.defined()
        first = self.project(register_scope=self.scope([pickup], professional=self.professional()),
                             review_witness='a' * 64)[0]
        self.assertEqual({'C01': 'FIRST_IN_MISSION'}, first['scopeCaseChanges'])
        _, passed = self.verify_pass(self.plan('pickup'))
        self.candidate = dict(commit='8' * 40, tree='9' * 40)
        unbound = self.project()[0]
        self.assertEqual({'C01': 'UNKNOWN'}, unbound['scopeCaseChanges'])
        parcel = self.defined('parcel')
        parcel['case']['id'] = 'C02'
        successor = self.scope([pickup, parcel], revision=2, previous=first['scope']['pin'],
                               professional=self.professional())
        bound = self.project(register_scope=successor, review_witness='b' * 64)[0]
        self.assertEqual({'C01': 'RETAINED', 'C02': 'FIRST_IN_MISSION'}, bound['scopeCaseChanges'])
        self.assertEqual(0, bound['admittedCount'])
        self.assertEqual(passed['obligations'][0]['admittedPins'][0], bound['history'][0]['receipts'][0]['pin'])
        self.assertEqual(first['scope']['pin'], bound['scopeHistory'][0]['pin'])

    def test_many_to_many_links_count_inventory_once_and_failure_is_adverse(self):
        pickup = self.defined()
        pickup['definition']['requirementIds'].append('handoff_rule')
        parcel = self.defined('parcel')
        parcel['case']['id'] = 'C02'
        value = self.scope([pickup, parcel], professional=self.professional(uncovered=True))
        self.project(register_scope=value, review_witness='a' * 64)
        self.verify_pass(self.plan('pickup'))
        plan = self.plan('parcel')
        challenge = self.project(freeze=plan)[0]['action']
        failed = self.project(verify=self.evidence(plan, challenge, good=False))[0]
        p = failed['professional']
        self.assertEqual('FAIL', failed['verdict'])
        self.assertEqual((0, 2), (p['requirements']['designCoverage']['numerator'],
                                  p['requirements']['designCoverage']['denominator']))
        self.assertEqual((2, 2), (p['requirements']['verificationCoverage']['numerator'],
                                  p['requirements']['verificationCoverage']['denominator']))
        self.assertEqual((1, 2), (p['requirements']['satisfaction']['numerator'],
                                  p['requirements']['satisfaction']['denominator']))
        self.assertEqual(['FAIL', 'PASS'], [row['status'] for row in p['requirements']['items']])
        self.assertEqual('FAIL', p['coreRisks']['items'][0]['status'])
        self.assertEqual(50.0, p['cases']['adjudicatedPass']['percent'])

    def test_missing_frozen_plan_fields_are_named_without_dropping_the_plan(self):
        item = self.defined()
        item.update(environment='ISOLATED',method='SINGLE_EXECUTION',prerequisites=[],dependencies=[],
                    steps=['Read the actual recorded state.'],evidenceRequirements=['Independent saved-state read.'],
                    oracle={'values': {'released': True}})
        for field in ('prerequisites','dependencies','steps','oracle','definition','method','environment','evidenceRequirements'):
            entry = copy.deepcopy(item)
            del entry[field]
            value = self.scope([entry], professional=self.professional(),frozenPlans={
                item['id']:dict(failWhen=['Result conflicts with policy.'],blockWhen=['Missing original record.'])})
            with self.subTest(field=field), self.assertRaisesRegex(ValueError,field):
                self.project(register_scope=value,review_witness='b'*64)

    def test_professional_definition_reuse_is_not_legacy_receipt_import(self):
        item = self.defined()
        item['reuse'] = dict(challenge='a' * 64, planDigest='b' * 64)
        request = self.scope([item], professional=self.professional())
        with self.assertRaisesRegex(ValueError, r'obligations\[0\].*reuse.*evidence'):
            self.project(register_scope=request, review_witness='c' * 64)
        self.assertEqual(0, self.project()[0]['admittedCount'])

    def test_design_coverage_requires_reviewed_executable_plan(self):
        item = self.defined()
        item.update(environment='ISOLATED', method='SINGLE_EXECUTION', prerequisites=[], dependencies=[],
                    steps=['Execute the named release and read the saved object.'],
                    evidenceRequirements=['Use the original output and an independent readback.'],
                    oracle={'values': {'released': True}})
        draft = self.project(register_scope=self.scope([item], professional=self.professional()),
                             review_witness='a' * 64)[0]
        self.assertEqual(0, draft['professional']['requirements']['designCoverage']['numerator'])
        reviewed = self.scope([item], revision=2, previous=draft['scope']['pin'],
                              professional=self.professional(),
                              frozenPlans={'pickup': dict(failWhen=['The saved release is unsealed.'],
                                                              blockWhen=['Independent readback is unavailable.'])})
        view = self.project(register_scope=reviewed, review_witness='b' * 64)[0]
        self.assertEqual((1, 1), (view['professional']['requirements']['designCoverage']['numerator'],
                                  view['professional']['requirements']['designCoverage']['denominator']))
        self.assertEqual('NOT_VERIFIED', view['professional']['requirements']['items'][0]['status'])

    def test_expiry_and_changed_candidate_do_not_count_prior_coverage(self):
        self.project(register_scope=self.scope([self.defined()], professional=self.professional()),
                     review_witness='a' * 64)
        self.verify_pass(self.plan('pickup'))
        self.clock += timedelta(seconds=61)
        expired = self.project()[0]
        self.assertEqual(0, expired['professional']['requirements']['verificationCoverage']['numerator'])
        self.assertEqual('NOT_VERIFIED', expired['professional']['requirements']['items'][0]['status'])
        self.candidate = dict(commit='8' * 40, tree='9' * 40)
        changed = self.project()[0]
        self.assertEqual('UNKNOWN', changed['professional']['requirements']['verificationCoverage']['status'])
        self.assertEqual('UNKNOWN', changed['professional']['cases']['requiredCompletion']['status'])
