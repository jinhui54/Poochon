"""Scope-ledger admission, exact candidate coverage and historical readback."""

import copy
from pathlib import Path
import unittest

import test_business_obligations as fixture


class MissionScopeTest(unittest.TestCase):
    setUp = fixture.ObligationTest.setUp
    write = fixture.ObligationTest.write
    project = fixture.ObligationTest.run_project
    plan = fixture.ObligationTest.plan
    evidence = fixture.ObligationTest.evidence

    def entry(self, key, case, status='REQUIRED', **details):
        frozen = self.plan(key)['obligation']
        objective = {key: frozen[key] for key in ('id', 'objective', 'risk', 'sourceRefs')}
        return dict(objective, scopeStatus=status, reason='Independent reviewer registered this scope.',
                    case=dict(id=case, type='API'), **details)

    def scope(self, entries, *, revision=1, previous=None, **details):
        return dict(v=1, target=self.candidate, request=self.request, design=self.design, revision=revision,
                    previous=previous, reason='The authorized Mission scope.', obligations=entries, **details)

    def verify_pass(self, plan):
        challenge = self.project(freeze=plan)[0]['action']
        result, _ = self.project(verify=self.evidence(plan, challenge, good=True))
        return challenge, result

    def _measurement_fixture(self, *, another_failure=False, same_case_failure=False):
        from datetime import timedelta

        old = self.scope([self.entry('pickup', 'C01')])
        if another_failure:
            old['obligations'].append(self.entry('parcel', 'C02'))
        self.project(register_scope=old)
        def admit(plan, good):
            previous_script = self.script
            self.script = plan['script']
            try:
                challenge = self.project(freeze=plan)[0]['action']
                receipt = self.evidence(plan, challenge, good=good)
                return self.project(verify=receipt)[0], receipt
            finally:
                self.script = previous_script

        first = self.plan('pickup', method='CONTROLLED_COMPARISON')
        first['script'] = self.write('measure-before.py', b'len(diagnostic_rows) == 0')
        first_view, _ = admit(first, False)
        failed_pin = first_view['action']['pin']
        self.clock += timedelta(seconds=1)
        if same_case_failure:
            other = self.plan('pickup', method='CONTROLLED_COMPARISON', rev=2)
            other['script'] = self.write('unrelated-failure.py', b'actual result still does not match')
            admit(other, False)
            self.clock += timedelta(seconds=1)
        revision = self.plan('pickup', method='CONTROLLED_COMPARISON', rev=3 if same_case_failure else 2)
        revision['script'] = self.write('measure-after.py', b'not any(row.executed for row in entries)')
        current, corrected = admit(revision, True)
        if another_failure:
            admit(self.plan('parcel', method='CONTROLLED_COMPARISON'), False)
        correction = dict(kind='TEST_MEASUREMENT_ERROR', obligation='pickup', failure=failed_pin,
                          replacement=current['action']['pin'], assertions=['变体 · released'],
                          reason='The measurement counted unexecuted diagnostic entries as releases.',
                          evidence=dict(originalScript='len(diagnostic_rows) == 0',
                                        replacementScript='not any(row.executed for row in entries)',
                                        primary='primary source extract for variant at actual named desk',
                                        independent='readback source extract for variant at actual named desk'))
        return dict(old, revision=2, previous=current['scope']['pin'],
                    measurementCorrections=[correction]), corrected

    def test_frozen_readback_distinguishes_json_boolean_and_integer(self):
        for index, (expected, altered) in enumerate(((True, 1), (False, 0), (1, True), (0, False))):
            with self.subTest(expected=expected, altered=altered):
                self.state = {'v': 1, 'runs': []}
                plan = self.plan('pickup', method='INDEPENDENT_READBACK')
                plan.update(steps=['Read the stored value.'], oracle=dict(values={'released': expected}))
                item = self.entry('pickup', 'C01', method='INDEPENDENT_READBACK',
                                  oracle=plan['oracle'], steps=plan['steps'], environment='ISOLATED',
                                  prerequisites=[], dependencies=[], evidenceRequirements=['Independent stored value.'])
                scope = self.scope([item], frozenPlans={'pickup': dict(failWhen=['Value or type differs.'],
                                                                      blockWhen=['No readable value.'])})
                view, _ = self.project(register_scope=scope, review_witness='a'*64)
                challenge = self.project(freeze=plan)[0]['action']
                failure = self.project(verify=self.evidence(plan, challenge, good=altered))[0]
                self.assertEqual('FAIL', failure['verdict'])
                saved = fixture.session.wire(self.state)
                changed = copy.deepcopy(plan)
                changed['oracle']['values']['released'] = altered
                changed['obligation']['revision'] = 2
                changed['script'] = self.write(f'new-reader-{index}.py', b'print("new measurement")')
                with self.assertRaises(ValueError):
                    self.project(freeze=changed)
                new_scope = dict(scope, revision=2, previous=view['scope']['pin'],
                                 obligations=[dict(item, oracle=changed['oracle'])])
                with self.assertRaises(ValueError):
                    self.project(register_scope=new_scope, review_witness='b'*64)
                self.assertFalse(fixture.obligations._same_measurement_requirement(
                    dict(plan=self.state['businessObligations'][0]['plan'], anchor={'source': plan['source']}),
                    dict(plan=dict(self.state['businessObligations'][0]['plan'], oracle=changed['oracle']),
                         anchor={'source': plan['source']})))
                self.assertEqual(saved, fixture.session.wire(self.state))
                self.assertEqual('FAIL', self.project()[0]['verdict'])

    def test_witnessed_measurement_correction_preserves_first_failure_and_recomputes(self):
        payload, replacement = self._measurement_fixture()
        old = copy.deepcopy(self.state)
        conflict = self.project()[0]
        self.assertEqual('FAIL', conflict['verdict'])
        self.assertEqual('CONFLICT', conflict['obligations'][0]['reason'])
        with self.assertRaises(ValueError):
            self.project(register_scope=payload)
        self.assertEqual(old, self.state)

        fixed, changed = self.project(register_scope=payload, review_witness='a' * 64)
        self.assertTrue(changed)
        self.assertEqual(old['businessObligations'], self.state['businessObligations'])
        self.assertEqual(old['scopeLedger'], self.state['scopeLedger'][:-1])
        self.assertEqual('PASS', fixed['verdict'])
        row, = fixed['obligations']
        self.assertEqual(['FAIL', 'PASS'], [proof['decision'] for proof in row['receipts']])
        self.assertEqual('MEASUREMENT_ERROR', row['receipts'][0]['disposition'])
        self.assertEqual('APPLIED', fixed['measurementCorrections'][0]['status'])
        self.assertEqual('UNCHANGED', self.project(register_scope=payload, review_witness='a' * 64)[0]['action']['status'])
        self.assertEqual('PASS', self.project()[0]['verdict'])
        self.assertEqual('FAIL', self.project(legacy_failed=True)[0]['verdict'])

        Path(replacement['proof']['raw']).write_bytes(b'Changed proof')
        pending = self.project()[0]
        self.assertEqual('FAIL', pending['verdict'])
        self.assertEqual('UNVERIFIED', pending['measurementCorrections'][0]['status'])
        self.assertNotIn('disposition', pending['obligations'][0]['receipts'][0])

    def test_correction_does_not_dismiss_another_required_failure_or_allow_reclassification(self):
        payload, _ = self._measurement_fixture(another_failure=True)
        approved, _ = self.project(register_scope=payload, review_witness='a' * 64)
        rows = {r['id']: r for r in approved['obligations']}
        self.assertEqual(('FAIL', 'PASS', 'FAIL'), (approved['verdict'], rows['pickup']['status'],
                                                   rows['parcel']['status']))
        removed = dict(self.state['scopeLedger'][-1]['scope'], revision=3, previous=approved['scope']['pin'])
        removed.pop('measurementCorrections')
        old = copy.deepcopy(self.state)
        with self.assertRaises(ValueError):
            self.project(register_scope=removed, review_witness='b' * 64)
        self.assertEqual(old, self.state)

    def test_correction_preserves_another_failure_on_the_same_obligation(self):
        from datetime import timedelta

        payload, _ = self._measurement_fixture(same_case_failure=True)
        fixed, _ = self.project(register_scope=payload, review_witness='a' * 64)
        row, = fixed['obligations']
        self.assertEqual(('FAIL', 'CONFLICT'), (fixed['verdict'], row['reason']))
        self.assertEqual(['FAIL', 'FAIL', 'PASS'], [item['decision'] for item in row['receipts']])
        self.assertEqual('MEASUREMENT_ERROR', row['receipts'][0]['disposition'])
        self.assertNotIn('disposition', row['receipts'][1])
        self.clock += timedelta(seconds=61)
        self.assertEqual('FAIL', self.project()[0]['verdict'])

    def test_measurement_correction_requires_unchanged_oracle_exact_excerpts_and_reviewer(self):
        payload, _ = self._measurement_fixture()
        original = copy.deepcopy(self.state)
        for field, value in (
            ('assertions', ['对照 · released']),
            ('replacement', 'f' * 64),
            ('evidence', dict(payload['measurementCorrections'][0]['evidence'], primary='This log line never existed.')),
            ('kind', 'ENVIRONMENT_ERROR'),
        ):
            rejected = copy.deepcopy(payload)
            rejected['measurementCorrections'][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.project(register_scope=rejected, review_witness='a' * 64)
            self.assertEqual(original, self.state)
        different = copy.deepcopy(payload)
        different['obligations'][0]['oracle'] = dict(values=dict(released=False))
        with self.assertRaises(ValueError):
            self.project(register_scope=different, review_witness='a' * 64)
        self.assertEqual(original, self.state)
        active = self.reviewer
        self.reviewer = self.operator
        with self.assertRaises(ValueError):
            self.project(register_scope=payload, review_witness='a' * 64)
        self.reviewer = 'replacement-reviewer'
        with self.assertRaises(ValueError):
            self.project(register_scope=payload, review_witness='a' * 64)
        self.reviewer = active
        self.assertEqual(original, self.state)

    def test_scope_and_freeze_name_unknown_environments_without_echo_or_default(self):
        for invalid in ('private_fixture_name', None, {}, 'isolated', 0):
            draft = self.scope([self.entry('pickup', 'C01'),
                                self.entry('parcel', 'C02', environment=invalid)])
            before = copy.deepcopy(draft)
            with self.subTest(invalid=invalid), self.assertRaisesRegex(
                    ValueError, r'obligations\[1\].*environment.*ISOLATED.*PRODUCTION') as error:
                self.project(register_scope=draft)
            self.assertNotIn('private_fixture_name', str(error.exception))
            self.assertEqual(before, draft)
            plan = self.plan('pickup')
            plan['obligation']['evidencePolicy']['environment'] = invalid
            with self.assertRaisesRegex(ValueError, r'evidencePolicy.environment.*ISOLATED.*PRODUCTION'):
                self.project(freeze=plan)
        for invalid in ('private_test_label', []):
            entry = self.entry('pickup', 'C03', method=invalid)
            with self.assertRaisesRegex(ValueError, r'obligations\[0\].*method') as error:
                self.project(register_scope=self.scope([entry]))
            self.assertNotIn('private_test_label', str(error.exception))
        self.assertEqual(0, self.project()[0]['admittedCount'])

    def test_required_verdict_discloses_optional_failure_without_absorbing_it(self):
        entries = [self.entry('pickup', 'C01'), self.entry('parcel', 'C02'),
                   self.entry('labels', 'C03', 'OPTIONAL')]
        self.project(register_scope=self.scope(entries))
        self.verify_pass(self.plan('pickup'))
        self.verify_pass(self.plan('parcel'))
        optional = self.plan('labels', required=False)
        challenge = self.project(freeze=optional)[0]['action']
        view = self.project(verify=self.evidence(optional, challenge, good=False))[0]
        self.assertEqual('PASS', view['verdict'])
        self.assertEqual('FAIL', next(row for row in view['obligations'] if row['id'] == 'labels')['status'])
        self.assertEqual('FAIL', self.project(legacy_failed=True)[0]['verdict'])

    def test_ready_unstarted_differs_from_attempted_expired(self):
        self.project(register_scope=self.scope([self.entry('pickup', 'C01')]))
        plan = self.plan('pickup')
        frozen = self.project(freeze=plan)[0]
        self.assertEqual(('NOT_RUN', 'READY_NOT_ATTEMPTED'),
                         (frozen['obligations'][0]['status'], frozen['obligations'][0]['reason']))
        self.verify_pass(plan)
        from datetime import timedelta
        self.clock += timedelta(seconds=61)
        expired = self.project()[0]['obligations'][0]
        self.assertEqual(('NOT_VERIFIED', 'EVIDENCE_EXPIRED'),
                         (expired['status'], expired['reason']))

    def test_scoped_future_observation_preserves_gate_and_failure(self):
        from datetime import timedelta
        self.project(register_scope=self.scope([self.entry('pickup', 'C01'),
                                                self.entry('parcel', 'C02', 'OPTIONAL')]))
        plan = self.plan('pickup')
        challenge = self.project(freeze=plan)[0]['action']
        proof = self.evidence(plan, challenge, good=True)
        admitted = self.project(verify=proof)[0]
        pin = admitted['obligations'][0]['receipts'][0]['pin']
        self.clock -= timedelta(seconds=2)
        skewed = self.project()[0]
        row = skewed['obligations'][0]
        self.assertEqual(('NOT_VERIFIED', 'EVIDENCE_CLOCK_SKEW', 'CLOCK_SKEW', 0),
                         (row['status'], row['reason'], row['receipts'][0]['evidenceState'],
                          skewed['admittedCount']))
        self.assertEqual(pin, row['receipts'][0]['pin'])
        self.clock += timedelta(seconds=2)
        self.assertEqual(('PASS', pin), (self.project()[0]['verdict'],
                                       self.project()[0]['obligations'][0]['receipts'][0]['pin']))

        # A recorded independent failure remains a failure across the same clock shift.
        failed_plan = self.plan('parcel', required=False)
        failure_challenge = self.project(freeze=failed_plan)[0]['action']
        self.project(verify=self.evidence(failed_plan, failure_challenge, good=False))
        self.clock -= timedelta(seconds=2)
        failure = next(row for row in self.project()[0]['obligations'] if row['id'] == 'parcel')
        self.assertEqual(('FAIL', 'ADMITTED_FAILURE', 'CLOCK_SKEW'),
                         (failure['status'], failure['reason'], failure['receipts'][0]['evidenceState']))

    def test_production_plan_freezes_before_execution_and_remains_blocked(self):
        entry=self.entry('pickup','C01',environment='PRODUCTION',method='SINGLE_EXECUTION',
                         prerequisites=[],dependencies=[],steps=['Read the current authorized result.'],
                         evidenceRequirements=['Use an authenticated original and independent readback.'],
                         oracle={'values':{'released':True}})
        plans={'pickup':dict(failWhen=['Trusted result does not confirm the release.'],
                             blockWhen=['No genuine authenticated independent reader.'])}
        value=self.scope([entry],frozenPlans=plans)
        with self.assertRaises(ValueError):
            self.project(register_scope=value)
        view,_=self.project(register_scope=value,review_witness='a'*64)
        row,=view['obligations']
        self.assertEqual(('BLOCKED','NOT_VERIFIED',0),(row['status'],view['verdict'],view['admittedCount']))
        self.assertNotIn('challenge',row)
        self.assertEqual(64,len(row['planFreeze']['pin']))
        wrong=dict(entry,oracle={'values':{'released':False}})
        with self.assertRaises(ValueError):
            self.project(register_scope=self.scope([wrong],revision=2,previous=view['scope']['pin'],
                frozenPlans=plans),review_witness='b'*64)
        runtime=dict(self.plan('pickup',environment='PRODUCTION'),steps=entry['steps'])
        challenge=self.project(freeze=runtime)[0]['action']
        with self.assertRaisesRegex(ValueError,'PRODUCTION_UNADMITTED'):
            self.project(verify=self.evidence(runtime,challenge,good=True))
        self.assertEqual(0,self.project()[0]['admittedCount'])

    def test_reviewed_root_requires_one_real_failure_pin(self):
        plan=self.plan('pickup',method='CONTROLLED_COMPARISON')
        anchor=self.project(freeze=plan)[0]['action']
        failed=self.project(verify=self.evidence(plan,anchor,good=False))[0]
        pin=failed['obligations'][0]['receipts'][0]['pin']
        self.candidate=dict(commit='8'*40,tree='9'*40)
        anchor,repaired=self.verify_pass(self.plan('pickup',method='CONTROLLED_COMPARISON'))
        entry=self.entry('pickup','C01',reuse=dict(challenge=anchor['challenge'],planDigest=repaired['obligations'][0]['planDigest']))
        finding=dict(id='unsealed_release',obligation='pickup',receipt=pin,title='Unsealed pickup',
                     cause='The negative comparison shows release without seal verification.')
        for rows in ([finding,dict(finding,id='duplicate_cause')],[dict(finding,receipt='f'*64)]):
            with self.assertRaises(ValueError):
                self.project(register_scope=self.scope([entry],findings=rows),review_witness='a'*64)
        view,_=self.project(register_scope=self.scope([entry],findings=[finding]),review_witness='a'*64)
        self.assertEqual('RESOLVED',view['findings'][0]['state'])
        self.assertEqual('FAIL',view['history'][0]['receipts'][0]['decision'])

    def test_full_denominator_precedes_scripts_and_replay_retains_first_native_witness(self):
        entries = [self.entry('pickup', 'C01'), self.entry('parcel', 'C02'),
                   self.entry('labels', 'C03', 'OPTIONAL'), self.entry('posting', 'C04', 'DEFERRED'),
                   self.entry('seals', 'C05', 'NOT_APPLICABLE')]
        value = self.scope(entries)
        view, changed = self.project(register_scope=value, review_witness='a' * 64)
        self.assertTrue(changed)
        self.assertFalse(view['openScope'])
        self.assertEqual((['parcel', 'pickup'], 0, 'NOT_VERIFIED'),
                         (view['declaredRequired'], view['admittedCount'], view['verdict']))
        self.assertEqual(['NOT_VERIFIED', 'NOT_VERIFIED', 'NOT_VERIFIED', 'DEFERRED', 'NOT_APPLICABLE'],
                         [row['status'] for row in view['obligations']])
        self.assertTrue(all(row['registered'] and 'challenge' not in row and 'script' not in row
                            for row in view['obligations']))
        self.assertEqual({'status', 'pin', 'revision'}, set(view['action']))
        self.assertNotIn('businessObligations', self.state)
        frozen = copy.deepcopy(self.state)
        replay, changed = self.project(register_scope=value, review_witness='b' * 64)
        self.assertFalse(changed)
        self.assertEqual('UNCHANGED', replay['action']['status'])
        self.assertEqual(view['scope'], replay['scope'])
        self.assertEqual('a' * 64, self.state['scopeLedger'][0]['reviewWitness'])
        self.assertEqual(frozen, self.state)

    def test_mutating_scope_cannot_drop_required_rename_or_reassign_a_case(self):
        pickup, labels = self.entry('pickup', 'C01'), self.entry('labels', 'C02', 'OPTIONAL')
        value = self.scope([pickup, labels])
        pin = self.project(register_scope=value)[0]['scope']['pin']
        frozen = copy.deepcopy(self.state)
        bad_values = {
            'duplicate obligation': [pickup, dict(pickup, case=dict(id='C99', type='API'))],
            'duplicate case': [pickup, self.entry('other', 'c01')],
            'shrink': [labels],
            'defer required': [dict(pickup, scopeStatus='DEFERRED'), labels],
            'rename case': [dict(pickup, case=dict(id='C12', type='API')), labels],
            'reassign case': [pickup, self.entry('other', 'C02')],
            'soften objective': [dict(pickup, objective='Any receipt is sufficient.'), labels],
            'self dependency': [dict(pickup, dependencies=[dict(id='pickup', kind='BUSINESS')])],
        }
        for name, entries in bad_values.items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.project(register_scope=self.scope(entries, revision=2, previous=pin))
            self.assertEqual(frozen, self.state)
        for key, wrong in dict(target=dict(commit='7' * 40, tree='8' * 40), request='c' * 64,
                               design='d' * 64, revision=3, previous='0' * 64).items():
            bad = dict(self.scope([pickup, labels], revision=2, previous=pin), **{key: wrong})
            with self.subTest(binding=key), self.assertRaises(ValueError):
                self.project(register_scope=bad)
        self.assertEqual(frozen, self.state)

    def test_only_explicit_registered_freeze_and_verified_proof_close_required_scope(self):
        dep = {'id': 'pickup', 'kind': 'BUSINESS'}
        original = self.scope([self.entry('pickup', 'C01'), self.entry('parcel', 'C02', dependencies=[dep])])
        self.project(register_scope=original)
        with self.assertRaises(ValueError):
            self.project(freeze=self.plan('unexpected'))
        with self.assertRaises(ValueError):
            self.project(freeze=self.plan('pickup', scope=['pickup']))
        malformed = self.plan('pickup')
        malformed['obligation']['applicability']['status'] = 'NOT_APPLICABLE'
        with self.assertRaises(ValueError):
            self.project(freeze=malformed)

        parcel = self.plan('parcel', deps=[dep])
        self.project(freeze=parcel)
        self.assertEqual('BLOCKED', self.project()[0]['obligations'][1]['status'])
        pickup = self.plan('pickup')
        challenge, view = self.verify_pass(pickup)
        self.assertEqual(('PARTIAL', 1), (view['verdict'], view['admittedCount']))
        first = view['obligations'][0]['receipts'][0]
        self.assertEqual((self.candidate, 1, challenge['challenge']),
                         (first['candidate'], first['revision'], first['challenge']))
        self.assertEqual([first['pin']], view['obligations'][0]['admittedPins'])
        _, view = self.verify_pass(parcel)
        self.assertEqual(('PASS', 2), (view['verdict'], view['admittedCount']))

    def test_unadmitted_isolated_reader_revision_preserves_scope_and_rejects_old_proof(self):
        plan = self.plan('pickup')
        registered = self.scope([self.entry('pickup', 'C01', oracle=plan['oracle'],
                                            method='SINGLE_EXECUTION', environment='ISOLATED')])
        pin = self.project(register_scope=registered)[0]['scope']['pin']
        first = self.project(freeze=plan)[0]['action']
        old = self.evidence(plan, first, good=True)
        original = copy.deepcopy(self.state)
        self.script = self.write('retaining.py', b'Distinct script preserving the independent readback')
        with self.assertRaises(ValueError):
            self.project(freeze=self.plan('pickup'))
        changed = self.plan('pickup', rev=2)
        changed['oracle']['values']['released'] = False
        with self.assertRaises(ValueError):
            self.project(freeze=changed)
        self.assertEqual(original, self.state)
        replacement = self.plan('pickup', rev=2)
        view, _ = self.project(freeze=replacement)
        second = view['action']
        self.assertNotEqual(first['challenge'], second['challenge'])
        self.assertEqual(first['challenge'], view['history'][0]['challenge'])
        self.assertEqual((pin, 'NOT_VERIFIED', 0), (view['scope']['pin'], view['verdict'], view['admittedCount']))
        before = copy.deepcopy(self.state)
        with self.assertRaises(ValueError):
            self.project(verify=old)
        self.assertEqual(before, self.state)
        current, _ = self.project(verify=self.evidence(replacement, second, good=True))
        self.assertEqual(('PASS', 1), (current['verdict'], current['admittedCount']))
        self.assertEqual(original['businessObligations'][0], self.state['businessObligations'][0])
        self.assertEqual(original['scopeLedger'], self.state['scopeLedger'])

    def test_candidate_revision_retests_and_cold_history_needs_original_bytes(self):
        entry = self.entry('pickup', 'C01')
        first = self.project(register_scope=self.scope([entry]))[0]['scope']
        _, old_view = self.verify_pass(self.plan('pickup'))
        old = old_view['obligations'][0]['receipts'][0]
        self.candidate = dict(commit='8' * 40, tree='9' * 40)
        unknown = self.project()[0]
        self.assertTrue(unknown['openScope'])
        self.assertFalse(unknown['scope']['candidateBound'])
        self.assertEqual(('NOT_VERIFIED', []),
                         (unknown['verdict'], unknown['obligations'][0]['admittedPins']))
        self.assertEqual('SCOPE_CANDIDATE_CHANGED', unknown['obligations'][0]['reason'])
        with self.assertRaises(ValueError):
            self.project(freeze=self.plan('pickup'))
        new = self.scope([entry], revision=2, previous=first['pin'])
        result = self.project(register_scope=new)[0]
        self.assertEqual(('NOT_VERIFIED', 0), (result['verdict'], result['admittedCount']))
        self.assertEqual(['pickup'], result['scopeHistory'][0]['declaredRequired'])
        history = result['history'][0]['receipts'][0]
        self.assertEqual((old['pin'], old['candidate'], 'HISTORICAL', old['checks']),
                         (history['pin'], history['candidate'], history['evidenceState'], history['checks']))
        Path(history['evidence'][0]['path']).write_bytes(b'Tampered after the old run')
        self.assertNotIn('checks', self.project()[0]['history'][0]['receipts'][0])
        _, view = self.verify_pass(self.plan('pickup'))
        self.assertEqual(('PASS', 1, self.candidate),
                         (view['verdict'], view['admittedCount'], view['obligations'][0]['receipts'][0]['candidate']))

    def test_explicit_required_comparison_survives_scope_revision(self):
        def disposition(status):
            return dict(status=status, reason='Reviewed original comparison.', sourceRefs=['request:pickup'])
        entries = [self.entry('pickup', 'C01')]
        first = self.project(register_scope=self.scope(entries, legacyDisposition=disposition('REQUIRED')))[0]['scope']
        before = copy.deepcopy(self.state)
        for value in (None, disposition('NOT_APPLICABLE'), disposition('DEFERRED')):
            successor = self.scope(entries, revision=2, previous=first['pin'], legacyDisposition=value)
            with self.subTest(disposition=value), self.assertRaises(ValueError):
                self.project(register_scope=successor)
            self.assertEqual(before, self.state)
        successor = self.scope(entries, revision=2, previous=first['pin'], legacyDisposition=disposition('REQUIRED'))
        self.assertTrue(self.project(register_scope=successor)[1])

    def test_missing_plan_is_only_satisfied_if_no_explicit_comparison_is_required(self):
        import session
        disposition = dict(status='REQUIRED', reason='Original comparison remains required.', sourceRefs=['request:pickup'])
        self.project(register_scope=self.scope([self.entry('pickup', 'C01')], legacyDisposition=disposition))
        _, view = self.verify_pass(self.plan('pickup'))
        for status, outcome, complete in [('NONE', 'PARTIAL', False), ('OPEN', 'PARTIAL', False),
                                          ('FAIL', 'FAIL', True), ('PASS', 'PASS', True)]:
            comparison = dict(status=status)
            decision = session.assurance_verdict(view, comparison)
            handoff = session.assurance_handoff(dict(candidate=self.candidate, missionVerdict=decision), view, comparison)
            self.assertEqual((outcome, complete), (decision, handoff['state'] == 'COMPLETED'))
            if not complete:
                self.assertIn('original comparison', handoff['nextAction'])
        standalone = copy.deepcopy(view)
        standalone['scope']['legacyDisposition'] = None
        self.assertEqual('PASS', session.assurance_verdict(standalone, dict(status='NONE')))

    def test_known_legacy_failure_dominates_explicit_disposition(self):
        disposition = dict(status='NOT_APPLICABLE', reason='The old comparison is no longer in intended scope.',
                           sourceRefs=['request:pickup'])
        value = self.scope([self.entry('pickup', 'C01')], legacyDisposition=disposition)
        self.project(register_scope=value, legacy_failed=True)
        _, view = self.verify_pass(self.plan('pickup'))
        self.assertEqual('PASS', view['verdict'])
        failing = self.project(legacy_failed=True)[0]
        self.assertEqual(('FAIL', disposition, 'PASS'), (failing['verdict'], failing['scope']['legacyDisposition'],
                                                        failing['obligations'][0]['status']))

    def test_existing_fresh_proof_requires_explicit_same_candidate_adoption(self):
        challenge, old_view = self.verify_pass(self.plan('pickup', scope=['pickup']))
        original = copy.deepcopy(self.state)
        old = old_view['obligations'][0]
        reuse = dict(challenge=challenge['challenge'], planDigest=old['planDigest'])
        parcel = self.entry('parcel', 'C02')
        value = self.scope([self.entry('pickup', 'C01'), parcel])
        unadopted = self.project(register_scope=value)[0]
        self.assertEqual(('NOT_VERIFIED', 0), (unadopted['verdict'], unadopted['admittedCount']))
        pin = unadopted['scope']['pin']
        with self.assertRaises(ValueError):
            self.project(register_scope=self.scope([self.entry('pickup', 'C01'), dict(parcel, reuse=reuse)],
                                                  revision=2, previous=pin))
        adopted_entry = self.entry('pickup', 'C01', reuse=reuse)
        with self.assertRaises(ValueError):
            mismatched = dict(adopted_entry, oracle={'values': {'released': False}})
            self.project(register_scope=self.scope([mismatched, parcel], revision=2, previous=pin))
        result = self.project(register_scope=self.scope([adopted_entry, parcel], revision=2, previous=pin))[0]
        self.assertEqual(('PARTIAL', 1), (result['verdict'], result['admittedCount']))
        admitted = result['obligations'][0]['receipts'][0]
        self.assertEqual(old['receipts'][0]['pin'], admitted['pin'])
        self.assertEqual(challenge['challenge'], admitted['challenge'])
        self.assertEqual(original['businessObligations'], self.state['businessObligations'])
        self.candidate = dict(commit='8' * 40, tree='9' * 40)
        with self.assertRaises(ValueError):
            self.project(register_scope=self.scope([adopted_entry, parcel], revision=3, previous=result['scope']['pin']))
        self.assertEqual(0, self.project()[0]['admittedCount'])

    def test_unregistered_candidate_new_obligation_revision_keeps_old_pin_as_history(self):
        _, first = self.verify_pass(self.plan('pickup', scope=['pickup']))
        old_pin = first['obligations'][0]['admittedPins'][0]
        next_plan = self.plan('pickup', scope=['pickup'], rev=2)
        revised = self.project(freeze=next_plan)[0]['obligations'][0]
        self.assertEqual(('NOT_VERIFIED', []), (revised['status'], revised['admittedPins']))
        self.assertEqual([old_pin], [receipt['pin'] for receipt in revised['receipts']])

    def test_reused_plan_maps_older_candidate_without_adopting_its_failure(self):
        first = self.plan('pickup')
        action = self.project(freeze=first)[0]['action']
        old_proof = self.evidence(first, action, good=False)
        self.assertEqual('FAIL', self.project(verify=old_proof)[0]['verdict'])
        self.candidate = dict(commit='8' * 40, tree='9' * 40)
        action, repaired = self.verify_pass(self.plan('pickup'))
        current = repaired['obligations'][0]
        case = self.entry('pickup', 'C01', reuse=dict(challenge=action['challenge'], planDigest=current['planDigest']))
        registered = self.project(register_scope=self.scope([case]))[0]
        historical, = registered['history']
        self.assertEqual(('PASS', 'C01', 'MATCHED_FROZEN_PLAN', 'FAIL', 'HISTORICAL'),
                         (registered['verdict'], historical['case']['id'], historical['caseMapping']['kind'],
                          historical['receipts'][0]['decision'], historical['receipts'][0]['evidenceState']))
