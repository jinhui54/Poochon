"""Offline opt-in library checks. Host witness calls use the existing synthetic fixture."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import test_professional_scope as professional
import test_reviewer_continuation as host
import obligations
import room


class ProjectLibraryTest(unittest.TestCase):
    setUp = host.ReviewerContinuationTest.setUp
    git = host.ReviewerContinuationTest.git
    write = host.ReviewerContinuationTest.write
    payload = host.ReviewerContinuationTest.payload
    cli = host.ReviewerContinuationTest.cli
    review = host.ReviewerContinuationTest.review

    def library(self, *args, actor=host.OWNER, cwd=None, collection='desk', blocked=False, input_text=None):
        proc = subprocess.run(
            [sys.executable, '-EsB', str(host.base.CLI), 'library', '--collection', collection,
             *map(str, args)], env={**self.env, 'CODEX_THREAD_ID': actor}, cwd=cwd or self.repo,
            input=input_text, capture_output=True, text=True, timeout=20)
        self.assertEqual(proc.returncode, 2 if blocked else 0, proc.stdout+proc.stderr)
        if blocked:
            self.assertFalse(proc.stdout)
            self.assertNotIn('Traceback', proc.stderr)
            return
        result = json.loads(proc.stdout)
        self.assertEqual(('NOT_CALLED', 'NOT_VERIFIED'), (result['remote'], result['verdict']))
        return result

    def register(self, actor=host.OWNER, *, version=1, expected='Only sealed parcels can be collected.',
                 title='Check pickup <script>alert(0)</script>', frozen=True, case_id='C01',
                 method='SINGLE_EXECUTION', environment='ISOLATED', prerequisites=(),
                 data='Do not copy original fixture data.'):
        if actor != host.OWNER:
            opened = self.cli(actor, '--begin', input_text=f'Only inspect this fixture for {actor}.')
            self.mission = opened['mission']
            self.request = Path(opened['request'])
            self.cli(actor, '--local-review', '--assign', host.ORIGINAL, '--mission', self.mission)
        current = self.cli(actor, '--current-report', '--mission', self.mission)
        item = dict(
            id='pickup', case=dict(id=case_id, type='API'), objective='Release the prepared object.',
            risk='Wrongly authorize a pickup.', sourceRefs=['request:pickup', '/private/hidden/contract'],
            scopeStatus='REQUIRED', reason='Check the formal pickup rule.', environment=environment,
            method=method, prerequisites=list(prerequisites), dependencies=[], steps=['Check the parcel seal.'],
            oracle=(dict(values=dict(released=True)) if method == 'SINGLE_EXECUTION' else
                    dict(control=dict(released=False), variant=dict(released=True))),
            evidenceRequirements=['Use a fresh readback.'],
            definition=dict(businessTitle=title, expected=expected, version=version, purpose='Protect handoff.',
                            data=data, priority='P00', primaryTestType='UNIT',
                            method=dict(name=method, reason='Require a second read.',
                                        sourceRefs=['internal:method']),
                            requirementIds=['release_rule'], coreRiskIds=['unsafe_release'],
                            executableRef='tests/pickup.py'))
        value = dict(v=1, target=self.target, request=current['requestSha256'], design=current['obligationDesign'],
                     revision=1, previous=None, obligations=[item], reason='The new pickup contract.',
                     professional=professional.ProfessionalScopeTest.professional(self))
        if frozen:
            value['frozenPlans'] = dict(pickup=dict(failWhen=['Unsealed parcel released.'],
                                                    blockWhen=['No access to independent readback.']))
        self.review(host.ORIGINAL, '--register-scope', self.payload('scope.json', value),
                    witnessed=True, host_actor=host.ORIGINAL)

    def publish(self, actor=host.OWNER, **kwargs):
        self.register(actor, **kwargs)
        preview = self.library('--preview', self.mission, actor=actor)
        result = self.library('--share', self.mission, '--approve', preview['approvalSha256'], actor=actor)
        self.assertEqual('SHARED', result['status'])
        return preview

    def test_portable_case_requires_separate_exact_approval_and_clean_local_assets(self):
        test = self.repo/'tests/pickup.py'
        test.parent.mkdir()
        test.write_text('raise RuntimeError("A reference is never executed by library")\n')
        (self.repo/'rules.ini').write_text('sealed=true\n')
        self.git('add', 'tests/pickup.py', 'rules.ini')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 '-c', 'commit.gpgsign=false', 'commit', '-qm', 'Track local case and dependency')
        self.target = dict(commit=self.git('rev-parse', 'HEAD'), tree=self.git('rev-parse', 'HEAD^{tree}'))
        self.register()
        self.library('--portable-preview', self.mission, '--case', 'C01', blocked=True)
        ordinary = self.library('--preview', self.mission)
        self.library('--share', self.mission, '--approve', ordinary['approvalSha256'])
        plain = self.library(actor=host.OTHER)
        self.assertNotIn('portable', json.dumps(plain['cases']))
        self.assertEqual('BLOCKED', self.library('--select', 'C01', actor=host.OTHER)
                         ['portableSelection']['status'])
        preview = self.library('--portable-preview', self.mission, '--case', 'C01')
        self.assertEqual('REVIEW_BEFORE_PORTABLE_SHARING', preview['status'])
        self.assertEqual('Do not copy original fixture data.', preview['portable']['data'])
        self.assertEqual({'values': {'released': True}}, preview['portable']['oracle'])
        self.library('--portable-share', self.mission, '--case', 'C01', '--approve', '0'*64, blocked=True)
        self.assertEqual(plain['cases'], self.library(actor=host.OTHER)['cases'])
        self.library('--portable-share', self.mission, '--case', 'C01', '--approve',
                     preview['approvalSha256'])
        self.assertEqual(plain['cases'], self.library(actor=host.OTHER)['cases'])
        selected = self.library('--select', 'C01', actor=host.OTHER)
        portable = selected['portableSelection']
        self.assertEqual(('READY_FOR_CURRENT_REVIEW', 'NOT_VERIFIED', 'NOT_GRANTED', False),
                         (portable['status'], portable['evidence'], portable['executionAuthority'],
                          portable['executed']))
        self.assertEqual('tests/pickup.py', portable['executableRef'])
        self.assertEqual('Do not copy original fixture data.', portable['contract']['data'])
        self.assertEqual('MATCHES_COMMITTED_TREE', selected['regressionPlan']['checkout'])
        self.assertEqual('NOT_VERIFIED', selected['verdict'])
        self.assertEqual(['policy:release'], portable['contract']['rules'][0]['sourceRefs'])
        self.assertNotIn('portableCases', json.dumps(self.library(actor=host.OTHER)))
        self.assertNotIn('Do not copy original fixture data.', Path(selected['html']['path']).read_text())
        (self.repo/'rules.ini').write_text('sealed=false\n')
        blocked = self.library('--select', 'C01', actor=host.OTHER)['portableSelection']
        self.assertEqual('BLOCKED', blocked['status'])
        self.assertNotIn('contract', blocked)
        self.git('checkout', '--', 'rules.ini')
        test.unlink()
        self.assertEqual('BLOCKED', self.library('--select', 'C01', actor=host.OTHER)
                         ['portableSelection']['status'])
        self.git('checkout', '--', 'tests/pickup.py')
        self.assertEqual('READY_FOR_CURRENT_REVIEW', self.library('--select', 'C01', actor=host.OTHER)
                         ['portableSelection']['status'])
        (self.repo/'rules.ini').write_text('sealed=changed\n')
        self.git('add', 'rules.ini')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 '-c', 'commit.gpgsign=false', 'commit', '-qm', 'Change a tracked rule')
        changed = self.library('--select', 'C01', actor=host.OTHER)['portableSelection']
        self.assertEqual(('IMPACT_REVIEW_REQUIRED', False), (changed['status'], changed['executed']))
        self.assertEqual('REVOKED', self.library('--revoke', self.mission)['status'])
        self.library('--select', 'C01', actor=host.OTHER, blocked=True)

    def test_portable_approval_rejects_changed_definition_and_private_text(self):
        test = self.repo/'tests/pickup.py'
        test.parent.mkdir()
        test.write_text('pass\n')
        self.git('add', 'tests/pickup.py')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 '-c', 'commit.gpgsign=false', 'commit', '-qm', 'Track reference')
        self.target = dict(commit=self.git('rev-parse', 'HEAD'), tree=self.git('rev-parse', 'HEAD^{tree}'))
        self.publish()
        mission = self.mission
        preview = self.library('--portable-preview', mission, '--case', 'C01')
        self.publish(host.OTHER, case_id='C02')
        self.library('--portable-share', mission, '--case', 'C01',
                     '--approve', preview['approvalSha256'], blocked=True)
        self.publish(host.REPLACEMENT, case_id='C03', data='Read /private/customer/raw.json')
        self.library('--portable-preview', self.mission, '--case', 'C03',
                     actor=host.REPLACEMENT, blocked=True)

    def test_preview_needs_no_catalog_writes_and_never_approves(self):
        self.register()
        base = self.home/'.poochon/libraries'
        self.assertFalse(base.exists())
        self.library('--preview', self.mission, actor=host.OTHER, blocked=True)
        self.library('--portable-preview', self.mission, '--case', 'C01', blocked=True)
        preview = self.library('--preview', self.mission)
        self.assertFalse(base.exists())
        self.assertEqual('REVIEW_BEFORE_SHARING', preview['status'])
        self.library('--share', self.mission, '--approve', preview['approvalSha256'])
        catalog, = base.glob('*/approved.json')
        lock = catalog.with_name('lock')
        def snapshot():
            return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in base.rglob('*') if p.is_file()}
        before = snapshot()
        current = self.library('--preview', self.mission)
        self.assertNotEqual(preview['approvalSha256'], current['approvalSha256'])
        self.assertEqual(before, snapshot())
        self.library('--share', self.mission, '--approve', preview['approvalSha256'], blocked=True)
        lock.unlink()
        self.library('--preview', self.mission, blocked=True)
        self.assertFalse(lock.exists())
        lock.symlink_to(catalog)
        self.library('--preview', self.mission, blocked=True)

    def test_discover_approved_names_only_across_tasks_and_worktrees(self):
        self.register()
        def discover(repo):
            out = subprocess.check_output(
                [sys.executable, '-EsB', str(host.base.CLI), 'project', '--discover'],
                env={**self.env, 'CODEX_THREAD_ID': host.OTHER}, cwd=repo, timeout=20)
            return json.loads(out)['projectLibrary']
        def snapshot():
            return {path: (path.stat().st_mtime_ns, path.read_bytes())
                    for path in (self.home/'.poochon').rglob('*') if path.is_file()}
        before = snapshot()
        self.assertEqual('NONE_LISTED', discover(self.repo)['status'])
        self.assertEqual(before, snapshot())
        preview = self.library('--preview', self.mission)
        self.assertIn('collection', preview['projectDiscovery'])
        self.assertEqual([], discover(self.repo)['collections'])
        self.library('--share', self.mission, '--approve', preview['approvalSha256'])
        sibling = self.root/'sibling'
        self.git('worktree', 'add', '--quiet', '--detach', str(sibling), 'HEAD')
        clone = self.root/'clone'
        subprocess.check_call(['git', 'clone', '-q', '--no-hardlinks', str(self.repo), str(clone)])
        before = snapshot()
        result = discover(sibling)
        self.assertEqual(result, discover(self.repo))
        self.assertEqual(['desk'], result['collections'])
        self.assertEqual('AVAILABLE', result['status'])
        self.assertNotIn(self.mission, str(result))
        self.assertNotIn('pickup', str(result))
        self.assertEqual([], discover(clone)['collections'])
        self.assertEqual(before, snapshot())
        new = self.cli(host.OTHER, '--begin', input_text='Check the next change using appropriate prior tests.')
        self.assertEqual(result, new['projectLibrary'])
        self.assertEqual('NOT_VERIFIED', new['verdict'])
        self.assertEqual('REVOKED', self.library('--revoke', self.mission)['status'])
        self.assertEqual([], discover(sibling)['collections'])

    def test_discovery_follows_approval_and_candidate_lineage(self):
        self.publish()
        self.publish(actor=host.OTHER)
        def view():
            return self.cli(host.REPLACEMENT, '--discover')['projectLibrary']
        self.library('--revoke', self.mission, actor=host.OTHER)
        self.assertEqual(['desk'], view()['collections'])
        old = self.git('rev-parse', 'HEAD')
        self.git('checkout', '--quiet', '--orphan', 'different-lineage')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 '-c', 'commit.gpgsign=false', 'commit', '-qm', 'Unrelated history')
        self.assertEqual([], view()['collections'])
        self.library(actor=host.REPLACEMENT, blocked=True)
        self.git('checkout', '--quiet', '--detach', old)
        self.assertEqual(['desk'], view()['collections'])

    def test_discovery_cannot_turn_a_locator_into_approval(self):
        self.publish()
        libraries = self.home/'.poochon/libraries'
        original, = libraries.glob('*/approved.json')
        locator, = libraries.glob('project-*/*')
        saved = original.read_bytes()
        def discover():
            return self.cli(host.OTHER, '--discover')['projectLibrary']
        self.assertEqual(['desk'], discover()['collections'])
        locator.write_text('elsewhere')
        self.assertEqual('INCOMPLETE', discover()['status'])
        self.assertEqual([], discover()['collections'])
        locator.write_text('desk')
        locator.unlink()
        locator.symlink_to(original)
        self.assertEqual([], discover()['collections'])
        self.assertEqual(saved, original.read_bytes())
        locator.unlink()
        locator.write_text('desk')
        locator.chmod(0o600)
        original.write_bytes(saved + b'bad')
        self.assertEqual('INCOMPLETE', discover()['status'])
        self.assertEqual([], discover()['collections'])
        original.write_bytes(saved)
        self.library('--revoke', self.mission)
        locator.write_text('desk')
        locator.chmod(0o600)
        self.assertEqual([], discover()['collections'])
        self.assertEqual('EMPTY', self.library()['status'])

    def test_reference_check_is_local_and_separate_from_definition_and_result(self):
        asset = self.repo / 'tests/pickup.py'
        asset.parent.mkdir()
        asset.write_text('raise RuntimeError("Never run a stored reference")\n')
        self.git('add', 'tests/pickup.py')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 '-c', 'commit.gpgsign=false', 'commit', '-qm', 'Add existing native test')
        self.target = dict(commit=self.git('rev-parse', 'HEAD'), tree=self.git('rev-parse', 'HEAD^{tree}'))
        self.publish(host.OTHER)
        before = self.library()
        self.assertNotIn('assetChecks', before)

        def status():
            current = self.library('--check-assets')
            self.assertEqual(before['cases'], current['cases'])
            check, = current['assetChecks']
            self.assertEqual(check['ref'], 'tests/pickup.py')
            self.assertEqual(check['case'], 'C01')
            self.assertEqual(check['executed'], False)
            return check['status']

        self.assertEqual('SAME_FILE', status())
        self.assertFalse(self.library('--check-assets', '--search', 'unknown item')['assetChecks'])
        asset.write_text('changed\n')
        self.assertEqual('LOCAL_CHANGE', status())
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 '-c', 'commit.gpgsign=false', 'commit', '-qam', 'Update test')
        self.assertEqual('CHANGED', status())
        asset.unlink()
        self.assertEqual('UNAVAILABLE', status())
        asset.symlink_to(self.repo / 'entry.py')
        self.assertEqual('UNAVAILABLE', status())
        self.library('--check-assets', '--revoke', self.mission, actor=host.OTHER, blocked=True)

    def test_unchanged_test_file_does_not_clear_an_indirect_change(self):
        tests = self.repo / 'tests'
        tests.mkdir(exist_ok=True)
        (tests / 'pickup.py').write_text('raise RuntimeError("Do not execute")')
        def commit(message):
            self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                     '-c', 'commit.gpgsign=false', 'commit', '--allow-empty', '-qm', message)
        self.git('add', 'tests/pickup.py')
        commit('Add an independent check')
        self.target = dict(commit=self.git('rev-parse','HEAD'), tree=self.git('rev-parse','HEAD^{tree}'))
        self.publish(host.OTHER)
        before = self.library()
        state = self.state.read_bytes()
        def compare(expected):
            output = self.library('--check-assets')
            row, = output['assetChecks']
            self.assertEqual('SAME_FILE', row['status'])
            self.assertEqual(expected, row['revisionChange'])
            self.assertFalse(row['executed'])
            self.assertEqual('NOT_VERIFIED', output['verdict'])
            self.assertEqual(before['cases'], output['cases'])
            self.assertEqual(state, self.state.read_bytes())
            return row
        compare('SAME_COMMIT')
        commit('A new revision of the same tree')
        compare('SAME_TREE')
        (self.repo / 'rules.ini').write_text('decision=changed')
        self.git('add', 'rules.ini')
        commit('Change the underlying rule and leave the check untouched')
        changed = compare('TREE_CHANGED')
        self.assertNotIn('rules.ini', str(changed))
        self.assertNotIn('revisionChange', str(self.library()))

    def test_regression_plan_has_a_narrow_unchanged_case_and_fails_closed_on_changes(self):
        test = self.repo / 'tests/pickup.py'
        test.parent.mkdir()
        ran = self.root / 'executed'
        filtered = self.root / 'filtered'
        test.write_text(f'from pathlib import Path\nPath({str(ran)!r}).touch()\n')
        configuration = self.repo / 'rules.ini'
        configuration.write_text('wait=0\n')

        def commit(message):
            self.git('add', 'tests/pickup.py', 'rules.ini')
            self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                     '-c', 'commit.gpgsign=false', 'commit', '-qm', message)
        commit('Record the test entry and config')
        self.target = dict(commit=self.git('rev-parse', 'HEAD'), tree=self.git('rev-parse', 'HEAD^{tree}'))
        self.publish(host.OTHER, method='CONTROLLED_COMPARISON')
        approved, = (self.home/'.poochon/libraries').glob('*/approved.json')
        saved = approved.read_bytes()
        state = self.state.read_bytes()
        (self.repo/'.git/info/attributes').write_text('rules.ini filter=local-fixture\n')

        def plan():
            # Git may run clean filters while the fixture updates a racy
            # index. Monitor only the read-only library command, on every call.
            self.git('config', 'filter.local-fixture.clean', f'touch "{filtered}"; cat')
            try:
                output = self.library('--check-assets')
            finally:
                self.git('config', '--unset', 'filter.local-fixture.clean')
            result = output['regressionPlan']
            self.assertEqual(self.git('rev-parse', 'HEAD'), result['candidate'])
            self.assertEqual('TRACKED_REVISION_ONLY', result['basis'])
            self.assertEqual('NOT_VERIFIED', result['currentEvidence'])
            self.assertEqual(saved, approved.read_bytes())
            self.assertEqual(state, self.state.read_bytes())
            self.assertTrue(all(not check['executed'] for check in output['assetChecks']))
            self.assertFalse(ran.exists())
            self.assertFalse(filtered.exists())
            case, = result['cases']
            return result['checkout'], case

        checkout, case = plan()
        self.assertEqual('MATCHES_COMMITTED_TREE', checkout)
        self.assertEqual(('UNAFFECTED', 'NO_TRACKED_REVISION_TRIGGER'), (case['impact'], case['selection']))
        self.git('update-index', '--assume-unchanged', 'rules.ini')
        configuration.write_text('wait=2\n')
        checkout, case = plan()
        self.assertEqual(('UNKNOWN', 'NEEDS_REVIEW'), (checkout, case['impact']))
        self.git('update-index', '--no-assume-unchanged', 'rules.ini')
        checkout, case = plan()
        self.assertEqual(('LOCAL_CHANGES', 'NEEDS_REVIEW'), (checkout, case['impact']))
        commit('Change a tracked dependency without touching the test')
        _, case = plan()
        self.assertEqual('NEEDS_REVIEW', case['impact'])
        self.assertIn('TRACKED_TREE_CHANGED_REVIEW_REQUIREMENTS_RUNTIME_AND_DEPENDENCIES', case['reasons'])
        self.assertNotIn('rules.ini', str(case))
        test.write_text('raise RuntimeError("Still must never run")\n')
        commit('Change the referenced test')
        _, case = plan()
        self.assertEqual(('AFFECTED', 'REGRESSION_CANDIDATE'), (case['impact'], case['selection']))
        configuration.write_text('wait=3\n')
        checkout, case = plan()
        self.assertEqual('LOCAL_CHANGES', checkout)
        self.assertEqual(('AFFECTED', 'REVIEW_BEFORE_SELECTION'), (case['impact'], case['selection']))

    def test_regression_plan_keeps_production_and_open_prerequisites_visible(self):
        self.publish(host.OTHER, method='CONTROLLED_COMPARISON', environment='PRODUCTION',
                     prerequisites=[dict(name='Read authority', status='UNKNOWN',
                                         reason='The independent reader has not been verified.')])
        output = self.library('--check-assets')
        case, = output['regressionPlan']['cases']
        self.assertEqual('PREREQUISITES_OPEN', case['selection'])
        self.assertEqual(['Read authority'], case['prerequisites'])
        self.assertIn('PRODUCTION_AUTHORITY_AND_CURRENT_READBACK_REQUIRED', case['reasons'])
        self.assertNotIn('The independent reader has not been verified.', str(output))

    def test_scoped_only_mission_has_no_second_comparison_to_start(self):
        # The setup owner's Mission already has a pending comparison. Check
        # that it stays pending while a scope-only check has no such action.
        self.register()
        prior = self.cli(host.OWNER, '--continue', '--mission', self.mission)
        self.assertEqual('AWAITING_EVIDENCE', prior['status'])
        self.register(host.OTHER)
        report = self.cli(host.OTHER, '--current-report', '--mission', self.mission)
        self.assertEqual('NONE', report['comparisonStatus'])
        self.assertEqual('NO_ORIGINAL_COMPARISON', report['legacyComparison']['reason'])
        self.assertEqual(report['missionVerdict'], report['verdict'])
        self.assertEqual('SCOPE_' + report['executionStatus'], report['status'])
        cold = self.cli(host.OTHER, '--continue', '--mission', self.mission)
        for key in ('status', 'next', 'executionStatus', 'missionVerdict', 'comparisonStatus'):
            self.assertEqual(report[key], cold[key])

    def test_opt_in_retrieval_separate_worktree_owner_only_revocation(self):
        self.register()
        original = self.state.read_bytes()
        report = self.cli(host.OWNER, '--current-report', '--mission', self.mission)
        self.assertIn('View project test library', Path(report['currentReport']['path']).read_text())
        self.assertFalse((self.home/'.poochon/libraries').exists())
        self.library('--preview', self.mission, actor=host.OTHER, blocked=True)
        preview = self.library('--preview', self.mission)
        self.library('--share', self.mission, '--approve', '0'*64, blocked=True)
        self.assertEqual('EMPTY', self.library(actor=host.OTHER)['status'])
        self.library('--share', self.mission, '--approve', preview['approvalSha256'])
        self.library('--share', self.mission, '--approve', preview['approvalSha256'], blocked=True)
        sibling = self.root/'worktree'
        self.git('worktree', 'add', '--quiet', '--detach', str(sibling), 'HEAD')
        self.assertEqual('EMPTY', self.library(cwd=sibling, actor=host.OTHER, collection='another')['status'])
        self.assertEqual(0, self.library('--priority', 'P1')['matched'])
        self.assertEqual(0, self.library('--type', 'API')['matched'])
        self.assertEqual(0, self.library('--updated')['matched'])
        self.library('--revoke', self.mission, actor=host.OTHER, blocked=True)
        self.library('--revoke', self.mission, cwd=sibling, blocked=True)
        self.cli(host.OTHER, '--continue', '--mission', self.mission, expected=2)
        # A different host must not open any original Mission or evidence, even to refresh.
        requests = self.home/'.poochon/requests'
        requests.rename(requests.with_name('not-readable'))
        shared = self.library('--priority', 'critical', '--type', 'unit', '--search', 'Seal',
                              cwd=sibling, actor=host.OTHER)
        self.assertEqual(1, shared['matched'])
        case, = shared['cases']
        self.assertEqual(('C01', 1, 'NOT_VERIFIED'), (case['id'], case['selectedVersion'], case['evidence']))
        self.assertEqual('tests/pickup.py', case['versions'][0]['sources'][0]['executableRef'])
        artifact = Path(shared['html']['path'])
        html = artifact.read_text()
        self.assertEqual(host.base.sha256(artifact), shared['html']['sha256'])
        self.assertNotIn('<script>alert', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertIn("script-src 'sha256-", html)
        for forbidden in (host.OWNER, host.ORIGINAL, self.mission, 'Do not copy', '/private/hidden',
                          'internal:method', 'Check the capacity boundary.', 'runs.json', 'oracle'):
            self.assertNotIn(forbidden, json.dumps(shared['cases'])+html)
        self.assertEqual('REVOKED', self.library('--revoke', self.mission)['status'])
        self.assertFalse(artifact.exists())
        self.assertEqual('EMPTY', self.library(cwd=sibling, actor=host.OTHER)['status'])
        requests.with_name('not-readable').rename(requests)
        self.assertEqual(original, self.state.read_bytes())
        self.library('--share', self.mission, '--approve', preview['approvalSha256'], blocked=True)

    def test_queries_match_visible_text_and_leave_original_view_unchanged(self):
        self.publish()
        full = self.library()
        path = Path(full['html']['path'])
        original = path.read_bytes(), path.stat().st_ino
        for term in ('scopePin', 'definitionDigest', 'REVIEW_REQUIRED'):
            filtered = self.library('--search', term)
            self.assertEqual(0, filtered['matched'])
            self.assertEqual(original, (path.read_bytes(), path.stat().st_ino))
            self.assertEqual(full['html']['path'], filtered['html']['path'])
            self.assertIn('#', filtered['html']['view'])
            self.assertNotIn(term, filtered['html']['view'])
        for term in ('Sealed parcels', 'P00', 'tests/pickup.py', 'unsealed parcel', 'C01'):
            self.assertEqual(1, self.library('--search', term)['matched'], term)
        self.assertEqual(original, (path.read_bytes(), path.stat().st_ino))
        self.assertEqual(path.as_uri(), full['html']['view'])
        self.library('--revoke', self.mission)
        self.assertFalse(path.exists())

    def test_full_version_history_no_inherited_result_and_no_winner_for_conflicts(self):
        self.publish()
        self.publish(host.OTHER)
        reused, = self.library()['cases']
        self.assertEqual(('REUSED', 1, 2), (reused['lifecycle'], len(reused['versions']),
                                             len(reused['versions'][0]['sources'])))
        self.publish(host.REPLACEMENT, version=2, expected='A signed receipt is also mandatory.')
        updated, = self.library('--updated')['cases']
        self.assertEqual([1, 2], [v['version'] for v in updated['versions']])
        self.assertEqual('Only sealed parcels can be collected.', updated['versions'][0]['expected'])
        self.publish('another-owner', version=2, expected='Signed receipt is unnecessary.')
        conflicted = self.library()
        conflict, = conflicted['cases']
        self.assertEqual(('NEEDS_REVIEW', None, 3), (conflict['lifecycle'], conflict['selectedVersion'],
                                                     len(conflict['versions'])))
        self.assertEqual(dict(eligible=0, updated=0, retired=0, needsReview=1, retiredDefinitions=0),
                         conflicted['caseCounts'])
        self.assertEqual(0, self.library('--updated')['matched'])

    def test_retirement_binds_owner_content_and_collection_without_changing_the_mission(self):
        self.publish()
        original = self.library()
        case, = original['cases']
        version, = case['versions']
        index, = (self.home / '.poochon/libraries').glob('*/approved.json')
        before_index = index.read_bytes()
        self.assertEqual(1, room.decode(before_index, 4194304)['v'])
        original_report = self.cli(host.OWNER, '--current-report', '--mission', self.mission)
        before_mission = self.state.read_bytes()
        directory = self.root/'backups'
        directory.mkdir(mode=0o700)
        backup = self.library('--export', directory)['export']
        reason = 'The parcel pickup requirement was expressly cancelled.'
        command = ('--retire', self.mission, '--case', 'c01', '--basis', 'REQUIREMENT_CANCELLED')
        preview = self.library(*command, input_text=reason)
        self.assertEqual('REVIEW_BEFORE_RETIRING', preview['status'])
        self.assertEqual(version['definitionDigest'], preview['retirement']['definitionDigest'])
        self.assertEqual(version['sources'][0]['scopePin'], preview['retirement']['scopePin'])
        self.assertEqual(before_index, index.read_bytes())
        self.assertEqual(original['cases'], self.library(actor=host.OTHER)['cases'])
        action = (*command, '--approve', preview['approvalSha256'])
        self.library(*action, actor=host.OTHER, blocked=True, input_text=reason)
        self.library(*action, blocked=True, input_text='The parcel pickup requirement may be replaced.')
        self.library(*command, blocked=True, input_text='Cancellation is recorded under /private/customer/decision.')
        sibling = self.root/'sibling'
        self.git('worktree', 'add', '--quiet', '--detach', str(sibling), 'HEAD')
        self.library(*action, cwd=sibling, blocked=True, input_text=reason)
        self.assertEqual(before_index, index.read_bytes())

        self.assertEqual('RETIRED', self.library(*action, input_text=reason)['status'])
        self.library(*action, blocked=True, input_text=reason)
        with self.assertRaises(ValueError):
            room.decode(index.read_bytes(), 4194304)  # The previous catalog reader accepts only v1.
        view = self.library(actor=host.OTHER, cwd=sibling)
        retired, = view['cases']
        self.assertEqual(('RETIRED', None, 'HISTORICAL_ONLY', 'NOT_VERIFIED'),
                         (retired['lifecycle'], retired['selectedVersion'], retired['applicability'], retired['evidence']))
        prior, = retired['versions']
        self.assertEqual(version, {key: value for key, value in prior.items() if key != 'retirement'})
        self.assertEqual(reason, prior['retirement']['reason'])
        html = Path(view['html']['path']).read_text()
        self.assertIn('Retired from project reuse', html)
        self.assertIn(reason, html)
        self.assertEqual(1, self.library('--search', 'expressly cancelled')['matched'])
        check, = self.library('--restore-preview', backup['path'])['changes']
        self.assertEqual(('IDENTICAL', True, True), (check['status'], check['needsReview'], check['retirementChanged']))
        self.assertEqual(view['cases'], self.library()['cases'])
        current_report = self.cli(host.OWNER, '--current-report', '--mission', self.mission)
        for key in ('missionVerdict', 'executionStatus'):
            self.assertEqual(current_report[key], original_report[key])
        self.assertEqual(current_report['businessObligations']['scope'],
                         original_report['businessObligations']['scope'])
        self.assertEqual(before_mission, self.state.read_bytes())

    def test_only_a_new_approved_definition_replaces_retired_project_reuse(self):
        self.publish()
        mission = self.mission
        command = ('--retire', mission, '--case', 'C01', '--basis', 'NO_LONGER_APPLICABLE')
        reason = 'This pickup path was removed from the current product.'
        preview = self.library(*command, input_text=reason)
        self.register(host.OTHER, version=2, expected='Validate the receipt for the pickup replacement.')
        next_mission = self.mission
        pending = self.library('--preview', next_mission, actor=host.OTHER)
        self.library(*command, '--approve', preview['approvalSha256'], input_text=reason)
        self.library('--share', next_mission, '--approve', pending['approvalSha256'], actor=host.OTHER, blocked=True)

        self.register(host.REPLACEMENT)
        self.library('--preview', self.mission, actor=host.REPLACEMENT, blocked=True)
        current = self.library('--preview', next_mission, actor=host.OTHER)
        self.library('--share', next_mission, '--approve', current['approvalSha256'], actor=host.OTHER)
        updated = self.library('--updated')
        case, = updated['cases']
        self.assertEqual(('UPDATED', 2, [1, 2]), (case['lifecycle'], case['selectedVersion'],
                                                [row['version'] for row in case['versions']]))
        self.assertEqual(reason, case['versions'][0]['retirement']['reason'])
        self.assertNotIn('retirement', case['versions'][1])
        counts = dict(eligible=1, updated=1, retired=0, needsReview=0, retiredDefinitions=1)
        self.assertEqual(counts, updated['caseCounts'])
        filtered = self.library('--search', 'unmatched case text')
        self.assertEqual((0, counts), (filtered['matched'], filtered['caseCounts']))
        self.assertEqual(updated['html']['sha256'], filtered['html']['sha256'])
        html = Path(updated['html']['path']).read_text()
        self.assertIn('1 eligible (1 updated) · 0 retired · 0 need definition review', html)
        self.assertIn('Retired definitions retained · 1', html)
        self.assertIn('C01 v1 · Retired', html)
        self.assertIn('C01 v2 · Approved for reuse', html)
        self.assertIn('This library cannot certify the current version.', html)
        self.assertNotIn('runs.json', html)
        planned = self.library('--check-assets')
        self.assertEqual({2}, {check['version'] for check in planned['assetChecks']})
        self.assertEqual('NOT_VERIFIED', planned['regressionPlan']['currentEvidence'])
        self.library('--revoke', next_mission, actor=host.OTHER)
        retired = self.library()
        self.assertEqual('RETIRED', retired['cases'][0]['lifecycle'])
        self.assertEqual(dict(eligible=0, updated=0, retired=1, needsReview=0, retiredDefinitions=1),
                         retired['caseCounts'])
        self.library('--revoke', mission)
        empty = self.library()
        self.assertEqual('EMPTY', empty['status'])
        self.assertEqual(dict(eligible=0, updated=0, retired=0, needsReview=0, retiredDefinitions=0),
                         empty['caseCounts'])
        index, = (self.home / '.poochon/libraries').glob('*/approved.json')
        self.assertEqual(1, room.decode(index.read_bytes(), 4194304)['v'])
        self.assertNotIn(reason.encode(), index.read_bytes())

    def test_retired_source_cannot_be_replaced_by_a_new_candidate_from_the_same_mission(self):
        self.publish()
        value = json.loads((self.root / 'scope.json').read_bytes())
        current = self.cli(host.OWNER, '--continue', '--mission', self.mission)
        pin = current['businessObligations']['scope']['pin']
        reason = 'The product owner removed parcel handoff.'
        command = ('--retire', self.mission, '--case', 'C01', '--basis', 'REQUIREMENT_CANCELLED')
        preview = self.library(*command, input_text=reason)
        self.library(*command, '--approve', preview['approvalSha256'], input_text=reason)
        history = self.library()['cases']
        approved, = (self.home / '.poochon/libraries').glob('*/approved.json')
        stored = approved.read_bytes()
        same = self.library('--preview', self.mission)
        self.assertEqual('SHARED', self.library('--share', self.mission, '--approve', same['approvalSha256'])['status'])
        self.assertEqual(stored, approved.read_bytes())

        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 '-c', 'commit.gpgsign=false', 'commit', '--allow-empty', '-qm', 'Next candidate')
        current = self.cli(host.OWNER, '--continue', '--mission', self.mission)
        value.update(target=current['candidate'], design=current['obligationDesign'],
                     revision=2, previous=pin)
        updated = self.review(host.ORIGINAL, '--register-scope', self.payload('next-scope.json', value),
                              witnessed=True, host_actor=host.ORIGINAL)
        self.assertEqual(2, updated['businessObligations']['scope']['revision'])
        self.library('--preview', self.mission, blocked=True)
        self.assertEqual(stored, approved.read_bytes())
        self.assertEqual(history, self.library()['cases'])

    def test_retirement_cannot_override_an_independent_source_or_stale_catalog(self):
        self.publish()
        mission = self.mission
        command = ('--retire', mission, '--case', 'C01', '--basis', 'REPLACED')
        reason = 'The approved receipt check replaces this pickup check.'
        preview = self.library(*command, input_text=reason)
        self.publish(host.OTHER, case_id='C02')
        self.library(*command, '--approve', preview['approvalSha256'], input_text=reason, blocked=True)
        self.assertTrue(all(c['lifecycle'] == 'NEW' for c in self.library()['cases']))
        self.publish(host.REPLACEMENT)
        self.library(*command, input_text=reason, blocked=True)
        case, = (c for c in self.library()['cases'] if c['id'] == 'C01')
        self.assertEqual(('REUSED', 1), (case['lifecycle'], case['selectedVersion']))

    def test_parallel_preview_cannot_replace_edits_or_promote_unchanged_definitions(self):
        self.register()
        first = self.mission
        stale = self.library('--preview', first)['approvalSha256']
        self.publish(host.OTHER, version=2)
        self.library('--share', first, '--approve', stale, blocked=True)
        latest = self.library('--preview', first)['approvalSha256']
        self.library('--share', first, '--approve', latest)
        self.assertEqual('NEEDS_REVIEW', self.library()['cases'][0]['lifecycle'])
        self.assertEqual(0, self.library('--updated')['matched'])

    def test_restore_matches_case_identity_across_spelling_and_history(self):
        self.publish(case_id='Parcel')
        self.publish(host.OTHER, case_id='PARCEL', version=2, expected='Also verify the receipt.')
        original, = self.library()['cases']
        self.assertEqual('UPDATED', original['lifecycle'])
        directory = self.root/'backups'
        directory.mkdir(mode=0o700)
        snapshot = self.library('--export', directory)['export']
        result = self.library('--restore-preview', snapshot['path'])
        self.assertEqual(['IDENTICAL', 'IDENTICAL'], [c['status'] for c in result['changes']])
        self.assertEqual([1, 2], [c['version'] for c in result['changes']])
        self.assertFalse(result['imported'])
        self.assertEqual([original], self.library()['cases'])

    def test_restore_checks_each_definition_without_selecting_a_conflict_winner(self):
        self.publish(expected='Pickup requires a signed receipt.')
        self.publish(host.OTHER, expected='Pickup requires a verified seal.')
        original, = self.library()['cases']
        self.assertEqual('NEEDS_REVIEW', original['lifecycle'])
        directory = self.root/'backups'
        directory.mkdir(mode=0o700)
        snapshot = self.library('--export', directory)['export']
        result = self.library('--restore-preview', snapshot['path'])
        self.assertEqual(['IDENTICAL', 'IDENTICAL'], [c['status'] for c in result['changes']])
        self.assertTrue(all(c['needsReview'] for c in result['changes']))
        self.assertEqual({v['definitionDigest'] for v in original['versions']},
                         {c['definitionDigest'] for c in result['changes']})
        self.assertEqual([original], self.library()['cases'])
        self.library('--revoke', self.mission, actor=host.OTHER)
        diff = self.library('--restore-preview', snapshot['path'])
        self.assertEqual(['CONFLICT','IDENTICAL'], sorted(c['status'] for c in diff['changes']))
        self.assertFalse(diff['imported'])
        self.assertEqual(1, len(self.library()['cases'][0]['versions']))

    def test_registration_collision_replacement_tamper_and_private_export_preview(self):
        self.publish()
        copy = self.root/'other'/'project'
        shutil.copytree(self.repo, copy)
        self.assertEqual('EMPTY', self.library(cwd=copy)['status'])
        self.library('--export', self.repo, blocked=True)
        self.library('--export', self.home/'.poochon', blocked=True)
        exports = self.root/'exports'
        exports.mkdir(mode=0o700)
        exported = self.library('--export', exports)['export']
        file = Path(exported['path'])
        self.assertEqual(exported['sha256'], host.base.sha256(file))
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        check = self.library('--restore-preview', file)
        self.assertFalse(check['imported'])
        self.assertEqual('IDENTICAL', check['changes'][0]['status'])
        self.library('--restore-preview', file, cwd=copy, blocked=True)
        file.write_text(file.read_text().replace('Protect handoff.', 'Change meaning.'))
        self.library('--restore-preview', file, blocked=True)
        self.library('--export', exports, blocked=True)
        index, = (self.home/'.poochon/libraries').glob('*/approved.json')
        index.write_text(index.read_text().replace('Protect handoff.', 'Change meaning.'))
        self.library(blocked=True)

    def test_unwitnessed_or_unfrozen_data_and_unsafe_fields_never_shared(self):
        self.register(frozen=False)
        self.library('--preview', self.mission, blocked=True)
        self.register(host.OTHER, expected='Read /private/other-user/secret and share it.')
        self.library('--preview', self.mission, actor=host.OTHER, blocked=True)
        self.library(collection='../outside', blocked=True)
        self.register(host.REPLACEMENT)
        state = self.request.with_name('runs.json')
        state.write_text(state.read_text().replace('Protect handoff.', 'Change meaning.'))
        self.library('--preview', self.mission, actor=host.REPLACEMENT, blocked=True)

    def test_historical_defect_summary_excludes_originals_and_execution_permission(self):
        w = professional.ProfessionalScopeTest()
        w.setUp()
        self.addCleanup(w.doCleanups)
        plan = w.plan('pickup')
        plan['steps'] = ['Verify the saved release.']
        challenge = w.project(freeze=plan)[0]['action']
        admitted = w.project(verify=w.evidence(plan, challenge, good=False))[0]['action']
        item = w.defined()
        item.update(environment='ISOLATED', method='SINGLE_EXECUTION', prerequisites=[], dependencies=[],
                    steps=plan['steps'], evidenceRequirements=['Keep the second read.'], oracle=plan['oracle'])
        reason = dict(id='bad_release', obligation='pickup', receipt=admitted['pin'],
                      title='Pickup was accepted', cause='The seal check ran after release.')
        value = w.scope([item], professional=w.professional(), findings=[reason],
                        frozenPlans={'pickup': dict(failWhen=['Seal left open.'], blockWhen=['Readback unavailable.'])})
        w.project(register_scope=value, review_witness='a'*64)
        Path(w.script).unlink()
        snapshot = obligations.library_projection(w.state, w.request, w.design, {w.reviewer})
        self.assertIn(reason['cause'], str(snapshot))
        self.assertNotIn(admitted['pin'], str(snapshot))
        self.assertNotIn(w.script, str(snapshot))
        self.assertNotIn('PASS', str(snapshot))
        self.assertNotIn('FAIL', str(snapshot))


if __name__ == '__main__':
    unittest.main()
