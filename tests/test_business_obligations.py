"""Protocol guard regressions using isolated synthetic artifacts."""

import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'poochon'))
import obligations
import session
from display import render_current_quality, render_obligation_artifact


class ObligationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='obligations-test-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.candidate = dict(commit='1' * 40, tree='2' * 40)
        self.request = '3' * 64
        self.design = '4' * 64
        self.reviewer = 'independent-reviewer'
        self.operator = 'developer-session'
        self.state = {'v': 1, 'runs': [{'preserve': 'original-base'}]}
        self.clock = datetime(2030, 1, 10, 9, tzinfo=timezone.utc)
        def now(tz):
            return self.clock.astimezone(tz)

        fake = patch.object(session, 'datetime')
        self.addCleanup(fake.stop)
        clock = fake.start()
        clock.now.side_effect = now
        clock.fromisoformat.side_effect = datetime.fromisoformat
        self.script = self.write('probe.py', b'Local test script bytes')
        self.source = self.write('policy.txt', b'Only a sealed box can be released.')
        self.index = 0

    def write(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        return str(path)

    def run_project(self, **kwargs):
        def current(**checks):
            self.assertTrue(checks['clean'])
            return self.candidate
        return obligations.project(self.state, self.candidate, self.request, self.design, self.reviewer,
                                   current, operator=self.operator, **kwargs)

    def plan(self, key, *, method='SINGLE_EXECUTION', rev=1, required=True, deps=None, scope=None,
             environment='ISOLATED'):
        evidence = obligations.METHODS[method]
        expect = {'INDEPENDENT_READBACK': dict(values={'released': True}),
                  'SEMANTIC_REVIEW': dict(claims={'sealed_only': True}),
                  'INDEPENDENT_RERUN': dict(control={'released': True}, variant={'released': False})}
        result = dict(v=1, target=self.candidate, request=self.request, design=self.design,
                      source=dict(file='policy.txt', sha256=session.snapshot(self.source)['sha256'],
                                  answer='The frozen library policy defines the authorized release.'),
                      script=self.script, oracle=expect[evidence],
                      obligation=dict(id=key, revision=rev, objective='Release the prepared object.',
                                      risk='Wrongly authorize a pickup.', scope='Named library fixture only.',
                                      applicability=dict(status='APPLICABLE', reason='The pickup desk is in scope.'),
                                      sourceRefs=['request:pickup', 'baseline:policy.txt'], prerequisites=[],
                                      dependencies=deps or [], required=required, method=method,
                                      evidencePolicy=dict(environment=environment, evidence=evidence, maxAgeSeconds=60)))
        if evidence == 'SEMANTIC_REVIEW':
            result['sourceArtifact'] = self.source
        if scope:
            result['requiredObligations'] = scope
        return result

    def evidence(self, plan, action, *, good, same_actor=False, same_context=False, wrong_object=False):
        self.index += 1
        stamp = self.index
        challenge = action['challenge']
        method = plan['obligation']['evidencePolicy']['evidence']
        label = lambda name: f'{stamp}-{name}'
        obj = 'object-pickup-17'
        if method == 'INDEPENDENT_READBACK':
            record = dict(v=1, challenge=challenge, objectRef=obj, values=dict(released=good))
            raw = self.write(label('primary.stdout'), b'Stored named pickup in isolated fixture\n'
                             + obligations.OBSERVATION + session.wire(record))
            alternate = dict(record, objectRef='other-object') if wrong_object else record
            readback = self.write(label('readback.stdout'), b'Cold query loaded named pickup state\n'
                                  + obligations.READBACK + session.wire(alternate))
        elif method == 'SEMANTIC_REVIEW':
            raw = self.write(label('primary'), b'The handbook allows release only after the seal is checked.')
            item = dict(supported=good, outputQuote='after the seal is checked', sourceQuote='a sealed box',
                        counterevidence='Checked the open-box counterexample.',
                        reason='The conclusion follows the specific seal rule in the source.')
            record = dict(v=1, challenge=challenge, objectRef=obj, claims={'sealed_only': item})
            readback = self.write(label('readback'), session.wire(record))
        else:
            branches = dict(control=dict(released=True), variant=dict(released=not good))
            def produce(role, marker):
                excerpts = [f'{role} source extract for {branch} at actual named desk' for branch in branches]
                data = b'\n'.join(excerpt.encode() + b'\n' + marker + session.wire(
                    dict(v=1, challenge=challenge, branch=branch, values=values))
                    for (branch, values), excerpt in zip(branches.items(), excerpts))
                return self.write(label(role), data), excerpts
            raw, raw_lines = produce('primary', obligations.OBSERVATION)
            readback, replay_lines = produce('readback', obligations.READBACK)
            observed = self.write(label('observed'), session.wire(
                dict(v=1, challenge=challenge, observations=branches)))
        run = {}
        for index, (kind, path) in enumerate((('primary', raw), ('readback', readback))):
            actor = self.operator if index == 0 or same_actor else self.reviewer
            context = 'primary-process' if index == 0 or same_context else 'independent-process'
            start = (self.clock + timedelta(seconds=index * 2 + 1)).isoformat()
            finish = (self.clock + timedelta(seconds=index * 2 + 2)).isoformat()
            row = dict(v=1, challenge=challenge, candidate=self.candidate['commit'], tree=self.candidate['tree'],
                       scriptSha256=session.snapshot(self.script)['sha256'], command=f'python3 {self.script} {challenge}',
                       startedAt=start, finishedAt=finish, exitCode=0, outputSha256=session.snapshot(path)['sha256'],
                       actor=actor, context=context, kind='EXECUTE' if index == 0 else method,
                       environment='ISOLATED', objectRef=obj)
            run[kind] = self.write(label(kind + '.json'), session.wire(row))
            if index == 0:
                execution = {key: row[key] for key in ('command', 'startedAt', 'finishedAt', 'exitCode')}
        self.clock += timedelta(seconds=5)
        proof = dict(raw=raw, execution=execution, runs=run, review='Independent native reviewer examined both artifacts.',
                     gaps='Business action is only proven on the isolated fixture.')
        if method == 'INDEPENDENT_RERUN':
            proof['observations'] = observed
            execution.update(replay=readback, count=2, extracts={
                branch: [raw_lines[i], replay_lines[i]] for i, branch in enumerate(branches)})
        else:
            proof['readback'] = readback
        return dict(v=1, challenge=challenge, proof=proof)

    def completed_failure(self, submitted, *, readback_code=0, primary_code=1):
        proof = submitted['proof']
        codes = dict(primary=primary_code, readback=readback_code)
        for role, raw_key in (('primary', 'raw'), ('readback',
                             'observations' if 'observations' in proof else 'readback')):
            if role == 'readback' and raw_key == 'observations':
                raw_key = 'replay'
                path = Path(proof['execution']['replay'])
            else:
                path = Path(proof[raw_key])
            record = dict(v=1, challenge=submitted['challenge'], completed=True,
                          businessStatus='FAIL', exitCode=codes[role])
            path.write_bytes(path.read_bytes().rstrip(b'\n') + b'\nPOOCHON_COMPLETION '
                             + session.wire(record) + b'\n')
            receipt = Path(proof['runs'][role])
            run = json.loads(receipt.read_bytes())
            run['exitCode'] = codes[role]
            run['outputSha256'] = session.snapshot(str(path))['sha256']
            receipt.write_bytes(session.wire(run))
        proof['execution']['exitCode'] = primary_code
        return submitted

    def test_guidance_distinguishes_form_fields_from_original_receipts(self):
        plan = self.plan('missing_field')
        for path, value in [('obligation.scope', None), ('source.answer', 'short'),
                            ('obligation.evidencePolicy.maxAgeSeconds', 0),
                            ('obligation.evidencePolicy.evidence', 'private_label')]:
            invalid = copy.deepcopy(plan)
            part = invalid
            keys = path.split('.')
            for key in keys[:-1]:
                part = part[key]
            part[keys[-1]] = value
            original = copy.deepcopy(self.state)
            with self.assertRaisesRegex(session.ReviewInputError, path) as failure:
                self.run_project(freeze=invalid)
            self.assertNotIn('private_label', str(failure.exception))
            self.assertEqual(original, self.state)
        action = self.run_project(freeze=plan)[0]['action']
        good = self.evidence(plan, action, good=True)
        for section, key in [(None, 'gaps'), ('runs', 'primary'), ('execution', 'startedAt')]:
            invalid = copy.deepcopy(good)
            form = invalid['proof']
            del (form[section] if section else form)[key]
            original = copy.deepcopy(self.state)
            with self.assertRaisesRegex(session.ReviewInputError, key):
                self.run_project(verify=invalid)
            self.assertEqual(original, self.state)
        self.assertTrue(self.run_project(verify=good)[1])
        self.assertEqual('PASS', self.run_project()[0]['obligations'][-1]['status'])

    def test_completed_business_failure_is_distinct_from_broken_execution(self):
        for method in ('SINGLE_EXECUTION', 'CONTROLLED_COMPARISON'):
            with self.subTest(method=method):
                plan = self.plan('failed_' + method.lower(), method=method)
                action = self.run_project(freeze=plan)[0]['action']
                valid = self.completed_failure(self.evidence(plan, action, good=False))
                view, changed = self.run_project(verify=valid)
                self.assertTrue(changed)
                self.assertEqual('FAIL', view['obligations'][-1]['status'])
                self.assertEqual('FAIL', self.run_project()[0]['obligations'][-1]['status'])
                pinned = self.state['businessObligations'][-1]['proofs'][-1]['proof']
                self.assertEqual(1, pinned['execution']['exitCode'])
                self.assertEqual(1, json.loads(Path(pinned['runs']['primary']['path']).read_bytes())['exitCode'])

                for scenario in ('missing_completion', 'unknown_code', 'readback_mismatch', 'success_as_failure'):
                    with self.subTest(scenario=scenario):
                        candidate = self.completed_failure(self.evidence(plan, action,
                                                                          good=scenario == 'success_as_failure'))
                        if scenario == 'missing_completion':
                            path = Path(candidate['proof']['raw'])
                            path.write_bytes(path.read_bytes().split(b'POOCHON_COMPLETION ')[0])
                            receipt = Path(candidate['proof']['runs']['primary'])
                            run = json.loads(receipt.read_bytes())
                            run['outputSha256'] = session.snapshot(str(path))['sha256']
                            receipt.write_bytes(session.wire(run))
                        elif scenario == 'unknown_code':
                            candidate['proof']['execution']['exitCode'] = 7
                            receipt = Path(candidate['proof']['runs']['primary'])
                            run = json.loads(receipt.read_bytes())
                            run['exitCode'] = 7
                            receipt.write_bytes(session.wire(run))
                        elif scenario == 'readback_mismatch':
                            receipt = Path(candidate['proof']['runs']['readback'])
                            run = json.loads(receipt.read_bytes())
                            run['exitCode'] = 1
                            receipt.write_bytes(session.wire(run))
                        before = copy.deepcopy(self.state)
                        with self.assertRaises(ValueError):
                            self.run_project(verify=candidate)
                        self.assertEqual(before, self.state)

    def test_fast_receipts_keep_real_timing_and_reject_an_unordered_pair(self):
        import json
        for index, (method, role) in enumerate((
                ('SINGLE_EXECUTION', 'primary'), ('CONTROLLED_COMPARISON', 'readback'),
                ('SEMANTIC_REVIEW', 'readback'))):
            with self.subTest(method=method, role=role):
                plan = self.plan('handover_' + str(index), method=method)
                action = self.run_project(freeze=plan)[0]['action']
                bad = self.evidence(plan, action, good=True)
                payload = bad['proof']
                path = Path(payload['runs'][role])
                stamp = json.loads(path.read_bytes())
                stamp['finishedAt'] = stamp['startedAt']
                path.write_bytes(session.wire(stamp))
                if role == 'primary':
                    payload['execution']['finishedAt'] = stamp['finishedAt']
                previous = copy.deepcopy(self.state)
                with self.assertRaisesRegex(ValueError, '^' + role.upper() + '_RUN_TIMES_EQUAL$'):
                    self.run_project(verify=bad)
                self.assertEqual(previous, self.state)
                self.assertEqual(path.read_bytes(), session.wire(stamp))
                fresh = self.evidence(plan, action, good=True)
                proof = fresh['proof']
                # Both processes can be short. The next may start exactly when the first ends.
                start = self.clock - timedelta(seconds=2)
                for side, ref in sorted(proof['runs'].items()):
                    data = json.loads(Path(ref).read_bytes())
                    data['startedAt'] = start.isoformat()
                    start += timedelta(microseconds=1)
                    data['finishedAt'] = start.isoformat()
                    Path(ref).write_bytes(session.wire(data))
                    if side == 'primary':
                        proof['execution'].update(startedAt=data['startedAt'], finishedAt=data['finishedAt'])
                result, changed = self.run_project(verify=fresh)
                self.assertTrue(changed)
                self.assertEqual('PASS', result['action']['decision'])
                self.assertEqual(path.read_bytes(), session.wire(stamp))

    def test_independent_obligations_and_failure_dominance(self):
        plan = self.plan('pickup', scope=['pickup', 'parcel'])
        first = self.run_project(freeze=plan)[0]['action']
        fresh = self.evidence(plan, first, good=True)
        view, changed = self.run_project(verify=fresh)
        self.assertTrue(changed)
        self.assertEqual(('PARTIAL', 1), (view['verdict'], view['admittedCount']))
        self.assertEqual(['parcel', 'pickup'], view['declaredRequired'])
        artifacts = session.obligation_artifacts(self.root, {'mission':'local-report-fixture','original':'Check the pickup.'},
                                                  self.candidate, view)
        report = render_current_quality(dict(status='DESIGN_RECEIVED', verdict='PARTIAL',
                                             scopedVerdict='NOT_VERIFIED', reviewer=self.reviewer,
                                             businessObligations=view))
        self.assertIn('confirm the remaining required cases and dependencies', report)
        self.assertIn('Full acceptance scope is unconfirmed', report)
        self.assertIn('Required cases without a registered plan</h3><ul class="lines"><li>parcel', report)
        self.assertIn('Independent evidence admitted', report)
        self.assertIn('Execution challenge to evidence admission</dt><dd>Release the prepared object. · 5.000 seconds', report)
        self.assertNotIn('Required scope is recorded for the candidate', report)
        evidence = Path(artifacts['EXECUTION_EVIDENCE']['path']).read_text()
        for key in ('raw','readback'):
            self.assertIn(f'href="{Path(fresh["proof"][key]).as_uri()}"', evidence)
        unchanged = self.run_project(verify=fresh)
        self.assertEqual(('UNCHANGED', False), (unchanged[0]['action']['status'], unchanged[1]))

        second_plan = self.plan('parcel', method='CONTROLLED_COMPARISON')
        second = self.run_project(freeze=second_plan)[0]['action']
        first_fail = self.evidence(second_plan, second, good=False)
        self.assertEqual('FAIL', self.run_project(verify=first_fail)[0]['verdict'])
        passing = self.evidence(second_plan, second, good=True)
        view = self.run_project(verify=passing)[0]
        self.assertEqual('FAIL', view['verdict'])
        self.assertEqual('CONFLICT', view['obligations'][-1]['reason'])
        self.assertEqual([{'preserve': 'original-base'}], self.state['runs'])

    def test_proof_authority_dependencies_and_invalidation(self):
        parent = self.plan('pickup', method='SEMANTIC_REVIEW')
        child = self.plan('parcel', deps=[dict(id='pickup', kind='EVIDENCE')])
        with self.assertRaises(ValueError):
            self.run_project(freeze=child)
        action = self.run_project(freeze=parent)[0]['action']
        view = self.run_project(freeze=child)[0]
        self.assertEqual('BLOCKED', view['obligations'][-1]['status'])
        before = copy.deepcopy(self.state)
        cycle = self.plan('pickup', rev=2, deps=[dict(id='parcel', kind='BUSINESS')])
        with self.assertRaises(ValueError):
            self.run_project(freeze=cycle)
        invalid = self.evidence(parent, action, good=True, same_actor=True)
        with self.assertRaises(ValueError):
            self.run_project(verify=invalid)
        invalid = self.evidence(parent, action, good=True, same_context=True)
        with self.assertRaises(ValueError):
            self.run_project(verify=invalid)
        self.assertEqual(before, self.state)

        receipt = self.evidence(parent, action, good=True)
        view = self.run_project(verify=receipt)[0]
        self.assertEqual(['PASS', 'NOT_VERIFIED'], [row['status'] for row in view['obligations']])
        Path(receipt['proof']['raw']).write_bytes(b'Altered output')
        view = self.run_project()[0]
        self.assertEqual(['NOT_VERIFIED', 'BLOCKED'], [row['status'] for row in view['obligations']])
        self.assertEqual('EVIDENCE_INVALIDATED', view['obligations'][0]['reason'])
        view = self.run_project(freeze=self.plan('extra', required=False))[0]
        report = render_current_quality(dict(status='AWAITING_LOCAL_DESIGN', businessObligations=view))
        self.assertIn('Required · <span class="pending">Blocked', report)
        self.assertIn('Optional · <span class="pending">No formal execution evidence yet', report)
        self.assertNotIn('Explicitly deferred', report)

    def test_retained_native_rerun_conflict_survives_cold_read(self):
        mission = self.root / 'mission'
        mission.mkdir(mode=0o700)
        plan = self.plan('pickup', method='CONTROLLED_COMPARISON', scope=['pickup'])
        action = self.run_project(freeze=plan, evidence_folder=mission)[0]['action']
        script = self.state['businessObligations'][0]['anchor']['script']
        frozen_copy = mission / ('originals-' + action['challenge']) / ('evidence-' + script['sha256'] + '.py')
        self.assertEqual(Path(script['path']).read_bytes(), frozen_copy.read_bytes())
        self.assertEqual([], self.state['businessObligations'][0]['proofs'])
        for correct in (False, True):
            submitted = self.evidence(plan, action, good=correct)
            self.run_project(verify=submitted, evidence_folder=mission)

        row, = self.state['businessObligations']
        anchor = row['anchor']
        refs = [anchor['script'], *(ref for receipt in row['proofs']
                                     for ref in obligations._proof_refs(receipt['proof']))]
        directory = mission / ('originals-' + action['challenge'])
        for ref in refs:
            original = Path(ref['path'])
            retained = directory / ('evidence-' + ref['sha256'] + original.suffix)
            self.assertEqual(retained.read_bytes(), original.read_bytes())
        original_ledger = session.wire(self.state)
        ledger = mission / 'runs.json'
        session.save(ledger, original_ledger)
        for path in {Path(ref['path']) for ref in refs}:
            path.unlink()
        self.state = session.mission_record(ledger, 1048576)

        view, changed = self.run_project(evidence_folder=mission)
        obligation, = view['obligations']
        self.assertEqual(('FAIL', 'CONFLICT', False), (view['verdict'], obligation['reason'], changed))
        self.assertEqual(['ADMITTED', 'ADMITTED'], [receipt['evidenceState'] for receipt in obligation['receipts']])
        self.assertEqual(original_ledger, ledger.read_bytes())
        self.assertEqual(original_ledger, session.wire(self.state))
        anchors = {receipt['pin']: anchor for receipt in row['proofs']}
        evidence = session.obligation_artifacts(
            mission, {'mission': 'local-report-fixture', 'original': 'Check the pickup.'},
            self.candidate, view, evidence_anchors=anchors)['EXECUTION_EVIDENCE']
        run_ref = row['proofs'][0]['proof']['runs']['primary']
        link = directory / ('evidence-' + run_ref['sha256'] + '.json')
        self.assertIn(link.as_uri(), Path(evidence['path']).read_text())

        self.clock += timedelta(seconds=61)
        view, _ = self.run_project(evidence_folder=mission)
        self.assertEqual('FAIL', view['verdict'])
        self.assertEqual(['EXPIRED', 'EXPIRED'],
                         [receipt['evidenceState'] for receipt in view['obligations'][0]['receipts']])

    def test_existing_archive_requires_pinned_bytes_and_same_private_challenge(self):
        mission = self.root / 'mission'
        mission.mkdir(mode=0o700)
        plan = self.plan('pickup', method='SEMANTIC_REVIEW', scope=['pickup'])
        action = self.run_project(freeze=plan)[0]['action']
        submitted = self.evidence(plan, action, good=True)
        self.run_project(verify=submitted)
        row, = self.state['businessObligations']
        anchor = row['anchor']
        proof, = row['proofs']
        refs = [anchor['script'], anchor['sourceArtifact'], *obligations._proof_refs(proof['proof'])]
        directory = Path(session.evidence_location(mission, action['challenge'], create=True)['directory'])
        for ref in refs:
            path = Path(ref['path'])
            session.save(directory / path.name, path.read_bytes())
        before = session.wire(self.state)
        raw = Path(submitted['proof']['raw'])
        raw.write_bytes(b'The live original changed.')

        def verdict():
            return self.run_project(evidence_folder=mission)[0]['verdict']

        self.assertEqual('NOT_VERIFIED', verdict())
        for ref in refs:
            Path(ref['path']).unlink()
        self.assertEqual('PASS', verdict())
        archived = directory / raw.name
        original = archived.read_bytes()
        archived.chmod(0o644)
        self.assertEqual('NOT_VERIFIED', verdict())
        archived.chmod(0o600)
        archived.write_bytes(b'Changed archived bytes.')
        self.assertEqual('NOT_VERIFIED', verdict())
        wrong = Path(session.evidence_location(mission, '0' * 64, create=True)['directory']) / raw.name
        session.save(wrong, original)
        archived.unlink()
        self.assertEqual('NOT_VERIFIED', verdict())
        archived.symlink_to(wrong)
        self.assertEqual('NOT_VERIFIED', verdict())
        self.assertEqual(before, session.wire(self.state))

    def test_candidate_reviewer_expiry_and_production_do_not_inherit_pass(self):
        production = self.plan('live_action', environment='PRODUCTION')
        action = self.run_project(freeze=production)[0]['action']
        ready = self.evidence(production, action, good=True)
        with self.assertRaisesRegex(ValueError, 'PRODUCTION_UNADMITTED'):
            self.run_project(verify=ready)
        local = self.plan('pickup')
        action = self.run_project(freeze=local)[0]['action']
        receipt = self.evidence(local, action, good=True, wrong_object=True)
        with self.assertRaises(ValueError):
            self.run_project(verify=receipt)
        receipt = self.evidence(local, action, good=True)
        old_reviewer, self.reviewer = self.reviewer, 'new-independent-reviewer'
        before = copy.deepcopy(self.state)
        with self.assertRaises(ValueError):
            self.run_project(verify=receipt)
        self.assertEqual(before, self.state)
        self.reviewer = old_reviewer
        self.assertEqual('PARTIAL', self.run_project(verify=receipt)[0]['verdict'])
        self.clock += timedelta(seconds=61)
        self.assertEqual('EVIDENCE_EXPIRED', self.run_project()[0]['obligations'][-1]['reason'])
        self.candidate = dict(commit='5' * 40, tree='6' * 40)
        view = self.run_project()[0]
        self.assertEqual(('NOT_VERIFIED', 2), (view['verdict'], len(view['history'])))
        with self.assertRaises(ValueError):
            self.run_project(verify=receipt)


    def test_closed_scope_and_stale_challenge_renewal(self):
        plan = self.plan('pickup', method='CONTROLLED_COMPARISON', scope=['pickup'])
        first = self.run_project(freeze=plan)[0]['action']
        initial = self.evidence(plan, first, good=True)
        self.assertEqual('PASS', self.run_project(verify=initial)[0]['verdict'])
        self.clock += timedelta(seconds=61)
        self.assertEqual('NOT_VERIFIED', self.run_project()[0]['verdict'])
        renewed = self.run_project(freeze=plan)[0]['action']
        self.assertEqual('FROZEN', renewed['status'])
        self.assertNotEqual(first['challenge'], renewed['challenge'])
        with self.assertRaises(ValueError):
            self.run_project(verify=initial)
        replacement = self.evidence(plan, renewed, good=True)
        view = self.run_project(verify=replacement)[0]
        self.assertEqual(('PASS', 1, False), (view['verdict'], view['admittedCount'], view['openScope']))
        self.assertEqual(['EXPIRED', 'ADMITTED'], [row['evidenceState']
                                                 for row in view['obligations'][0]['receipts']])

    def test_future_observation_is_not_called_expired_and_recovers_by_cold_read(self):
        plan = self.plan('pickup', scope=['pickup'])
        challenge = self.run_project(freeze=plan)[0]['action']
        proof = self.evidence(plan, challenge, good=True)
        accepted = self.run_project(verify=proof)[0]
        original = accepted['obligations'][0]['receipts'][0]
        self.clock -= timedelta(seconds=2)
        skewed = self.run_project()[0]
        row = skewed['obligations'][0]
        self.assertEqual(('NOT_VERIFIED', 'NOT_VERIFIED', 'EVIDENCE_CLOCK_SKEW', 'CLOCK_SKEW'),
                         (skewed['verdict'], row['status'], row['reason'], row['receipts'][0]['evidenceState']))
        self.assertEqual((original['pin'], original['observedAt']),
                         (row['receipts'][0]['pin'], row['receipts'][0]['observedAt']))
        report = render_current_quality(dict(status='DESIGN_RECEIVED', verdict='NOT_VERIFIED',
                                             businessObligations=skewed))
        self.assertIn("later than this device's current time", report)
        self.assertIn('Reread the receipt', report)
        self.assertIn('no rerun is needed', report)
        self.assertNotIn('1 observations', report)
        self.assertIn('Observation later than this device', report)
        chinese = copy.deepcopy(skewed)
        chinese['obligations'][0]['objective'] = '确认图书馆借阅台在工作时间内放行已预约的物品。'
        localized = render_current_quality(dict(status='DESIGN_RECEIVED', verdict='NOT_VERIFIED',
                                                businessObligations=chinese))
        self.assertIn('观察时间晚于当前设备时间', localized)
        self.assertIn('仍在原有效期内则无需重跑', localized)
        evidence = render_obligation_artifact(dict(businessObligations=skewed,
                                                   verdict=skewed['verdict']), 'EXECUTION_EVIDENCE')
        self.assertIn('Observation later than this device', evidence)
        self.assertNotIn('Evidence expired', evidence)
        evidence = render_obligation_artifact(dict(businessObligations=chinese, request="核验借阅。",
                                                   verdict=skewed['verdict']), 'EXECUTION_EVIDENCE')
        self.assertIn('观察时间晚于当前设备时间', evidence)
        self.assertNotIn('证据已过期', evidence)
        self.clock += timedelta(seconds=2)
        recovered = self.run_project()[0]
        self.assertEqual(('PASS', 'ADMITTED', original['pin']),
                         (recovered['verdict'], recovered['obligations'][0]['receipts'][0]['evidenceState'],
                          recovered['obligations'][0]['receipts'][0]['pin']))
        self.clock += timedelta(seconds=61)
        expired = self.run_project()[0]['obligations'][0]
        self.assertEqual(('EVIDENCE_EXPIRED', 'EXPIRED'),
                         (expired['reason'], expired['receipts'][0]['evidenceState']))

    def test_future_failed_observation_does_not_hide_conflict(self):
        plan = self.plan('pickup', method='CONTROLLED_COMPARISON')
        challenge = self.run_project(freeze=plan)[0]['action']
        self.run_project(verify=self.evidence(plan, challenge, good=True))
        self.run_project(verify=self.evidence(plan, challenge, good=False))
        self.clock -= timedelta(seconds=2)
        row = self.run_project()[0]['obligations'][0]
        self.assertEqual(('FAIL', 'CONFLICT', ['ADMITTED', 'CLOCK_SKEW']),
                         (row['status'], row['reason'],
                          [receipt['evidenceState'] for receipt in row['receipts']]))


if __name__ == '__main__':
    unittest.main()
