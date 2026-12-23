"""Exercise same-Mission fallback through the CLI with a synthetic HTTP transport."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import test_recoverable_acceptance as base


BRIEF = dict(action="check the capacity", expected="admit only valid units",
             mechanism="apply the committed capacity", observables=["allowed"])

TRANSPORT = '''\
from email.message import Message
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, PRODUCT_PATH)
import room
import session

fixture = Path(os.environ["FIXTURE_TRANSPORT"])
config = json.loads((fixture / "config.json").read_bytes())
version = "c" * 40


class Response:
    def __init__(self, status, value):
        self.status = status
        self.raw = session.wire(value)
        self.headers = Message()
        self.headers["Content-Type"] = "application/json"

    def read(self, maximum):
        return self.raw[:maximum]


class Connection:
    def request(self, method, path, body=None, headers=None):
        with (fixture / "http.jsonl").open("a") as log:
            log.write(json.dumps([method, path]) + "\\n")
        if (method, path) == ("POST", "/v1/identity"):
            failure = config.get("identity_failure")
            self.receipt = (Response(*failure) if failure else Response(200,
                dict(v=1, install=json.loads(body)["install"], expires=int(time.time())+3600,
                     version=version, token="a"*120)))
            return
        if (method, path) == ("GET", "/v1/design-capabilities"):
            self.receipt = Response(200, dict(v=1, version=version, formats=config["design_formats"]))
            return
        packet_file = fixture / "sent-packet.json"
        if (method, path) == ("POST", "/v1/design"):
            packet_file.write_bytes(body)
            key = "design"
        else:
            packet = json.loads(packet_file.read_bytes())
            assert (method, path) == ("GET", "/v1/requests/" + packet["requestId"])
            key = "recover"
        outcome = config[key]
        if outcome == "DROP":
            self.receipt = None
            return
        if outcome != "DESIGN":
            self.receipt = Response(*outcome)
            return
        packet = json.loads(packet_file.read_bytes())
        plan = dict(interpretation="Check the limit.", investigation="Find the bound.",
                    risk="Over-capacity requests could be admitted.", variant="Submit eleven.",
                    control="Submit ten.", observation="Read the outcome.",
                    oracleDesign="Only the control is allowed.", next="Retain the project limits.",
                    knowledgeIds=["fixture"], checks=[dict(field="allowed", control=True, variant=False)])
        self.receipt = Response(200, dict(**{key: packet[key] for key in
            ("v", "mission", "candidate", "requestId", "contractDigest")}, mode="REMOTE_LLM",
            requestSha256=session.digest(packet), version=version, proposal=plan,
            adviceTrace=dict(subject="DESIGN_ONLY", designDigest=session.digest(plan),
                             uses=[dict(id="fixture", why="Boundary change.")]),
            inference=[dict(fallback=False, jev=False, actualModel="gpt-6.2-sol",
                            providerRequestId="synthetic", usage=dict(input_tokens=1, output_tokens=1,
                            total_tokens=2))]))

    def getresponse(self):
        if self.receipt is None:
            raise TimeoutError("synthetic lost response")
        return self.receipt

    def close(self):
        pass


session.service_connection = lambda timeout: Connection()
raise SystemExit(room.main())
'''


class RemoteFallbackTest(unittest.TestCase):
    git = base.RecoverableAcceptanceTest.git
    write = base.RecoverableAcceptanceTest.write
    payload = base.RecoverableAcceptanceTest.payload
    run_probe = base.RecoverableAcceptanceTest.run_probe
    completed_measurement = base.RecoverableAcceptanceTest.completed_measurement

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="poochon-remote-fallback-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir(mode=0o700)
        self.repo = self.root / "project"
        self.repo.mkdir()
        self.env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin", "GIT_ALLOW_PROTOCOL": "",
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
                    "FIXTURE_TRANSPORT": str(self.root)}
        self.git("init", "--quiet")
        self.source = self.repo / "entry.py"
        self.source.write_text("def allowed(units):\n    return units <= 10\n", encoding="utf-8")
        self.git("add", self.source.name)
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Synthetic capacity predicate")
        self.entry = self.write("cli.py", TRANSPORT.replace("PRODUCT_PATH", repr(str(base.CLI.parent))))
        self.probe = self.write("primary.py", base.PROBE)
        self.readback = self.write("readback.py", base.READBACK)
        self.config = dict(design="DROP", recover="DROP")
        self.use_transport()

    def cli(self, *args, actor=base.AUTHOR, raw=None, offline=False, code=0, bound=True):
        mission = ("--mission", self.mission) if bound else ()
        env = dict(self.env, CODEX_THREAD_ID=actor)
        if offline:
            env["POOCHON_OFFLINE"] = "1"
        entry = self.entry
        if "--request" in args:
            import test_reviewer_continuation as native
            entry = self.write("review.py", native.SYNTHETIC_HOST.replace("PRODUCT_PATH", repr(str(base.CLI.parent)))
                               .replace("REPLACEMENT_ID", repr(native.REPLACEMENT)))
            env.update(FIXTURE_NATIVE_ACTOR=actor)
            args = (*args, "--host-witness", base.sha256(args[1]))
        process = subprocess.run([sys.executable, "-EsB", str(entry), "project", *map(str, args), *mission],
                                 cwd=self.repo, env=env, input=raw, text=True, capture_output=True, timeout=10)
        self.assertEqual(process.returncode, code, process.stdout + process.stderr)
        if code:
            self.assertIn("NOT_VERIFIED", process.stderr)
            return None
        return json.loads(process.stdout)

    def use_transport(self, **config):
        self.config.update(config)
        self.payload("config.json", self.config)

    def begin(self, requirement, *, strategy=False):
        opened = self.cli("--begin", raw=requirement, offline=True, bound=False)
        self.mission, self.target = opened["mission"], opened["candidate"]
        self.request = Path(opened["request"])
        self.folder = self.request.parent
        strategy_flag = ("--design-strategy",) if strategy else ()
        return self.cli("--design", "--allow-remote", *strategy_flag, raw=json.dumps(BRIEF))

    def recover(self):
        return self.cli("--recover", "--allow-remote")

    def calls(self):
        log = self.root / "http.jsonl"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def frozen_remote_records(self):
        return {p.name: p.read_bytes() for p in self.folder.iterdir()
                if p.name in ("request.json", "dispatch.json", "unverified.json") or p.name.startswith("recovery-")}

    def assign_local(self):
        return self.cli("--local-review", "--assign", base.REVIEWER, offline=True)

    def test_confirmed_refusals_keep_the_attempt_and_allow_explicit_local_assignment(self):
        for http, stage in ((409, "BUDGET_GUARD_TRIGGERED"), (429, "ABUSE_DETECTED"),
                            (503, "SERVICE_BUSY"), (409, "REMOTE_QI_NOT_STARTED")):
            with self.subTest(stage=stage):
                self.use_transport(design=[http, dict(error="NOT_VERIFIED", stage=stage)])
                result = self.begin("Check the independently measured capacity. " + stage)
                self.assertEqual((result["status"], result["remote"], result["dispatch"]),
                                 (stage, "NOT_CALLED", "CLAIMED"))
                self.assertEqual((result["remoteAttempt"]["outcome"], result["remoteAttempt"]["cost"]),
                                 ("NOT_STARTED", "NOT_INCURRED"))
                self.assertEqual(result["qiInvocation"]["request"], "DESIGN_POST_ATTEMPTED")
                original = self.frozen_remote_records()
                before = self.calls()
                self.assertEqual(self.recover()["status"], stage)
                self.assertEqual(self.cli("--continue", offline=True)["status"], stage)
                self.assertFalse((self.folder / "local-assignment").exists())
                assigned = self.assign_local()
                self.assertEqual((assigned["mission"], assigned["request"], assigned["requestId"]),
                                 (result["mission"], result["request"], result["requestId"]))
                self.assertEqual((assigned["status"], assigned["reviewMode"], assigned["verdict"]),
                                 ("AWAITING_LOCAL_DESIGN", "LOCAL_REVIEW", "NOT_VERIFIED"))
                self.assertEqual(assigned["remoteAttempt"], result["remoteAttempt"])
                self.assertEqual(self.calls(), before)
                self.assertEqual(self.frozen_remote_records(), original)

    def test_readonly_recovery_then_local_freeze_and_independent_evidence_keep_unknown_cost(self):
        dropped = self.begin("Check the original capacity boundary.")
        self.assertEqual((dropped["status"], dropped["remote"], dropped["dispatch"]),
                         ("RESPONSE_UNKNOWN", "UNKNOWN", "CLAIMED"))
        for stage in ("RESERVED", "UNKNOWN"):
            self.use_transport(recover=[409, dict(error="NOT_VERIFIED", stage=stage)])
            recovered = self.recover()
            self.assertEqual(recovered["status"], "REMOTE_QI_" + stage)
            self.assertEqual(recovered["recoveryProblem"]["ledgerStatus"], stage)
            self.assertEqual(self.cli("--continue", offline=True)["remoteAttempt"], recovered["remoteAttempt"])
        self.assertEqual(len(list(self.folder.glob("recovery-*.json"))), 2)
        original = self.frozen_remote_records()
        before = self.calls()
        self.assertEqual(before, [["POST", "/v1/identity"], ["POST", "/v1/design"]] +
                         [["GET", "/v1/requests/" + dropped["requestId"]]] * 2)
        self.cli("--local-review", "--assign", base.AUTHOR, offline=True, code=2)
        self.cli("--local-review", "--assign", base.REVIEWER, actor=base.OTHER, offline=True, code=2)
        assigned = self.assign_local()
        self.assertEqual(assigned["verdict"], "NOT_VERIFIED")
        self.use_transport(recover="DESIGN")
        self.assertEqual(assigned, self.recover())
        self.cli("--design", "--allow-remote", raw=json.dumps(BRIEF), code=2)
        self.cli("--local-review", "--assign", "44444444-4444-4444-8444-444444444444", offline=True, code=2)
        scope = dict(v=1, target=self.target, script=str(self.probe), oracle=base.ORACLE, plan=base.PLAN,
                     source=dict(file=self.source.name, sha256=base.sha256(self.source),
                                 answer="The committed predicate owns the synthetic capacity limit."))
        scope_file = self.payload("freeze.json", scope)
        frozen = self.cli("--freeze", scope_file, "--request", self.request, actor=base.REVIEWER, offline=True)
        self.assertEqual((frozen["status"], frozen["verdict"]), ("AWAITING_EVIDENCE", "NOT_VERIFIED"))
        proof = self.completed_measurement(frozen["challenge"], "local")
        self.cli("--verify", proof, "--request", self.request, actor=base.OTHER, offline=True, code=2)
        compared = self.cli("--verify", proof, "--request", self.request, actor=base.REVIEWER, offline=True)
        self.assertEqual((compared["verdict"], compared["missionVerdict"]), ("PASS", "PARTIAL"))
        current = self.cli("--current-report", offline=True)
        page = Path(current["currentReport"]["path"]).read_text()
        self.assertIn("Local independent review", page)
        self.assertIn("Original remote design attempt", page)
        self.assertIn("Original model cost</dt><dd>Unknown", page)
        self.assertIn("Local independent design", page)
        self.assertEqual(current["remoteAttempt"], assigned["remoteAttempt"])
        self.assertEqual(self.recover()["designDigest"], frozen["designDigest"])
        self.assertEqual(self.calls(), before)
        self.assertEqual(self.frozen_remote_records(), original)
        self.assertFalse((self.folder / "design.json").exists())

    def test_loss_recovery_can_admit_a_verified_remote_design_and_prevents_local_switch(self):
        for first in ("DROP", "DESIGN"):
            with self.subTest(first=first):
                self.use_transport(design=first, recover="DESIGN")
                result = self.begin("Verify the remote design lineage. " + first)
                if first == "DROP":
                    result = self.recover()
                    self.assertEqual(result["qiInvocation"]["designSource"], "STORED_SERVICE_RESULT")
                self.assertEqual((result["status"], result["reviewMode"], result["verdict"]),
                                 ("DESIGN_RECEIVED", "REMOTE_QI", "NOT_VERIFIED"))
                plan = (self.folder / "design.json").read_bytes()
                calls = self.calls()
                self.cli("--local-review", "--assign", base.REVIEWER, offline=True, code=2)
                self.assertEqual(self.cli("--assign", base.REVIEWER, offline=True)["designDigest"], result["designDigest"])
                self.assertEqual(self.calls(), calls)
                self.assertEqual((self.folder / "design.json").read_bytes(), plan)
                self.assertFalse((self.folder / "local-assignment").exists())

    def test_interrupted_local_pinning_does_not_replace_an_already_retained_remote_design(self):
        self.use_transport(design="DESIGN")
        result = self.begin("Retain the already received, verified design if local pinning was interrupted.")
        pin = self.folder / "design-pin"
        expected_pin = pin.read_bytes()
        pin.unlink()
        calls = self.calls()
        self.cli("--local-review", "--assign", base.REVIEWER, offline=True, code=2)
        retained = self.recover()
        self.assertEqual(retained["designDigest"], result["designDigest"])
        self.assertEqual(retained["qiInvocation"], dict(request="NONE", designSource="LOCAL_HISTORY"))
        self.assertEqual(pin.read_bytes(), expected_pin)
        self.assertEqual(self.calls(), calls)

    def test_terminal_failed_and_legacy_recovery_errors_do_not_assert_zero_cost(self):
        for stage, status, outcome in (("FAILED", "REMOTE_QI_FAILED", "FAILED"),
                                       ("RECOVERY_FAILED", "RESPONSE_UNKNOWN", "UNKNOWN")):
            with self.subTest(stage=stage):
                self.use_transport(design=[409, dict(error="NOT_VERIFIED", stage="REMOTE_QI_TIMEOUT")],
                                   recover=[409, dict(error="NOT_VERIFIED", stage=stage)])
                self.assertEqual(self.begin("Check retained uncertainty. " + stage)["status"], "REMOTE_QI_TIMEOUT")
                recovered = self.recover()
                self.assertEqual((recovered["status"], recovered["remoteAttempt"]["outcome"],
                                  recovered["remoteAttempt"]["cost"]), (status, outcome, "UNKNOWN"))
                self.assertEqual(self.assign_local()["remoteAttempt"], recovered["remoteAttempt"])

    def test_recovery_without_cached_identity_uses_no_http_and_allows_local_selection(self):
        self.begin("Check an unresolved request while the anonymous session is unavailable.")
        (self.home / ".poochon" / "anonymous-session").unlink()
        before = self.calls()
        result = self.recover()
        self.assertEqual((result["status"], result["qiInvocation"]["request"]), ("RESPONSE_UNKNOWN", "NONE"))
        self.assertEqual(result["recoveryProblem"]["stage"], "RECOVERY_IDENTITY_UNAVAILABLE")
        self.assertEqual(self.assign_local()["remoteAttempt"]["outcome"], "UNKNOWN")
        self.assertEqual(self.calls(), before)

    def test_recovery_and_local_selection_send_no_activity_post_even_if_opted_in(self):
        dropped = self.begin("Continue the same Mission without optional traffic during recovery.")
        opt_in = subprocess.run([sys.executable, "-EsB", str(base.CLI), "usage", "on"], cwd=self.repo,
                                env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(opt_in.returncode, 0, opt_in.stderr)
        self.assertTrue(json.loads(opt_in.stdout)["enabled"])
        self.use_transport(recover=[409, dict(error="NOT_VERIFIED", stage="RECOVERY_FAILED")])
        before = self.calls()
        self.cli("--recover", "--allow-remote", "--share-usage")
        self.cli("--local-review", "--assign", base.REVIEWER, "--share-usage")
        self.assertEqual(self.calls(), before + [["GET", "/v1/requests/" + dropped["requestId"]]])

    def test_pre_dispatch_stop_survives_cold_report_and_local_assignment(self):
        cases = (("REMOTE_IDENTITY_UNAVAILABLE", "Remote service identity unconfirmed", False),
                 ("REMOTE_DESIGN_CAPABILITIES_UNVERIFIED", "Required design capabilities unconfirmed", True))
        for reason, label, strategy in cases:
            with self.subTest(reason=reason):
                failure = None if strategy else [503, dict(error="NOT_VERIFIED")]
                self.use_transport(identity_failure=failure, design_formats=[])
                before = len(self.calls())
                result = self.begin("Keep the original remote entry failure. " + reason, strategy=strategy)
                remote = result["remoteAttempt"]
                receipt = self.folder / ("pre-dispatch-" + remote["failureSha256"] + ".json")
                self.assertEqual(json.loads(receipt.read_bytes()), dict(v=1, request=result["requestSha256"],
                                                                       target=self.target, stage=reason))
                receipt_bytes = receipt.read_bytes()
                self.assertEqual((result["status"], result["dispatch"], result["verdict"]),
                                 ("REMOTE_UNAVAILABLE", "NOT_SENT", "NOT_VERIFIED"))
                self.assertEqual((remote["reason"], remote["outcome"], remote["cost"]),
                                 (reason, "NOT_STARTED", "NOT_INCURRED"))
                transport = [["POST", "/v1/identity"]]
                if strategy:
                    transport.append(["GET", "/v1/design-capabilities"])
                self.assertEqual(self.calls()[before:], transport)
                self.assertEqual(result, self.cli("--continue", offline=True))
                self.assertEqual(result, self.recover())
                current = self.cli("--current-report", offline=True)
                self.assertEqual(current["remoteAttempt"], remote)
                self.assertIn(label, Path(current["currentReport"]["path"]).read_text())
                assignment = self.assign_local()
                self.assertEqual((assignment["mission"], assignment["requestSha256"], assignment["remoteAttempt"]),
                                 (result["mission"], result["requestSha256"], remote))
                current = self.cli("--current-report", offline=True)
                page = Path(current["currentReport"]["path"]).read_text()
                self.assertIn(label, page)
                self.assertIn("Local independent review", page)
                self.assertIn("No model charge (request not submitted)", page)
                self.assertEqual(self.recover()["verdict"], "NOT_VERIFIED")
                self.assertEqual(self.calls()[before:], transport)
                self.assertEqual(receipt.read_bytes(), receipt_bytes)
                self.assertFalse((self.folder / "dispatch.json").exists())

    def test_explicit_retry_after_pre_dispatch_stop_can_send_the_first_design(self):
        self.use_transport(identity_failure=[503, dict(error="NOT_VERIFIED")])
        result = self.begin("Retry the same Mission explicitly after identity becomes available.")
        original = self.folder / ("pre-dispatch-" + result["remoteAttempt"]["failureSha256"] + ".json")
        original_bytes = original.read_bytes()
        self.use_transport(identity_failure=None, design="DESIGN")
        self.assertEqual(self.cli("--continue", offline=True)["status"], "REMOTE_UNAVAILABLE")
        self.assertEqual(self.calls(), [["POST", "/v1/identity"]])
        retry = self.cli("--design", "--allow-remote", raw=json.dumps(BRIEF))
        self.assertEqual((retry["mission"], retry["requestSha256"], retry["status"], retry["dispatch"]),
                         (result["mission"], result["requestSha256"], "DESIGN_RECEIVED", "DELIVERED"))
        self.assertEqual(self.calls(), [["POST", "/v1/identity"], ["POST", "/v1/identity"], ["POST", "/v1/design"]])
        self.assertEqual(original.read_bytes(), original_bytes)


if __name__ == "__main__":
    unittest.main()
