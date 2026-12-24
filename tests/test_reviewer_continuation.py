"""Offline reviewer continuation checks on committed synthetic project evidence.

The state tests substitute the two host observations. The no-receipt case
runs the unmodified CLI in a private home without any native session records.
"""

import copy
import json
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import test_recoverable_acceptance as base


OWNER = "11111111-1111-4111-8111-111111111111"
ORIGINAL = "22222222-2222-4222-8222-222222222222"
REPLACEMENT = "33333333-3333-4333-8333-333333333333"
OTHER = "44444444-4444-4444-8444-444444444444"
SYNTHETIC_HOST = """\
import os
import sys

sys.path.insert(0, PRODUCT_PATH)
import room
import session


def observed_call(actor, value, witness):
    if actor != os.environ['FIXTURE_NATIVE_ACTOR'] or witness != session.snapshot(value)['sha256']:
        raise ValueError('SYNTHETIC_CALL_NOT_OBSERVED')
    return session.digest(['synthetic native call', actor, witness])


def observed_session(thread):
    if thread != REPLACEMENT_ID:
        raise ValueError('SYNTHETIC_SESSION_NOT_OBSERVED')
    metadata = {'source': {'subagent': {'thread_spawn': {
        'parent_thread_id': os.environ['FIXTURE_CHILD_PARENT'], 'depth': 1,
    }}}}
    return None, metadata, session.digest(['synthetic child metadata', thread, metadata])


session.native_review_call = observed_call
session.native_session = observed_session
raise SystemExit(room.main())
"""


class ReviewerContinuationTest(unittest.TestCase):
    git = base.RecoverableAcceptanceTest.git
    write = base.RecoverableAcceptanceTest.write
    payload = base.RecoverableAcceptanceTest.payload
    run_probe = base.RecoverableAcceptanceTest.run_probe
    completed_measurement = base.RecoverableAcceptanceTest.completed_measurement

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="poochon-reviewer-continuation-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir(mode=0o700)
        self.repo = self.root / "project"
        self.repo.mkdir()
        self.env = {
            "HOME": str(self.home),
            "PATH": "/usr/bin:/bin",
            "POOCHON_OFFLINE": "1",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_ALLOW_PROTOCOL": "",
        }
        self.git("init", "--quiet")
        source = self.repo / "entry.py"
        source.write_text("def allowed(units):\n    return units <= 10\n", encoding="utf-8")
        self.git("add", source.name)
        self.git(
            "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Capacity predicate",
        )
        self.target = {"commit": self.git("rev-parse", "HEAD"), "tree": self.git("rev-parse", "HEAD^{tree}")}
        self.probe = self.write("primary.py", base.PROBE)
        self.readback = self.write("readback.py", base.READBACK)
        self.host = self.write(
            "synthetic-host.py", SYNTHETIC_HOST.replace("PRODUCT_PATH", repr(str(base.CLI.parent)))
            .replace("REPLACEMENT_ID", repr(REPLACEMENT)),
        )
        opened = self.cli(OWNER, "--begin", input_text="Check the capacity boundary.")
        self.mission = opened["mission"]
        self.assertEqual(opened["candidate"], self.target)
        self.request = Path(opened["request"])
        self.state = self.request.with_name("runs.json")
        self.assignment = self.cli(OWNER, "--local-review", "--assign", ORIGINAL, "--mission", self.mission)
        self.scope = {
            "v": 1, "target": self.target, "script": str(self.probe), "oracle": base.ORACLE,
            "source": {
                "file": source.name, "sha256": base.sha256(source),
                "answer": "The committed predicate owns the synthetic capacity limit.",
            },
        }
        self.original = self.review(ORIGINAL, "--freeze", self.payload("initial.json", {**self.scope, "plan": base.PLAN}),
                                    witnessed=True, host_actor=ORIGINAL)
        self.assertEqual(self.original["status"], "AWAITING_EVIDENCE")
        self.continuation = self.payload("continuation.json", {
            "v": 1, "previous": ORIGINAL, "reviewer": REPLACEMENT,
            "target": self.target, "reason": "CAPACITY_LIMIT",
        })

    def cli(self, actor, *args, input_text=None, expected=0, host_actor=None, child_parent=OWNER, diagnostic=None):
        env = {**self.env, "CODEX_THREAD_ID": actor}
        entry = base.CLI
        if host_actor is not None:
            entry = self.host
            env.update(FIXTURE_NATIVE_ACTOR=host_actor, FIXTURE_CHILD_PARENT=child_parent)
        process = subprocess.run(
            [sys.executable, "-EsB", str(entry), "project", *map(str, args)],
            cwd=self.repo, env=env, input=input_text, capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(process.returncode, expected, process.stdout + process.stderr)
        if expected:
            self.assertFalse(process.stdout)
            self.assertIn("NOT_VERIFIED", process.stderr)
            if diagnostic:
                self.assertIn(diagnostic + ".", process.stderr)
            return None
        return json.loads(process.stdout)

    def review(self, actor, operation, payload, *, witnessed=False, **kwargs):
        witness = ("--host-witness", base.sha256(payload)) if witnessed else ()
        return self.cli(actor, operation, payload, "--request", self.request, "--mission", self.mission,
                        *witness, **kwargs)

    def rotate(self, *, actor=OWNER, payload=None, witnessed=True, **kwargs):
        payload = payload or self.continuation
        witness = ("--host-witness", base.sha256(payload)) if witnessed else ()
        return self.cli(actor, "--continue-reviewer", payload, "--mission", self.mission, *witness, **kwargs)

    def assert_blocked(self, result, reviewer):
        self.assertEqual(result["status"], "REVIEWER_CONTINUATION_BLOCKED")
        self.assertEqual(result["verdict"], "NOT_VERIFIED")
        self.assertEqual(result["reviewer"], reviewer)
        self.assertEqual((result["dispatch"], result["remote"]), ("NOT_SENT", "NOT_CALLED"))

    def test_guide_keeps_explicit_candidate_worktree_without_writing_the_mission(self):
        worktree = self.root / "candidate checkout"
        self.git("worktree", "add", "--quiet", "--detach", str(worktree), "HEAD")
        before = {path.name: path.read_bytes() for path in self.request.parent.iterdir() if path.is_file()}
        guide = self.cli(OWNER, "--guide", "scope", "--mission", self.mission,
                         "--candidate-worktree", worktree)
        command = shlex.split(guide["commandPattern"])
        self.assertEqual(command[command.index("--candidate-worktree") + 1], str(worktree))
        self.assertEqual(guide["candidate"], self.target)
        self.assertEqual(guide["remote"], "NOT_CALLED_BY_GUIDE")
        after = {path.name: path.read_bytes() for path in self.request.parent.iterdir() if path.is_file()}
        self.assertEqual(before, after)
        self.cli(OWNER, "--guide", "scope", "--candidate-worktree", worktree, expected=2)

    def test_first_verification_requires_a_live_call_even_after_a_witnessed_freeze(self):
        before = self.state.read_bytes()
        receipt = self.completed_measurement(self.original["challenge"], "first-review")
        for options in ({}, {"witnessed": True}, {"witnessed": True, "host_actor": OWNER}):
            result = self.review(ORIGINAL, "--verify", receipt, **options)
            self.assertEqual((result["status"], result["verdict"]), ("REVIEWER_UNVERIFIED", "NOT_VERIFIED"))
            self.assertNotIn("report", result)
            self.assertEqual(before, self.state.read_bytes())
        self.review(OWNER, "--verify", receipt, expected=2, diagnostic="REVIEWER_IS_OWNER")
        self.review(OTHER, "--verify", receipt, expected=2, diagnostic="REVIEWER_NOT_ASSIGNED")
        verified = self.review(ORIGINAL, "--verify", receipt, witnessed=True, host_actor=ORIGINAL)
        self.assertEqual(("PASS", "PARTIAL"), (verified["verdict"], verified["missionVerdict"]))
        self.assertEqual("VERIFIED", verified["comparisonIntegrity"]["status"])
        self.assertNotEqual(verified["comparisonIntegrity"]["freeze"], verified["comparisonIntegrity"]["admission"])
        cold = self.cli(OWNER, "--continue", "--mission", self.mission)
        self.assertEqual(verified["comparisonIntegrity"], cold["comparisonIntegrity"])

    def test_unconfirmed_first_assignment_cannot_freeze_a_design(self):
        for flag in ("--freeze", "--retry-execution", "--extend"):
            packet = self.payload("new-review.json", {**self.scope, "plan": base.PLAN})
            before = self.state.read_bytes()
            blocked = self.review(ORIGINAL, flag, packet, witnessed=True)
            self.assertEqual(blocked["status"], "REVIEWER_UNVERIFIED")
            self.assertNotIn("challenge", blocked)
            self.assertEqual(before, self.state.read_bytes())
        self.cli("", "--continue", "--mission", self.mission, expected=2, diagnostic="HOST_IDENTITY_MISSING")

    def test_thread_id_and_payload_digest_cannot_replace_native_receipt(self):
        original = self.state.read_bytes()
        self.assertFalse((self.home / ".codex" / "sessions").exists())
        denied = self.rotate()
        self.assert_blocked(denied, ORIGINAL)
        self.assertEqual(denied["reviewRecovery"]["owner"], "ORIGINAL_SESSION")
        self.assertIn("original owner session", denied["reviewRecovery"]["nativeCall"])
        self.rotate(witnessed=False, host_actor=OWNER, expected=2)
        self.assert_blocked(self.rotate(host_actor=OTHER), ORIGINAL)
        self.assert_blocked(self.rotate(host_actor=OWNER, child_parent=OTHER), ORIGINAL)
        self.rotate(actor=OTHER, host_actor=OTHER, expected=2)
        self.assertEqual(self.state.read_bytes(), original)

    def test_owner_continuation_is_bound_to_current_review_and_exact_candidate(self):
        before = self.state.read_bytes()
        continuation = json.loads(self.continuation.read_bytes())
        for key, value in (
            ("previous", OTHER), ("reviewer", OWNER), ("reason", "UNSUPPORTED"),
            ("target", {**self.target, "tree": "0" * len(self.target["tree"])}),
        ):
            with self.subTest(changed=key):
                edited = self.payload("continuation-" + key + ".json", {**continuation, key: value})
                self.rotate(payload=edited, host_actor=OWNER, expected=2)
        self.assertEqual(self.state.read_bytes(), before)

    def test_assignment_rejects_unusable_addresses_before_pinning_the_reviewer(self):
        for address in ("/team/quality", "NATIVE_THREAD_ID", "assigned_agent"):
            with self.subTest(address=address):
                opened = self.cli(OWNER, "--begin", input_text="Review handoff " + address)
                args = ("--local-review", "--assign", address, "--mission", opened["mission"])
                self.cli(OWNER, *args, expected=2, diagnostic="REVIEWER_THREAD_REQUIRED")
                folder = Path(opened["request"]).parent
                self.assertFalse((folder / "local-assignment").exists())
                self.assertFalse((folder / "reviewer").exists())
                resumed = self.cli(OWNER, "--continue", "--mission", opened["mission"])
                self.assertEqual(resumed["status"], "LOCAL_HANDOFF")
                self.assertEqual(resumed["requestSha256"], opened["requestSha256"])
                self.assertIn("CODEX_THREAD_ID", resumed["reviewerSelection"])
                self.assertEqual(opened["reviewerSelection"], resumed["reviewerSelection"])
                assigned = self.cli(OWNER, "--local-review", "--assign", ORIGINAL, "--mission", opened["mission"])
                self.assertEqual(assigned["reviewer"], ORIGINAL)
                self.assertEqual(assigned["verdict"], "NOT_VERIFIED")
                self.assertNotIn("reviewerSelection", assigned)

    def test_assignment_delivers_a_bound_blank_form_once_without_a_second_read(self):
        assigned = self.assignment
        form = assigned['inputGuide']
        self.assertEqual(form['stage'], 'scope')
        self.assertTrue(form['templateOnly'])
        self.assertEqual(form['reviewer'], ORIGINAL)
        self.assertEqual(form['candidate'], self.target)
        self.assertEqual(form['template']['request'], assigned['requestSha256'])
        self.assertEqual(form['template']['design'], assigned['obligationDesign'])
        self.assertIn('--register-scope', form['commandPattern'])
        self.assertIn('--review-receipt', form['commandPattern'])
        self.assertIn('no comments', form['nativeCall'])
        self.assertIn('exec_command', form['nativeCall'])
        row = form['template']['obligations'][0]
        self.assertEqual(row['oracle'], {})
        self.assertIsNone(row['definition']['expected'])
        self.assertEqual(form['template']['frozenPlans']['OBLIGATION_ID']['failWhen'], [])
        self.assertEqual(form['environments'], ['ISOLATED', 'PRODUCTION'])
        self.assertIn("ISOLATED", form['fieldRules']['environment'])
        self.assertIsNone(form['template']['obligations'][0]['environment'])
        self.assertNotIn('inputGuide', self.original)
        self.assertNotIn('inputGuide', self.cli(OWNER, '--continue', '--mission', self.mission))
        self.assertNotIn(b'inputGuide', self.state.read_bytes())

    def test_bound_scope_preparation_keeps_decisions_and_registration_separate(self):
        guide = self.assignment["inputGuide"]
        cmd = shlex.split(guide["prepareCommand"])
        opts = cmd[cmd.index("project")+1:]
        original = self.state.read_bytes()
        row = dict(id="retained", case=dict(id="saved", type="PERSISTENCE"),
                   objective="Verify saved changes after reopening.", risk="Stored values could be lost.",
                   sourceRefs=["request:changes"], scopeStatus="REQUIRED", reason="Must persist on refresh.")
        business = dict(reason="Independent review of persistence.", obligations=[row])
        for actor, value in [(OTHER, business), (ORIGINAL, dict(business, revision=7)),
                             (ORIGINAL, dict(business, reason=None)), (ORIGINAL, {}),
                             (ORIGINAL, dict(business, obligations=[]))]:
            self.cli(actor, *opts, input_text=json.dumps(value), expected=2, diagnostic="REVIEW_INPUT_INVALID")
        self.assertEqual(original, self.state.read_bytes())
        draft = self.cli(ORIGINAL, *opts, input_text=json.dumps(business))
        self.assertEqual(draft["status"], "DRAFT_ONLY")
        self.assertEqual(draft["verdict"], "NOT_VERIFIED")
        self.assertEqual(original, self.state.read_bytes())
        path = Path(draft["draft"]["path"])
        self.addCleanup(path.unlink, missing_ok=True)
        self.assertEqual(path.resolve(strict=True), path)
        self.assertFalse(path.stat().st_mode & 0o077)
        fixed = {k:guide['template'][k] for k in guide['preparedFields']}
        self.assertEqual(json.loads(path.read_bytes()), dict(fixed, **business))
        self.assertEqual(draft['draft']['sha256'], base.sha256(path))
        command = shlex.split(draft['command'])
        args = command[command.index('project')+1:]
        denied = self.cli(ORIGINAL, *args, host_actor=OTHER)
        self.assertEqual(denied['verdict'], 'NOT_VERIFIED')
        self.assertEqual(original, self.state.read_bytes())
        result = self.cli(ORIGINAL, *args, host_actor=ORIGINAL)
        self.assertEqual(result['businessObligations']['action']['status'], 'REGISTERED')
        cold = self.cli(OWNER, '--continue', '--mission', self.mission)
        self.assertEqual(cold['businessObligations']['scope']['revision'], 1)
        self.assertEqual(cold['businessObligations']['admittedCount'], 0)

    def test_scope_requires_top_level_reason_and_real_input_path_without_leaking_details(self):
        current = self.cli(OWNER, '--current-report', '--mission', self.mission)
        scope = dict(v=1, target=self.target, request=current['requestSha256'], design=current['obligationDesign'],
                     revision=1, previous=None, reason='Review the requested private behavior.',
                     obligations=[dict(id='retained', case=dict(id='saved', type='PERSISTENCE'),
                         objective='Verify saved changes after reopening.', risk='Stored values could be lost.',
                         sourceRefs=['request:private_marker'], scopeStatus='REQUIRED',
                         reason='The saved value should persist.')])
        good = self.payload('private_marker.json', scope)
        parent_link = self.root/'private_alias'
        parent_link.symlink_to(good.parent, target_is_directory=True)
        link = self.root/'private_link.json'
        link.symlink_to(good)
        before = self.state.read_bytes()

        def reject(path, field):
            result = subprocess.run([sys.executable, '-EsB', str(self.host), 'project', '--register-scope',
                                     str(path), '--request', str(self.request), '--mission', self.mission,
                                     '--host-witness', base.sha256(good if field == 'real absolute path' else path)],
                                    cwd=self.repo, env=dict(self.env, CODEX_THREAD_ID=ORIGINAL,
                                    FIXTURE_NATIVE_ACTOR=ORIGINAL), capture_output=True, text=True, timeout=20)
            self.assertEqual(before, self.state.read_bytes())
            self.assertEqual(result.returncode, 2, result.stdout)
            self.assertFalse(result.stdout)
            self.assertIn('REVIEW_INPUT_INVALID', result.stderr)
            self.assertIn(field, result.stderr)
            for secret in (str(self.root), 'private_', 'saved changes', 'private behavior', self.mission):
                self.assertNotIn(secret, result.stderr)

        for i, value in enumerate((None, '', '   ', 'abc', 5, 'a'*1501)):
            with self.subTest(reason=i):
                reject(self.payload(f'invalid-{i}.json', dict(scope,reason=value)), 'top-level reason')
        with self.subTest(reason='missing'):
            reject(self.payload('missing.json',{k:v for k,v in scope.items() if k!='reason'}), 'top-level reason')
        for i, value in enumerate((link, parent_link/good.name, Path('private_marker.json'))):
            with self.subTest(path=i):
                reject(value, 'real absolute path')
        guide = self.cli(OWNER, '--guide', 'scope', '--mission', self.mission)
        self.assertIn('reason', guide['requiredFields'])
        self.assertIn('4', guide['fieldRules']['reason'])
        self.assertIn('real absolute path', guide['instruction'])
        for alias, canonical in (('/tmp/', '/private/tmp/'), ('/var/', '/private/var/')):
            self.assertIn(alias, guide['instruction'])
            self.assertIn(canonical, guide['instruction'])
        self.assertIsNone(guide['template']['reason'])
        self.assertEqual(before, self.state.read_bytes())
        registered = self.review(ORIGINAL,'--register-scope',good,witnessed=True,host_actor=ORIGINAL)
        self.assertEqual(registered['businessObligations']['scope']['revision'],1)

    def test_compact_scope_action_is_optional_and_does_not_mutate_the_record(self):
        current = self.cli(OWNER, '--current-report', '--mission', self.mission)
        named = dict(id='retained', case=dict(id='retained_case', type='PERSISTENCE'),
                     objective='Read the saved note after reopening.', risk='A saved change might disappear.',
                     sourceRefs=['request:note'], scopeStatus='REQUIRED', reason='The note must persist.')
        scope = self.payload('new-scope.json', dict(v=1, target=self.target, request=current['requestSha256'],
                  design=current['obligationDesign'], revision=1, previous=None,
                  reason='The original request requires independent readback.', obligations=[named]))
        args = ('--register-scope', scope, '--request', self.request, '--mission', self.mission,
                '--host-witness', base.sha256(scope), '--review-receipt')
        before = self.state.read_bytes()
        denied = self.cli(ORIGINAL, *args)
        self.assert_blocked(denied, ORIGINAL)
        self.assertIn('reviewRecovery', denied)
        self.assertNotIn('problem', denied['reviewRecovery'])
        self.assertNotIn('receiptOnly', denied)
        # A code-mode call with JS object keys cannot corroborate an admission.
        # Explain only this format failure and keep all evidence unchanged.
        sessions = self.home / '.codex/sessions/2026/01/02'
        sessions.mkdir(parents=True)
        trace = sessions / ('rollout-isolated-' + ORIGINAL + '.jsonl')
        trace.touch(mode=0o600)
        header = dict(type='session_meta', payload=dict(id=ORIGINAL))
        invalid = dict(type='response_item', payload=dict(type='custom_tool_call', name='exec',
            call_id='isolated', input='const r=await tools.exec_command({cmd:"private ' +
            base.sha256(scope) + '",workdir:"."});text(r.output);'))
        trace.write_text(json.dumps(header) + '\n' + json.dumps(invalid) + '\n')
        blocked = self.cli(ORIGINAL, *args)
        self.assert_blocked(blocked, ORIGINAL)
        self.assertEqual(blocked['reviewRecovery']['problem'], 'REVIEW_CALL_JSON_REQUIRED')
        self.assertIn('double-quoted', blocked['next'])
        self.assertNotIn('private ', json.dumps(blocked['reviewRecovery']))
        self.assertIn('Do not repeat', blocked['next'])
        self.assertEqual(before, self.state.read_bytes())
        reply = self.cli(ORIGINAL, *args, host_actor=ORIGINAL)
        self.assertTrue(reply['receiptOnly'])
        self.assertEqual(reply['missionVerdict'], 'NOT_VERIFIED')
        self.assertEqual(reply['businessObligations']['action']['status'], 'REGISTERED')
        self.assertEqual(reply['inputGuide']['stage'], 'freeze')
        guide = reply['inputGuide']
        self.assertEqual(guide['template']['oracle'], {})
        before_freeze = ' '.join(guide['constraints']).lower()
        self.assertIn('before cleanup', before_freeze)
        self.assertIn('each observation', before_freeze)
        self.assertIn('exit code', before_freeze)
        self.assertIn('stop before execution', before_freeze)
        self.assertIn('durable private paths outside disposable fixtures', before_freeze)
        admit = self.cli(OWNER, '--guide', 'admit', '--mission', self.mission)
        self.assertIn('Verify that admission names those exact paths.', ' '.join(admit['constraints']))
        self.assertIn('final durable private absolute paths', guide['evidenceForms']['admit']['paths'])
        self.assertNotIn('obligations', reply['businessObligations'])
        self.assertEqual(reply['reviewer'], ORIGINAL)
        stored = self.state.read_bytes()
        self.assertNotIn(b'receiptOnly', stored)
        full = self.cli(OWNER, '--current-report', '--mission', self.mission)
        self.assertEqual(stored, self.state.read_bytes())
        self.assertEqual(full['businessObligations']['obligations'][0]['objective'], named['objective'])
        self.assertEqual(reply['obligationArtifacts'], full['obligationArtifacts'])
        self.assertNotIn('receiptOnly', full)
        bad = subprocess.run([sys.executable, '-EsB', str(base.CLI), 'project', '--begin', '--review-receipt'],
                             cwd=self.repo, env=self.env, text=True, input="Do not create a check.", capture_output=True)
        self.assertEqual(bad.returncode, 2)
        self.assertIn('--review-receipt', bad.stderr)

    def test_independently_registered_scope_can_cold_read_before_execution(self):
        current = self.cli(OWNER, '--current-report', '--mission', self.mission)
        scope = dict(v=1, target=self.target, request=current['requestSha256'],
                     design=current['obligationDesign'], revision=1, previous=None,
                     reason='The original request defines two independent obligations.',
                     obligations=[
                         dict(id='capacity_limit', case=dict(id='capacity_case', type='FUNCTION'),
                              objective='Measure the authorized capacity limit.', risk='Excess units may be accepted.',
                              sourceRefs=['request:capacity'], scopeStatus='REQUIRED',
                              reason='The capacity check is explicitly required.'),
                         dict(id='durable_readback', case=dict(id='persisted_case', type='PERSISTENCE'),
                              objective='Verify the persisted result from an independent read.',
                              risk='A reported result may be absent on cold read.', sourceRefs=['request:readback'],
                              scopeStatus='REQUIRED', reason='The evidence must survive restart.'),
                     ])
        payload = self.payload('registered-scope.json', scope)
        before = self.state.read_bytes()
        denied = self.review(ORIGINAL, '--register-scope', payload, witnessed=True)
        self.assert_blocked(denied, ORIGINAL)
        self.assertEqual(denied['reason'], 'REVIEWER_UNVERIFIED')
        self.assertEqual(denied['reviewRecovery']['owner'], 'ASSIGNED_REVIEWER')
        self.assertIn('no comments', denied['reviewRecovery']['nativeCall'])
        self.assertIn('same', denied['next'])
        self.assertNotIn('inputGuide', denied)
        self.assertEqual(before, self.state.read_bytes())
        bad = copy.deepcopy(scope)
        bad['obligations'][1]['environment'] = 'private_fixture_name'
        invalid = self.payload('wrong-environment.json', bad)
        self.review(ORIGINAL, '--register-scope', invalid, witnessed=True, host_actor=ORIGINAL,
                    expected=2, diagnostic='REVIEW_INPUT_INVALID')
        self.assertEqual(before, self.state.read_bytes())
        registered = self.review(ORIGINAL, '--register-scope', payload, witnessed=True, host_actor=ORIGINAL)
        action = registered['businessObligations']['action']
        form = registered['inputGuide']
        self.assertEqual(form['stage'], 'freeze')
        self.assertEqual(form['scopePin'], action['pin'])
        handoff = form['evidenceForms']
        self.assertEqual(set(handoff), {'run', 'admit'})
        for stage, key in [('run', 'receipt'), ('admit', 'template')]:
            guide = self.cli(OWNER, '--guide', stage, '--mission', self.mission)
            self.assertEqual(handoff[stage][key], guide[key])
            self.assertIsNone(handoff[stage][key]['challenge'])
            self.assertNotIn('frozen', handoff[stage])
            self.assertNotIn('commandPattern', handoff[stage])
        self.assertIn('microseconds', handoff['run']['timing'])
        self.assertIn('startedAt < finishedAt', handoff['run']['timing'])
        self.assertIn('never', handoff['run']['timing'].lower())
        self.assertIsNone(handoff['run']['receipt']['exitCode'])
        self.assertIsNone(handoff['admit']['template']['proof']['review'])
        self.assertNotIn('evidenceForms', self.state.read_text())
        self.assertEqual(form['template']['oracle'], {})
        self.assertEqual(form['template']['target'], self.target)
        self.assertIsNone(form['template']['script'])
        self.assertIn('--freeze-obligation', form['commandPattern'])
        self.assertNotIn('inputGuide', self.state.read_text())
        self.assertEqual(action['status'], 'REGISTERED')
        self.assertNotIn('challenge', action)
        stored = json.loads(self.state.read_bytes())
        self.assertEqual(stored['runs'], json.loads(before)['runs'])
        self.assertEqual(stored['scopeLedger'][0]['pin'], action['pin'])
        first = self.cli(OWNER, '--current-report', '--mission', self.mission)
        second = self.cli(OWNER, '--current-report', '--mission', self.mission)
        self.assertEqual((first['missionVerdict'], first['executionStatus']), ('NOT_VERIFIED', 'NOT_STARTED'))
        self.assertEqual(first['currentReport'], second['currentReport'])
        self.assertEqual(first['obligationArtifacts'], second['obligationArtifacts'])
        self.assertEqual({task['caseId'] for task in first['missionHandoff']['tasks']}, {'capacity_case', 'persisted_case'})
        self.assertEqual(stored, json.loads(self.state.read_bytes()))

    def test_measurement_correction_requires_the_live_assigned_reviewer(self):
        current = self.cli(OWNER, '--current-report', '--mission', self.mission)
        requirement = dict(id='capacity_limit', objective='Enforce the capacity bound.',
                           risk='An over-capacity order could be accepted.', sourceRefs=['request:capacity'])
        scope = dict(v=1, target=self.target, request=current['requestSha256'], design=current['obligationDesign'],
                     revision=1, previous=None, reason='Capacity is the required acceptance criterion.',
                     obligations=[dict(requirement, case=dict(id='capacity_case', type='FUNCTION'),
                                       scopeStatus='REQUIRED', reason='The limit is explicit in the request.')])

        def witnessed_review(flag, name, packet):
            return self.review(ORIGINAL, flag, self.payload(name + '.json', packet),
                               witnessed=True, host_actor=ORIGINAL)['businessObligations']

        previous = witnessed_review('--register-scope', 'capacity-scope', scope)['scope']['pin']
        old_script = 'sampled = min(units, 10)'
        new_script = 'sampled = units'
        probe = base.SCRIPT_SETUP + """\
import json
from entry import allowed

challenge, side = sys.argv[1:]
marker = "POOCHON_OBSERVATION " if side == "primary" else "POOCHON_READBACK "
for branch, units in (("control", 10), ("variant", 11)):
    MEASURE
    actual = allowed(sampled)
    print(f"{side} {branch}: requested={units}, sampled={sampled}, allowed={actual}")
    print(marker + json.dumps(dict(v=1, challenge=challenge, branch=branch,
                                   values=dict(allowed=actual))))
"""

        def measure(revision, measurement):
            key = f'capacity-{revision}'
            script = self.write(key + '.py', probe.replace('MEASURE', measurement))
            plan = dict(self.scope, script=str(script), request=scope['request'], design=scope['design'],
                        obligation=dict(requirement, revision=revision, scope='Local capacity fixture.',
                                        applicability=dict(status='APPLICABLE', reason='Uses the exact fixture.'),
                                        prerequisites=[], dependencies=[], required=True, method='CONTROLLED_COMPARISON',
                                        evidencePolicy=dict(environment='ISOLATED', evidence='INDEPENDENT_RERUN',
                                                            maxAgeSeconds=300)))
            challenge = witnessed_review('--freeze-obligation', key + '-freeze', plan)['action']['challenge']
            observations, extracts, runs, outputs, executions = {}, {'control': [], 'variant': []}, {}, {}, {}
            for side, actor, kind in (('primary', OWNER, 'EXECUTE'), ('readback', ORIGINAL, 'INDEPENDENT_RERUN')):
                command = [sys.executable, '-EsB', str(script), challenge, side]
                started = base.timestamp()
                process = subprocess.run(command, cwd=self.repo, env=self.env, capture_output=True,
                                         text=True, timeout=15)
                execution = dict(command=shlex.join(command), startedAt=started, finishedAt=base.timestamp(),
                                 exitCode=process.returncode)
                self.assertEqual(0, process.returncode, process.stderr)
                output = self.write(f'{key}-{side}.stdout', process.stdout)
                lines = process.stdout.splitlines()
                for index, branch in ((0, 'control'), (2, 'variant')):
                    extracts[branch].append(lines[index])
                    if side == 'primary':
                        observations[branch] = json.loads(lines[index + 1].split(' ', 1)[1])['values']
                receipt = dict(execution, v=1, challenge=challenge, candidate=self.target['commit'],
                               tree=self.target['tree'], scriptSha256=base.sha256(script),
                               outputSha256=base.sha256(output), actor=actor, context=side,
                               kind=kind, environment='ISOLATED', objectRef='capacity-fixture')
                runs[side] = str(self.payload(f'{key}-{side}.json', receipt))
                outputs[side], executions[side] = str(output), execution
            observed = self.payload(key + '-observed.json', dict(v=1, challenge=challenge, observations=observations))
            proof = dict(raw=outputs['primary'], observations=str(observed), runs=runs,
                         execution=dict(executions['primary'], replay=outputs['readback'], extracts=extracts, count=2),
                         review='The two processes ran the same pinned measurement independently.',
                         gaps='Only the synthetic capacity fixture is covered.')
            view = witnessed_review('--verify-obligation', key + '-admit', dict(v=1, challenge=challenge, proof=proof))
            return view, extracts['variant']

        failed, (primary_excerpt, independent_excerpt) = measure(1, old_script)
        rerun, _ = measure(2, new_script)
        self.assertEqual(('FAIL', 'PASS'), (failed['action']['decision'], rerun['action']['decision']))
        self.assertEqual(('FAIL', 'CONFLICT'), (rerun['verdict'], rerun['obligations'][0]['reason']))
        correction = dict(kind='TEST_MEASUREMENT_ERROR', obligation=requirement['id'],
                          failure=failed['action']['pin'], replacement=rerun['action']['pin'],
                          assertions=['变体 · allowed'], reason='The old measurement clamped excess units to capacity.',
                          evidence=dict(originalScript=old_script, replacementScript=new_script, primary=primary_excerpt,
                                        independent=independent_excerpt))
        packet = dict(scope, revision=2, previous=previous, measurementCorrections=[correction])
        correction_path = self.payload('capacity-correction.json', packet)
        before = self.state.read_bytes()
        self.review(OWNER, '--register-scope', correction_path, witnessed=True, host_actor=OWNER,
                    expected=2, diagnostic='REVIEWER_IS_OWNER')
        self.assertEqual(before, self.state.read_bytes())
        # The unmodified CLI cannot authenticate a copied reviewer thread ID and file digest.
        blocked = self.review(ORIGINAL, '--register-scope', correction_path, witnessed=True)
        self.assert_blocked(blocked, ORIGINAL)
        self.assertEqual('REVIEWER_UNVERIFIED', blocked['reason'])
        self.assertEqual(before, self.state.read_bytes())

        # Remove both measurements from the temporary runner before independent review.
        # The two separately retained challenges must supply all original bytes.
        for version in (1, 2):
            for suffix in ('.py', '-primary.stdout', '-readback.stdout', '-primary.json',
                           '-readback.json', '-observed.json'):
                (self.root / f'capacity-{version}{suffix}').unlink()
        accepted = self.review(ORIGINAL, '--register-scope', correction_path, witnessed=True, host_actor=ORIGINAL)
        self.assertEqual('REGISTERED', accepted['businessObligations']['action']['status'])
        stored = json.loads(self.state.read_bytes())
        self.assertEqual(json.loads(before)['businessObligations'], stored['businessObligations'])
        self.assertEqual(json.loads(before)['scopeLedger'], stored['scopeLedger'][:-1])
        cold = self.cli(OWNER, '--current-report', '--mission', self.mission)['businessObligations']
        self.assertEqual('PASS', cold['verdict'])
        retained, replacement = cold['obligations'][0]['receipts']
        self.assertEqual(('FAIL', correction['failure'], 'MEASUREMENT_ERROR'),
                         (retained['decision'], retained['pin'], retained['disposition']))
        self.assertEqual(('PASS', correction['replacement']), (replacement['decision'], replacement['pin']))

    @unittest.skipUnless(sys.platform == "darwin", "Atomic Skill exchange is supported on macOS")
    def test_published_preview_upgrade_recovers_the_same_formal_mission(self):
        receipt = self.completed_measurement(self.original['challenge'], 'before-upgrade')
        comparison = self.review(ORIGINAL, '--verify', receipt, witnessed=True, host_actor=ORIGINAL)
        self.assertEqual(comparison['verdict'], 'PASS')
        design = json.loads(self.request.with_name('local-design.json').read_bytes())
        scope = dict(v=1, target=self.target, request=comparison['requestSha256'],
                     design=design['assignment'], revision=1, previous=None,
                     reason='Register the required capacity and durability checks.', obligations=[
                         dict(id=identity, case=dict(id=identity, type=kind), objective=objective,
                              risk=risk, sourceRefs=['request:capacity'], scopeStatus='REQUIRED',
                              reason='The case is required for the original acceptance.')
                         for identity, kind, objective, risk in (
                             ('capacity_limit', 'FUNCTION', 'Measure the capacity limit.',
                              'Excess units may be accepted.'),
                             ('durable_readback', 'PERSISTENCE', 'Read the persisted result after restart.',
                              'A reported result may be missing on cold read.'),
                         )])
        registered = self.review(ORIGINAL, '--register-scope', self.payload('upgrade-scope.json', scope),
                                 witnessed=True, host_actor=ORIGINAL)
        previous_pin = registered['businessObligations']['scope']['pin']
        scope.update(revision=2, previous=previous_pin, reason='Preserve both cases in the current review.')
        successor = self.review(ORIGINAL, '--register-scope', self.payload('upgrade-successor.json', scope),
                                witnessed=True, host_actor=ORIGINAL)
        current_pin = successor['businessObligations']['scope']['pin']

        def mission_files():
            return {path.relative_to(self.home): base.sha256(path)
                    for path in (self.home / '.poochon').rglob('*') if path.is_file()}

        def install(script, *args):
            result = subprocess.run([sys.executable, '-ISB', str(script), '--project', '.', *args],
                                    cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

        installed = self.repo / '.agents' / 'skills' / 'poochon' / 'room.py'

        def read_installed():
            result = subprocess.run([sys.executable, '-EsB', str(installed), 'project', '--continue',
                                     '--mission', self.mission], cwd=self.repo,
                                    env={**self.env, 'CODEX_THREAD_ID': OWNER},
                                    capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            view = json.loads(result.stdout)
            self.assertEqual((view['mission'], view['request'], view['requestSha256'], view['candidate'],
                              view['reviewer'], view['dispatch'], view['remote']),
                             (self.mission, str(self.request), base.sha256(self.request), self.target,
                              ORIGINAL, 'NOT_SENT', 'NOT_CALLED'))
            return view

        originals = mission_files()
        product = base.CLI.parents[1]
        legacy = product / 'site' / 'preview-3.2' / 'poochon-install.py'
        self.assertEqual(base.sha256(legacy), 'ac1620feff60694e0217ff7c6f6b5686c21d3fc367bfb61e77a1d6034f5c575a')
        self.assertIn('Installed', install(legacy))
        old = read_installed()
        self.assertEqual(old['verdict'], 'PASS')
        self.assertNotIn('businessObligations', old)
        self.assertNotIn('assuranceSnapshot', old)
        self.assertEqual(mission_files(), originals)

        # The website intentionally stays on the published client during development.
        stable = product / 'site' / 'preview-3.3' / 'poochon-install.py'
        self.assertIn('Upgraded', install(stable, '--upgrade'))
        stable_view = read_installed()
        self.assertEqual(stable_view['clientVersion'], 'r2.3-preview.3.3-p04.7')
        self.assertEqual(stable_view['businessObligations']['scope']['pin'], current_pin)
        self.assertEqual(stable_view['missionVerdict'], 'PARTIAL')
        self.assertEqual(mission_files(), originals)
        self.assertIn('Upgraded', install(product / 'install.py', '--upgrade'))
        recovered = read_installed()
        self.assertEqual(recovered['clientVersion'], successor['clientVersion'])
        self.assertEqual((recovered['missionVerdict'], recovered['acceptance']), ('PARTIAL', 'OPEN'))
        self.assertEqual((recovered['legacyComparison']['status'], recovered['report']), ('PASS', old['report']))
        view = recovered['businessObligations']
        self.assertEqual((view['scope']['revision'], view['scope']['pin'], view['scope']['candidateBound']),
                         (2, current_pin, True))
        self.assertEqual([item['pin'] for item in view['scopeHistory']], [previous_pin])
        self.assertEqual(view['declaredRequired'], ['capacity_limit', 'durable_readback'])
        self.assertEqual(recovered, read_installed())
        self.assertEqual(mission_files(), originals)

    def test_completed_candidate_proof_and_report_survive_idempotent_rotation(self):
        receipt = self.completed_measurement(self.original["challenge"], "before-rotation")
        completed = self.review(ORIGINAL, "--verify", receipt, witnessed=True, host_actor=ORIGINAL)
        self.assertEqual((completed["status"], completed["verdict"]), ("INDEPENDENT_COMPARISON", "PASS"))
        request_before = self.request.read_bytes()
        run_before = json.loads(self.state.read_bytes())["runs"][0]
        report = Path(completed["report"])
        report_before = report.read_bytes()

        rotated = self.rotate(host_actor=OWNER)
        self.assertEqual(rotated["status"], "REVIEWER_CONTINUED")
        self.assertEqual(rotated["reviewer"], REPLACEMENT)
        self.assertEqual(rotated["verdict"], "NOT_VERIFIED")
        self.assertEqual((rotated["mission"], rotated["candidate"]), (self.mission, self.target))
        rotated_state = self.state.read_bytes()
        self.assertEqual(self.rotate(host_actor=OWNER), rotated)
        self.assert_blocked(self.rotate(), REPLACEMENT)
        self.assertEqual(self.state.read_bytes(), rotated_state)
        self.assertEqual(self.request.read_bytes(), request_before)
        history = json.loads(rotated_state)
        self.assertEqual(history["runs"], [run_before])
        row, = history["reviewerContinuations"]
        self.assertEqual((row["from"], row["to"], row["reason"]), (ORIGINAL, REPLACEMENT, "CAPACITY_LIMIT"))

        continued = self.cli(OWNER, "--continue", "--mission", self.mission)
        self.assertEqual(continued["reviewer"], REPLACEMENT)
        for key in ("status", "verdict", "checks", "report", "scope", "acceptance", "designDigest"):
            self.assertEqual(continued[key], completed[key], key)
        self.assertEqual(report.read_bytes(), report_before)
        self.review(ORIGINAL, "--verify", receipt, witnessed=True, host_actor=ORIGINAL, expected=2)
        self.assertEqual(self.state.read_bytes(), rotated_state)

    def test_pending_candidate_requires_same_freeze_and_new_challenge(self):
        previous_challenge = self.original["challenge"]
        previous_run = json.loads(self.state.read_bytes())["runs"][0]
        stale = self.completed_measurement(previous_challenge, "superseded")
        self.assertEqual(self.rotate(host_actor=OWNER)["status"], "REVIEWER_CONTINUED")
        rotated_state = self.state.read_bytes()
        self.review(ORIGINAL, "--verify", stale, witnessed=True, host_actor=ORIGINAL, expected=2)
        self.review(REPLACEMENT, "--verify", stale, witnessed=True, host_actor=REPLACEMENT, expected=2)
        extension = self.payload("additional-check.json", {
            **self.scope, "plan": base.PLAN,
            "obligation": {"id": "additional", "label": "Additional capacity concern", "gap": None},
        })
        self.review(REPLACEMENT, "--extend", extension, witnessed=True, host_actor=REPLACEMENT,
                    expected=2, diagnostic="COVERAGE_EXTENSION_BLOCKED")

        freeze = {**self.scope, "designDigest": self.original["designDigest"]}
        changed_oracle = copy.deepcopy(freeze["oracle"])
        changed_oracle["variant"]["allowed"] = True
        mismatch = self.payload("changed-oracle.json", {**freeze, "oracle": changed_oracle})
        self.review(REPLACEMENT, "--freeze", mismatch, witnessed=True, host_actor=REPLACEMENT,
                    expected=2, diagnostic="FROZEN_DESIGN_SCOPE_MISMATCH")
        alternate_script = self.write("alternate-primary.py", base.PROBE)
        for key, value in (
            ("designDigest", "0" * 64),
            ("script", str(alternate_script)),
            ("source", {**freeze["source"], "answer": "The original committed source question was rewritten."}),
        ):
            with self.subTest(changed=key):
                edited = self.payload("changed-" + key + ".json", {**freeze, key: value})
                self.review(REPLACEMENT, "--freeze", edited, witnessed=True, host_actor=REPLACEMENT, expected=2)
        freeze_path = self.payload("replacement-freeze.json", freeze)
        self.assert_blocked(self.review(REPLACEMENT, "--freeze", freeze_path, host_actor=REPLACEMENT), REPLACEMENT)
        self.assert_blocked(self.review(REPLACEMENT, "--freeze", freeze_path, witnessed=True), REPLACEMENT)
        self.assertEqual(self.state.read_bytes(), rotated_state)

        frozen = self.review(REPLACEMENT, "--freeze", freeze_path, witnessed=True, host_actor=REPLACEMENT)
        self.assertEqual(frozen["status"], "AWAITING_EVIDENCE")
        self.assertEqual((frozen["mission"], frozen["candidate"]), (self.mission, self.target))
        self.assertEqual(frozen["designDigest"], self.original["designDigest"])
        self.assertNotEqual(frozen["challenge"], previous_challenge)
        self.assertEqual(frozen["attempts"][0]["state"], "REVIEWER_SUPERSEDED")
        previous, replacement = json.loads(self.state.read_bytes())["runs"]
        self.assertEqual(previous, previous_run)
        self.assertEqual(replacement["reviewerResumes"], previous_challenge)
        for key in ("source", "script", "target", "design", "request"):
            self.assertEqual(replacement["anchor"][key], previous["anchor"][key], key)

        frozen_state = self.state.read_bytes()
        self.review(REPLACEMENT, "--verify", stale, witnessed=True, host_actor=REPLACEMENT, expected=2)
        fresh = self.completed_measurement(frozen["challenge"], "successor")
        self.assert_blocked(self.review(REPLACEMENT, "--verify", fresh, host_actor=REPLACEMENT), REPLACEMENT)
        self.assertEqual(self.state.read_bytes(), frozen_state)
        compared = self.review(REPLACEMENT, "--verify", fresh, witnessed=True, host_actor=REPLACEMENT)
        self.assertEqual((compared["status"], compared["verdict"]), ("INDEPENDENT_COMPARISON", "PASS"))
        self.assertEqual(compared["scope"], "REVIEWED_OBSERVATIONS_ONLY")
        self.assertEqual(compared["acceptance"], "OPEN")
        self.assertEqual(self.cli(OWNER, "--continue", "--mission", self.mission), compared)



class NativeReviewFrameTest(unittest.TestCase):
    def test_action_receipt_preserves_limits_and_never_claims_a_test_ran(self):
        from room import review_receipt
        for action in (dict(status='FROZEN', id='capacity', challenge='x'),
                       dict(status='ADMITTED', id='capacity', decision='FAIL', pin='p'),
                       dict(status='UNCHANGED', id='capacity', decision='PASS', pin='q')):
            view = dict(mission='local', missionVerdict='FAIL', candidate={'commit':'a'}, next='Review conflicts.',
                        executionStatus='INCOMPLETE', acceptance='OPEN', reason='CONFLICT',
                        businessObligations=dict(action=action, verdict='FAIL', openScope=True,
                            obligations=[dict(id='capacity',status='CONFLICT',reason='CONFLICT')]),
                        missionHandoff=dict(state='INCOMPLETE', nextAction='Do not rerun.', tasks=[dict(id='t')]))
            original = copy.deepcopy(view)
            reply = review_receipt(view)
            self.assertEqual(view, original)
            for k in ('missionVerdict','next','candidate','executionStatus','acceptance','reason'):
                self.assertEqual(reply[k], view[k])
            self.assertEqual(reply['businessObligations']['action'],action)
            self.assertEqual(reply['businessObligations']['verdict'],'FAIL')
            self.assertTrue(reply['businessObligations']['openScope'])
            self.assertEqual(reply['missionHandoff']['nextAction'], 'Do not rerun.')
            self.assertNotIn('tasks', reply['missionHandoff'])
            self.assertNotIn('obligations', reply['businessObligations'])
        for failed in ({'reason':'UNVERIFIED'}, {'businessObligations': {'action': {'status':'BLOCKED'}}}):
            self.assertEqual(review_receipt(failed),failed)

    def test_only_unusable_unstarted_legacy_assignments_route_to_the_original_owner(self):
        import test_business_obligations as product
        from display import evidence_recovery, render_current_quality
        runtime = product.session
        view = dict(host="Codex", status="AWAITING_LOCAL_DESIGN", verdict="NOT_VERIFIED",
                    reviewer="old_role_label", candidate=dict(commit="a"*40, tree="b"*40))
        for change in (dict(host="claude-code"), dict(reviewer=ORIGINAL), dict(reviewer=None),
                       dict(verdict="FAIL"), dict(status="REVIEW_OUTDATED"),
                       dict(attachmentGaps=[1]), dict(businessObligations={"scope": {"revision": 1}})):
            self.assertFalse(runtime._unusable_assignment(dict(view, **change)))
        for phase in ("AWAITING_LOCAL_DESIGN", "DESIGN_RECEIVED", "ADVISORY_STRATEGY_RECEIVED"):
            self.assertTrue(runtime._unusable_assignment(dict(view, status=phase)))
        view.update(reviewRecovery=dict(problem="REVIEWER_THREAD_REQUIRED", owner="ORIGINAL_SESSION",
                                        operation="--continue-reviewer"))
        view["next"] = evidence_recovery(view)
        for stage in ("scope", "freeze", "admit", "recovery"):
            guide = runtime.project_guide(stage, view)
            self.assertNotIn("commandPattern", guide)
            self.assertIn("original Codex conversation", guide["next"])
            self.assertEqual(guide["reviewRecovery"]["operation"], "--continue-reviewer")
            self.assertEqual("ORIGINAL_SESSION", guide["reviewRecovery"]["owner"])
        for request, expected in (("Check recovery.", "independent replacement reviewer"), ("核查恢复流程。", "回到原 Codex 会话")):
            page = render_current_quality(dict(view, request=request))
            self.assertIn(expected, page)
            self.assertNotIn("Have the assigned independent reviewer freeze", page)
            self.assertNotIn("--continue-reviewer", page)
        for host in ("Codex", "claude-code"):
            hint = runtime._review_instruction(host, continuation=True)
            self.assertIn("original owner session", hint)
            self.assertNotIn("assigned", hint)

    def test_review_instructions_match_only_the_active_host(self):
        import test_business_obligations as product
        for host, expected, forbidden in [('Codex', 'exec_command', 'Bash'), ('claude-code', 'Bash', 'exec_command')]:
            for stage in ('scope', 'freeze', 'admit'):
                form = product.session.project_guide(stage, dict(host=host, candidate={'commit':'a', 'tree':'b'}))
                self.assertIn(expected, form['nativeCall'])
                self.assertNotIn(forbidden, form['nativeCall'])
                self.assertEqual("Recover a missing reviewer" in form['nativeCall'], host == 'Codex')
                if host == 'Codex':
                    self.assertIn('{"cmd":"', form['nativeCall'])
                    self.assertIn('"workdir":"', form['nativeCall'])
                    self.assertIn('double-quoted', form['nativeCall'])
                self.assertTrue(form['templateOnly'])

    def test_freeze_guide_reports_obligation_revisions_across_candidates(self):
        import test_business_obligations as product
        view = dict(host="Codex", candidate={"commit": "candidate", "tree": "tree"},
                    businessObligations={
                        "scope": {"pin": "active", "candidateBound": True},
                        "obligations": [
                            {"id": "saved", "revision": 2, "scopeStatus": "REQUIRED"},
                            {"id": "isolation", "scopeStatus": "OPTIONAL"},
                            {"id": "new_case", "scopeStatus": "REQUIRED"},
                            {"id": "later", "scopeStatus": "DEFERRED"},
                        ],
                        "history": [
                            {"id": "saved", "revision": 1},
                            {"id": "isolation", "revision": 4},
                            {"id": "isolation", "revision": 3},
                            {"id": "later", "revision": 1},
                        ],
                    })
        guide = product.session.project_guide("freeze", view)
        self.assertEqual(guide["obligationRevisions"], {
            "saved": {"recorded": 2, "unchangedPlan": 2, "revisedPlan": 3},
            "isolation": {"recorded": 4, "unchangedPlan": 4, "revisedPlan": 5},
            "new_case": {"recorded": None, "firstPlan": 1},
        })
        self.assertIsNone(guide["template"]["obligation"]["revision"])
        self.assertEqual(guide["template"]["oracle"], {})
        self.assertIn("plain text string", guide["fieldRules"]["obligation.scope"])
        self.assertIn("maxAgeSeconds", guide["fieldRules"]["obligation.evidencePolicy"])
        self.assertEqual(guide["policy"]["SINGLE_EXECUTION"],
                         guide["examples"]["methodAndEvidenceKind"]["evidence"])
        self.assertIsNone(guide["template"]["obligation"]["scope"])
        self.assertIsNone(guide["template"]["obligation"]["evidencePolicy"]["maxAgeSeconds"])

    def test_associated_rollouts_are_not_the_current_actor(self):
        from unittest.mock import patch
        import test_business_obligations as product
        with tempfile.TemporaryDirectory() as d:
            home = Path(d).resolve()
            sessions = home / '.codex/sessions/2026/01/02'
            sessions.mkdir(parents=True)
            current = sessions / ('rollout-one-' + OWNER + '.jsonl')
            extra = sessions / ('rollout-one-' + OWNER + '_unrelated.jsonl')
            extra.write_text('unrelated context, never read')
            current.touch(mode=0o600)
            current.write_text(json.dumps(dict(type='session_meta', payload=dict(id=OWNER))) + '\n')
            with patch.object(Path, 'home', return_value=home):
                native = product.session.native_session
                self.assertEqual(current, native(OWNER)[0])
                current.chmod(0o620)
                with self.assertRaises(ValueError):
                    native(OWNER)
                current.chmod(0o600)
                duplicate = sessions / ('rollout-two-' + OWNER + '.jsonl')
                duplicate.touch(mode=0o600)
                duplicate.write_bytes(current.read_bytes())
                with self.assertRaises(ValueError):
                    native(OWNER)
                current.unlink()
                duplicate.write_text(json.dumps(dict(type='session_meta', payload=dict(id=OTHER))))
                with self.assertRaises(ValueError):
                    native(OWNER)

    def test_only_a_unique_pending_frame_can_select_a_resumed_transcript(self):
        from unittest.mock import patch
        from datetime import datetime, timedelta, timezone
        import shlex
        import test_business_obligations as product
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            sessions = root / '.codex/sessions/2026/02/02'
            sessions.mkdir(parents=True)
            first = sessions / ('rollout-one-' + OWNER + '.jsonl')
            resumed = sessions / ('rollout-two-' + OWNER + '_' + OTHER + '.jsonl')
            first.touch(mode=0o600)
            resumed.touch(mode=0o600)
            header = json.dumps(dict(type='session_meta', payload=dict(id=OWNER))) + '\n'
            proof = root / 'request.dat'
            proof.write_text('isolated test')
            pin = product.session.snapshot(proof)['sha256']
            argv = [str(base.CLI), '--host-witness', pin]
            payload = dict(name='exec_command', type='function_call', call_id='frame', arguments=json.dumps(
                dict(workdir=str(Path.cwd()), cmd=shlex.join([sys.executable, '-ISB'] + argv))))
            current = datetime.now(timezone.utc)
            def frame(when, item):
                return json.dumps(dict(type='response_item', timestamp=when.isoformat(), payload=item)) + '\n'
            pending = frame(current, payload)
            closed = frame(current, dict(type='function_call_output', call_id='frame'))
            with patch.object(Path, 'home', return_value=root), patch.object(sys, 'argv', argv):
                witness = product.session.native_review_call
                first.write_text(header + pending + closed)
                # The public instruction must produce a verifiable call with exact JSON.
                guide = product.session._review_instruction('Codex')
                example = guide[guide.index('const r='):guide.index('text(r.output);')+len('text(r.output);')]
                call = example.replace('{"cmd":"COMMAND","workdir":"PROJECT_ROOT"}', payload['arguments'])
                native = dict(name='exec', type='custom_tool_call', call_id='code', input=call)
                resumed.write_text(header + frame(current, native))
                self.assertEqual(len(witness(OWNER, proof, pin)), 64)
                with resumed.open('a') as stream:
                    stream.write(frame(current, dict(type='custom_tool_call_output', call_id='code')))
                with self.assertRaises(ValueError):
                    witness(OWNER, proof, pin)
                resumed.write_text(header + pending)
                self.assertEqual(len(witness(OWNER, proof, pin)), 64)
                resumed.write_text(header + pending + frame(current, dict(payload, call_id='concurrent')))
                with self.assertRaises(ValueError):
                    witness(OWNER, proof, pin)
                resumed.write_text(header + pending)
                first.write_text(header + pending)
                with self.assertRaises(ValueError):
                    witness(OWNER, proof, pin)
                first.write_text(header + frame(current - timedelta(minutes=4), payload))
                resumed.write_text(header + pending + closed)
                with self.assertRaises(ValueError):
                    witness(OWNER, proof, pin)
                resumed.write_text(header.replace(OWNER, ORIGINAL) + pending)
                with self.assertRaises(ValueError):
                    witness(OWNER, proof, pin)

    def test_literal_offline_sandbox_keeps_native_interpreter_checks(self):
        import test_business_obligations as product
        python = [str(Path(sys.executable).resolve()), '-ISB']
        bound = ['env', 'POOCHON_OFFLINE=1']
        profile = ['/usr/bin/sandbox-exec', '-p', '(version 1)(allow default)(deny network*)']
        check = product.session._check_review_interpreter
        for prefix in (python, bound + python, bound + profile + python):
            check(prefix)
        # Without the env binding, strict interpreter lookup sees the wrapper
        # itself. Hosts without sandbox-exec reject it during path resolution.
        missing = sys.platform != 'darwin' and not Path(profile[0]).exists()
        with self.assertRaises(FileNotFoundError if missing else ValueError):
            check(profile + python)
        for prefix in (bound + profile[:-1] + ['(version 1)(allow default)'] + python,
                       bound + profile + ['sh', '-c'] + python, bound + ['HOME=other'] + python,
                       bound + profile + python + ['-c'], ['env', 'POOCHON_OFFLINE=0'] + python):
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                check(prefix)


class DurableReadbackTest(unittest.TestCase):
    def test_freeze_allocates_private_originals_per_challenge_outside_fixture(self):
        from session import evidence_location
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home).resolve()
            key = 'a' * 64
            first = evidence_location(folder, key, create=True)
            path = Path(first['directory'])
            self.assertEqual(path.parent, folder)
            self.assertEqual(path.stat().st_mode & 0o777, 0o700)
            with tempfile.TemporaryDirectory() as scratch:
                source = Path(scratch) / 'actual.txt'
                source.write_bytes(b'actual row from the native test')
                (path / 'primary.txt').write_bytes(source.read_bytes())
            self.assertEqual(evidence_location(folder, key, create=False), first)
            self.assertEqual((path / 'primary.txt').read_bytes(), b'actual row from the native test')
            other = evidence_location(folder, 'b' * 64, create=False)
            self.assertNotEqual(other, first)
            self.assertFalse(Path(other['directory']).exists())
            path.chmod(0o755)
            with self.assertRaises(ValueError):
                evidence_location(folder, key, create=True)
            path.chmod(0o700)
            Path(other['directory']).symlink_to(path)
            with self.assertRaises(ValueError):
                evidence_location(folder, 'b' * 64, create=True)
            with self.assertRaises(ValueError):
                evidence_location(folder, '../outside', create=True)


if __name__ == "__main__":
    unittest.main()
