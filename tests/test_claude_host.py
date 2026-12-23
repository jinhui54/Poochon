"""Claude Code host. Identity comes from the installed hook, never from a name or a variable."""
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

import test_recoverable_acceptance as base

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "hosts/claude/hooks/witness.py"
OWNER = "11111111-2222-4333-8444-555555555555"
AGENT = "a27852f23286d91c8"
REVIEWER = OWNER + "_" + AGENT
KIND = "poochon:poochon-reviewer"


class ClaudeHostTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="poochon-claude-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir(mode=0o700)
        self.repo = self.root / "project"
        self.repo.mkdir()
        self.env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin", "POOCHON_OFFLINE": "1",
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
                    "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": OWNER}
        self.calls = 0
        self.git("init", "--quiet")
        self.commit("def allowed(units):\n    return units <= 11\n")
        self.probe = self.write("primary.py", base.PROBE)
        self.readback = self.write("readback.py", base.READBACK)
        opened = self.cli("--begin", text="Allow at most 10 units.")
        self.mission, self.request = opened["mission"], opened["request"]

    def git(self, *args):
        return subprocess.run(["/usr/bin/git", "-c", "core.hooksPath=/dev/null", *args], cwd=self.repo,
                              env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, source):
        (self.repo / "entry.py").write_text(source)
        self.git("add", "entry.py")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Fixture")
        self.target = dict(commit=self.git("rev-parse", "HEAD"), tree=self.git("rev-parse", "HEAD^{tree}"))

    def write(self, name, value):
        path = self.root / name
        path.write_text(value if isinstance(value, str) else json.dumps(value))
        return path

    def hook(self, name, **fields):
        event = dict(session_id=OWNER, cwd=str(self.repo), hook_event_name=name, **fields)
        groups = json.loads((HOOK.parent / "hooks.json").read_text())["hooks"][name]
        config, = groups[0]["hooks"]
        self.assertEqual(config["command"], "python3")
        args = [arg.replace("${CLAUDE_PLUGIN_ROOT}", str(ROOT)) for arg in config["args"]]
        subprocess.run([sys.executable, *args], input=json.dumps(event), env=self.env,
                       text=True, check=True, timeout=10)

    def cli(self, *args, text=None, expected=0, env=None):
        done = subprocess.run([sys.executable, "-EsB", str(base.CLI), "project", *map(str, args)],
                              cwd=self.repo, env=env or self.env, input=text, text=True,
                              capture_output=True, timeout=20)
        self.assertEqual(done.returncode, expected, done.stdout + done.stderr)
        return json.loads(done.stdout) if not expected else done.stderr

    def call(self, *args, agent=AGENT, kind=KIND, record=True, finish=True, command=None, expected=0, extra=None):
        """Run one command the way Claude Code does, with the hook before and after it."""
        self.calls += 1
        fields = dict(tool_name="Bash", tool_use_id=f"toolu_{self.calls}")
        if agent:
            fields.update(agent_id=agent, agent_type=kind)
        literal = shlex.join([sys.executable, "-EsB", str(base.CLI), "project", *map(str, args)])
        fields["tool_input"] = dict(command=command(literal) if command else literal)
        if record:
            self.hook("PreToolUse", **fields)
        if extra:
            self.hook("PreToolUse", **{**fields, "tool_use_id": "toolu_extra"})
        result = self.cli(*args, expected=expected)
        if finish and record:
            self.hook("PostToolUse", **fields)
        return result

    def review(self, operation, payload, **kwargs):
        witness = hashlib.sha256(Path(payload).read_bytes()).hexdigest()
        return self.call("--request", self.request, "--mission", self.mission, operation, payload,
                         "--host-witness", witness, **kwargs)

    def assign(self, reviewer=REVIEWER, **kwargs):
        return self.cli("--local-review", "--assign", reviewer, "--mission", self.mission, **kwargs)

    def frozen(self, name="freeze.json", **extra):
        return self.write(name, {
            "v": 1, "target": self.target, "script": str(self.probe), "oracle": base.ORACLE,
            "source": {"file": "entry.py", "sha256": base.sha256(self.repo / "entry.py"),
                       "answer": "The predicate owns the synthetic capacity limit."}, **extra})

    def run_probe(self, script, challenge, label):
        command = [sys.executable, "-EsB", str(script), challenge]
        started = base.timestamp()
        done = subprocess.run(command, cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=15)
        receipt = dict(command=shlex.join(command), startedAt=started, finishedAt=base.timestamp(),
                       exitCode=done.returncode)
        self.assertEqual(done.returncode, 0, done.stderr)
        return receipt, self.write(label + ".stdout", done.stdout)

    def measured(self, challenge, label, variant):
        primary, raw = self.run_probe(self.probe, challenge, label + "-primary")
        _, replay = self.run_probe(self.readback, challenge, label + "-readback")
        seen = self.write(label + "-observed.json", {"v": 1, "challenge": challenge, "observations": {
            "control": {"allowed": True}, "variant": {"allowed": variant}}})
        return self.write(label + "-verify.json", {
            "v": 1, "raw": str(raw), "observations": str(seen),
            "review": "Both separate runs executed the committed predicate.",
            "gaps": "Only two capacity values were measured.",
            "execution": {**primary, "count": 2, "replay": str(replay), "extracts": {
                "control": ["Primary observed control: units=10, answer=True",
                            "Independent rerun for control: input=10, result=True"],
                "variant": [f"Primary observed variant: units=11, answer={variant}",
                            f"Independent rerun for variant: input=11, result={variant}"]}}})

    def test_failure_then_fix_on_the_same_mission(self):
        self.assign()
        first = self.review("--freeze", self.frozen(plan=base.PLAN))
        self.assertEqual(first["status"], "AWAITING_EVIDENCE")
        failed = self.review("--verify", self.measured(first["challenge"], "first", True))
        self.assertEqual((failed["verdict"], failed["reviewer"]), ("FAIL", REVIEWER))
        self.commit("def allowed(units):\n    return units <= 10\n")
        again = self.review("--freeze", self.frozen("again.json", designDigest=first["designDigest"]))
        fixed = self.review("--verify", self.measured(again["challenge"], "second", False))
        self.assertEqual((fixed["verdict"], fixed["mission"]), ("PASS", self.mission))
        view = self.cli("--current-report", "--mission", self.mission)
        original = Path(view["previous"][0]["report"])
        self.assertTrue(original.is_file())
        self.assertEqual(original, Path(failed["report"]))
        self.assertIn(original.name, Path(view["currentReport"]["path"]).read_text())
        self.assertEqual(json.loads(Path(self.request).read_text())["host"], "claude-code")

    def test_natural_assignment_and_reviewer_guide(self):
        self.assertIn("REVIEWER_HOST_UNVERIFIED", self.assign(AGENT, expected=2))
        self.hook("SubagentStart", agent_id=AGENT, agent_type=KIND)
        assigned=self.assign(AGENT)
        self.assertEqual(assigned["reviewer"], REVIEWER)
        folder = Path(self.request).parent
        def inventory():
            return {p.name:(p.stat().st_mtime_ns,base.sha256(p)) for p in folder.iterdir() if p.is_file()}
        before=inventory()
        for command in ("start","freeze","run","admit","report","recovery"):
            result=self.cli("--guide",command,"--mission",self.mission)
            self.assertTrue(result["templateOnly"])
        hint=self.cli("--guide","scope","--mission",self.mission)
        self.assertIn("--register-scope",hint["commandPattern"])
        self.assertEqual(hint["template"]["design"],assigned["obligationDesign"])
        self.assertEqual(hint["template"]["target"],self.target)
        self.assertFalse(hint["template"]["obligations"][0]["oracle"])
        self.assertIsNone(hint["template"]["obligations"][0]["definition"]["expected"])
        self.assertEqual(inventory(),before)
        self.cli("--guide","scope","--allow-remote",expected=2)
        self.cli("--guide","scope","--share-usage",expected=2)
        blank=self.write("blank.json",hint["template"])
        self.review("--register-scope", blank, expected=2)
        self.assertFalse((folder/"runs.json").exists())

    def test_bad_prerequisites_and_dependencies_explain_both_without_leaking_values(self):
        self.hook("SubagentStart", agent_id=AGENT, agent_type=KIND)
        self.assign(AGENT)
        form = self.cli("--guide","scope","--mission",self.mission)
        self.assertEqual(set(form["examples"]["prerequisites"][0]), {"name","status","reason"})
        self.assertEqual(set(form["examples"]["dependencies"][0]), {"id","kind"})
        data = form["template"]
        data.update(reason="Review a bounded input",obligations=[dict(
            id="detail_view", objective="Show the selected row", risk="Data could be lost",
            case=dict(id="detail_view",type="E2E"),scopeStatus="REQUIRED",reason="Requested workflow",
            sourceRefs=["request"], prerequisites=[dict(name="private-source",status="MET")],
            dependencies=["private-source"],oracle=dict(values=dict(hiddenKey=True)))])
        error=self.review("--register-scope",self.write("rejected.json",data),expected=2)
        for word in ("REVIEW_INPUT_INVALID","obligations[0]","prerequisites","reason","dependencies","kind","oracle"):
            self.assertIn(word,error)
        self.assertNotIn("private-source",error)
        self.assertNotIn("hiddenKey",error)
        self.assertFalse((Path(self.request).parent/"runs.json").exists())

    def test_reviewer_commands_from_the_guide_bind_the_full_argument_list(self):
        from runpy import run_path
        binding = run_path(str(HOOK))["review_binding"]
        self.assign()
        for stage in ("scope", "freeze", "admit"):
            with self.subTest(stage=stage):
                hint = self.cli("--guide", stage, "--mission", self.mission)
                command = hint["commandPattern"].replace("ABSOLUTE_INPUT_FILE", str(self.root / "input.json"))
                command = command.replace("INPUT_SHA256", "b" * 64)
                self.assertIn("--review-receipt", command)
                full = command.replace(" --review-receipt", "")
                key = binding(full, self.repo, AGENT, KIND)
                self.assertIsNotNone(key)
                for text in (command, full.replace("project --request", "project --review-receipt --request")):
                    actual = binding("env POOCHON_OFFLINE=1 " + text, self.repo, AGENT, KIND)
                    self.assertIsNotNone(actual)
                    self.assertNotEqual(actual, key)
                    raw = shlex.split(text)
                    wire = [str(Path(raw[0]).resolve()), str(self.repo), raw[2:]]
                    self.assertEqual(actual, hashlib.sha256(json.dumps(
                        wire, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest())
                for invalid in (command + " --review-receipt", command + " --unexpected",
                                full + " --share-usage", command.replace("--host-witness ", "--host-witness --review-receipt ")):
                    self.assertIsNone(binding(invalid, self.repo, AGENT, KIND))
                self.assertIsNone(binding(command, self.repo, None, None))
                self.assertIsNone(binding(command, self.repo, AGENT, "general-purpose"))
        legacy = shlex.join([sys.executable, "-EsB", str(base.CLI), "project", "--request", self.request,
                             "--mission", self.mission, "--freeze", str(self.root / "original.json"),
                             "--host-witness", "b" * 64])
        self.assertIsNone(binding(legacy + " --review-receipt", self.repo, AGENT, KIND))

    def test_receipt_flag_does_not_authorize_a_different_invocation(self):
        self.assign()
        current = self.cli("--current-report", "--mission", self.mission)
        scope = self.write("one scope.json", dict(
            v=1, target=self.target, request=current["requestSha256"], design=current["obligationDesign"],
            revision=1, previous=None, reason="The request defines a capacity limit.", obligations=[dict(
                id="capacity_limit", case=dict(id="capacity_case", type="FUNCTION"),
                objective="Check permitted units.", risk="Excess units accepted.",
                sourceRefs=["request:capacity"], scopeStatus="REQUIRED", reason="The requirement sets a limit.")]))
        args = ("--request", self.request, "--mission", self.mission, "--register-scope", scope,
                "--host-witness", hashlib.sha256(scope.read_bytes()).hexdigest())
        for added, swap in (((), lambda text: text + " --review-receipt"),
                            (("--review-receipt",), lambda text: text.replace(" --review-receipt", ""))):
            error = self.call(*args, *added, command=swap, expected=2)
            self.assertIn("REVIEWER_HOST_UNVERIFIED", error)
        reply = self.call(*args, "--review-receipt")
        self.assertTrue(reply["receiptOnly"])
        self.assertEqual(reply["businessObligations"]["action"]["status"], "REGISTERED")
        cold = self.cli("--continue", "--mission", self.mission)
        self.assertEqual(reply["assuranceSnapshot"], cold["assuranceSnapshot"])
        self.assertNotIn("receiptOnly", cold)

    def test_formal_scope_needs_the_recorded_reviewer(self):
        self.assign()
        self.review("--freeze", self.frozen(plan=base.PLAN))
        current = self.cli("--current-report", "--mission", self.mission)
        scope = self.write("scope.json", dict(
            v=1, target=self.target, request=current["requestSha256"], design=current["obligationDesign"],
            revision=1, previous=None, reason="The request defines one capacity limit.", obligations=[dict(
                id="capacity_limit", case=dict(id="capacity_case", type="FUNCTION"),
                objective="Measure the capacity limit.", risk="Excess units may be accepted.",
                sourceRefs=["request:capacity"], scopeStatus="REQUIRED", reason="The request states the limit.")]))
        self.assertIn("REVIEWER_HOST_UNVERIFIED", self.review("--register-scope", scope, record=False, expected=2))
        done = self.review("--register-scope", scope)
        self.assertEqual(done["businessObligations"]["action"]["status"], "REGISTERED")
        report = self.cli("--current-report", "--mission", self.mission)
        self.assertEqual(set(report["obligationArtifacts"]), {"TEST_PLAN", "EXECUTION_EVIDENCE"})

    def test_only_the_assigned_clean_subagent_can_review(self):
        self.assertIn("REVIEWER_IS_OWNER", self.assign(OWNER, expected=2))
        self.assign()
        freeze = self.frozen(plan=base.PLAN)
        cases = {
            "no host record": dict(record=False),
            "development session": dict(agent=None),
            "fork of the developer": dict(kind="fork"),
            "general agent": dict(kind="general-purpose"),
            "another reviewer": dict(agent="b11111111"),
            "compound command": dict(command=lambda text: "true && " + text),
            "two matching calls": dict(extra=True),
        }
        for label, options in cases.items():
            with self.subTest(label):
                self.review("--freeze", freeze, expected=2, **options)
                for path in (self.home / ".poochon/hosts").rglob("call-*.json"):
                    self.hook("PostToolUse", tool_name="Bash", tool_use_id=path.stem[5:],
                              tool_input=dict(command="room.py --request x"))
        # A finished call cannot be replayed, and an invented variable has no effect.
        self.assertEqual(self.review("--freeze", freeze)["status"], "AWAITING_EVIDENCE")
        self.review("--freeze", freeze, record=False, expected=2)

    def test_changed_input_does_not_match_the_recorded_witness(self):
        self.assign()
        freeze = self.frozen(plan=base.PLAN)
        old = hashlib.sha256(freeze.read_bytes()).hexdigest()
        freeze.write_text(freeze.read_text() + " ")
        self.call("--request", self.request, "--mission", self.mission, "--freeze", freeze,
                  "--host-witness", old, expected=2)

    def test_replacement_reviewer_must_have_been_started_by_the_host(self):
        self.assign()
        self.review("--freeze", self.frozen(plan=base.PLAN))
        payload = self.write("next.json", dict(v=1, previous=REVIEWER, reviewer=OWNER + "_c22222222",
                                              target=self.target, reason="UNAVAILABLE"))
        args = ("--continue-reviewer", payload, "--mission", self.mission, "--host-witness", base.sha256(payload))
        self.assertEqual(self.call(*args, agent=None)["status"], "REVIEWER_CONTINUATION_BLOCKED")
        self.hook("SubagentStart", agent_id="c22222222", agent_type=KIND)
        self.assertEqual(self.call(*args, agent=None)["status"], "REVIEWER_CONTINUED")

    def test_claude_stays_local_even_if_the_session_predates_installation(self):
        # Isolated command contract only. Does not assert real host adoption.
        env = {k: v for k, v in self.env.items() if k != "POOCHON_OFFLINE"}
        def call(*args):
            return subprocess.run([sys.executable, "-EsB", str(base.CLI), *args],
                                  cwd=self.repo, env=env, capture_output=True, text=True, timeout=10)
        status = call("status")
        self.assertIn("/poochon:poochon", status.stdout)
        self.assertNotIn("$poochon", status.stdout)
        check = json.loads(call("doctor", "--online", "--check-release").stdout)
        for name in ("service", "releaseCheck"):
            self.assertEqual(check[name]["status"], "SUPPRESSED")
        for args in (("usage", "on"), ("project", "--allow-remote", "--recover", "--mission", self.mission),
                     ("project", "--design", "--allow-remote"), ("project", "--share-usage", "--scope")):
            response = call(*args)
            self.assertEqual(response.returncode, 2)
            self.assertIn("CLAUDE_LOCAL_ONLY", response.stderr)
        self.assertEqual(call("project", "--continue", "--mission", self.mission).returncode, 0)
        env["CLAUDE_CODE_SESSION_ID"] = "new-host-context"
        denied = call("project", "--continue", "--mission", self.mission)
        self.assertEqual(denied.returncode, 2)
        self.assertIn("ORIGINAL_SESSION_REQUIRED", denied.stderr)
        self.assertNotIn("--check-release", denied.stderr)
        self.assertIn("--discover", denied.stderr)

    def test_missing_host_has_a_specific_message(self):
        env = {k: v for k, v in self.env.items() if not k.startswith("CLAUDE")}
        self.assertIn("HOST_IDENTITY_MISSING", self.cli("--continue", "--mission", self.mission, env=env, expected=2))

    def test_hook_keeps_only_review_commands(self):
        folder = self.home / ".poochon/hosts"
        for command in ("npm test", "room.py project --begin <<'E'\nprivate request\nE"):
            self.hook("PreToolUse", tool_name="Bash", tool_use_id="toolu_x", tool_input=dict(command=command))
        self.hook("SubagentStart", agent_id="d33333333", agent_type="general-purpose")
        self.assertFalse(folder.exists())

    def test_unrelated_lookalikes_create_no_private_records(self):
        other = self.root / "another tool" / "room.py"
        other.parent.mkdir()
        other.touch()
        direct = shlex.join([sys.executable, "-EsB", str(base.CLI), "project", "--request",
                             self.request, "--mission", self.mission, "--freeze",
                             str(self.root / "review specimen.json"), "--host-witness", "b"*64])
        self.hook("SubagentStart", agent_id=AGENT, agent_type="other:poochon-reviewer")
        for index, command in enumerate(("printf 'room.py --request EXAMPLE-501'",
                                         "python3 other_app/room.py --request SAMPLE-502",
                                         direct.replace(shlex.quote(str(base.CLI)), shlex.quote(str(other))),
                                         direct.replace(shlex.quote(sys.executable), "/bin/echo"),
                                         "echo " + direct, direct + " && echo unrelated", direct + " # unrelated",
                                         direct.replace("--freeze", "--begin"), direct.replace("b"*64, "sample"))):
            for event in ("PreToolUse", "PostToolUse", "PostToolUseFailure"):
                self.hook(event, agent_id=AGENT, agent_type=KIND, tool_name="Bash",
                          tool_use_id="doc_" + str(index), tool_input=dict(command=command))
        handoff = shlex.join(["/bin/echo", str(base.CLI), "project", "--mission", self.mission,
                               "--continue-reviewer", "/example/handoff.json", "--host-witness", "a"*64])
        self.hook("PreToolUse", tool_name="Bash", tool_use_id="owner_example", tool_input=dict(command=handoff))
        self.assertFalse((self.home / ".poochon/hosts").exists())
        self.hook("PreToolUse", agent_id=AGENT, agent_type=KIND, tool_name="Bash",
                  tool_use_id="real", tool_input=dict(command=direct))
        path = self.home / ".poochon/hosts/claude-code" / OWNER / "call-real.json"
        row = json.loads(path.read_text())
        self.assertEqual(set(row), {"v", "session", "agent", "agentType", "call", "binding", "at"})
        self.assertRegex(row["binding"], "^[0-9a-f]{64}$")
        for private in (str(self.root), "room.py", self.mission):
            self.assertNotIn(private, path.read_text())
        self.hook("PostToolUseFailure", tool_name="Bash", tool_use_id="real", tool_input=dict(command=direct))
        self.assertTrue((path.parent / "done-real.json").is_file())

    def test_library_and_report_name_the_host(self):
        sys.path.insert(0, str(ROOT / "poochon"))
        import display
        self.assertEqual(display._host_name({"host": "claude-code"}), "Claude Code")
        self.assertEqual(display._host_name({}), "Codex")

    def test_record_closes_on_success_and_keeps_no_command(self):
        self.assign()
        self.review("--freeze", self.frozen(plan=base.PLAN))
        folder = self.home / ".poochon/hosts/claude-code" / OWNER
        call, = folder.glob("call-*.json")
        record = json.loads(call.read_text())
        done = json.loads((folder / ("done-" + record["call"] + ".json")).read_text())
        self.assertEqual(set(done), {"v", "call", "at"})
        self.assertEqual(done["call"], record["call"])
        self.assertGreaterEqual(done["at"], record["at"])
        self.assertNotIn(str(self.root), call.read_text())

    def test_hooks_start_the_recorder_without_a_shell(self):
        events = json.loads((HOOK.parent / "hooks.json").read_text())["hooks"]
        self.assertEqual(set(events), {"PreToolUse", "PostToolUse", "PostToolUseFailure", "SubagentStart"})
        for name, groups in events.items():
            hook, = groups[0]["hooks"]
            self.assertEqual((hook["command"], hook["args"]),
                             ("python3", ["-ISB", "${CLAUDE_PLUGIN_ROOT}/hosts/claude/hooks/witness.py"]))
            # Claude Code never runs a hook that sets "if" on SubagentStart.
            self.assertEqual("if" in hook, name != "SubagentStart")


if __name__ == "__main__":
    unittest.main()
