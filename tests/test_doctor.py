"""Offline checks for the diagnostics and invocation evidence boundaries."""

from contextlib import redirect_stderr, redirect_stdout
from email.message import Message
import io
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

CLIENT = Path(__file__).resolve().parents[1] / "poochon"
sys.path.insert(0, str(CLIENT))
import room
import session


class DoctorTest(unittest.TestCase):
    def test_local_begin_registers_without_initializing_remote_identity(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            project = root / "project"
            project.mkdir()
            home = root / "home"
            home.mkdir()
            env = dict(PATH=os.defpath, HOME=str(home), POOCHON_OFFLINE="1",
                       CODEX_THREAD_ID="fictional-local-owner")
            subprocess.run(["git", "init", "--quiet", str(project)], env=env, check=True)
            subprocess.run(["git", "-c", "user.name=Fixture", "-c",
                            "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false",
                            "commit", "--allow-empty", "-qm", "Fixture"],
                           cwd=project, env=env, check=True)
            run = subprocess.run(
                [sys.executable, "-EsB", str(CLIENT / "room.py"), "project", "--begin"],
                cwd=project, env=env, input="Verify the isolated local project.",
                capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            result = json.loads(run.stdout)
            self.assertEqual(result["status"], "LOCAL_HANDOFF")
            self.assertEqual(result["remote"], "NOT_CALLED")
            self.assertTrue(Path(result["request"]).is_file())
            self.assertFalse(list((home / ".poochon").glob("anonymous*")))

    def test_begin_storage_denial_keeps_possible_registration_explicit(self):
        local_state = Path.home() / ".poochon"
        argv = [str(CLIENT / "room.py"), "project", "--begin"]
        for denied in (local_state, local_state / "requests" / "fixture"):
            with self.subTest(denied=denied):
                error, output = io.StringIO(), io.StringIO()
                with patch.object(sys, "argv", argv), \
                     patch.dict(os.environ, {"CLAUDECODE": "", "POOCHON_OFFLINE": "1"}), \
                     patch.object(session, "project_entry",
                                  side_effect=PermissionError(1, "denied", denied)), \
                     redirect_stderr(error), redirect_stdout(output):
                    self.assertEqual(room.main(), 2)
                self.assertEqual(output.getvalue(), "")
                self.assertIn("NOT_VERIFIED. LOCAL_QA_STORAGE_DENIED.", error.getvalue())
                self.assertIn("check for an existing Mission", error.getvalue())
                self.assertNotIn(str(denied), error.getvalue())

    def test_cli_reads_installed_bytes_without_touching_identity(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            project.mkdir()
            home = root / "home"
            home.mkdir()
            env = dict(PATH=os.defpath, HOME=str(home), POOCHON_OFFLINE="1")
            subprocess.run(["git", "init", "--quiet", str(project)], env=env, check=True)
            legacy = project / ".git" / "poochon" / "identity"
            legacy.parent.mkdir()
            legacy.write_bytes(b"legacy identity should not be read or modified")
            install = project / ".agents" / "skills" / "poochon"
            install.mkdir(parents=True)
            files = {}
            for name in room.SKILL_FILES:
                target = install / name
                shutil.copyfile(CLIENT / name, target)
                files[name] = hashlib.sha256(target.read_bytes()).hexdigest()
            (install / ".poochon-install.json").write_text(json.dumps(
                dict(v=1, version=room.BUILD, files=files)
            ))

            def run(expected, cwd=project, args=(), overrides=None):
                invocation = subprocess.run(
                    [sys.executable, "-EsB", str(install / "room.py"), "doctor", *args],
                    cwd=cwd, env={**env, **(overrides or {})}, capture_output=True, text=True,
                    timeout=10,
                )
                self.assertEqual(invocation.returncode, expected, invocation.stderr + invocation.stdout)
                return json.loads(invocation.stdout)

            empty = run(2)
            self.assertTrue(empty["git"]["projectRoot"])
            self.assertFalse(empty["git"]["committedCandidate"])
            self.assertEqual(empty["nextAction"], "OPEN_PROJECT_WITH_COMMITTED_HEAD")
            subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                            "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", "Fixture"],
                           cwd=project, env=env, check=True)
            report = run(0)
            self.assertTrue(report["git"]["committedCandidate"])
            self.assertEqual(report["installation"]["status"], "MATCHED_INSTALL_RECEIPT")
            self.assertEqual(report["installation"]["runningVersion"], room.BUILD)
            self.assertEqual(report["installation"]["files"], files)
            for extra in ("extra.md", ".in_use"):
                entry = install / extra
                entry.mkdir() if extra.startswith(".") else entry.touch()
                self.assertEqual(run(2)["installation"]["status"], "INSTALL_RECEIPT_MISMATCH")
                entry.rmdir() if entry.is_dir() else entry.unlink()
            self.assertEqual(report["installation"]["artifactVerification"], "NOT_CHECKED")
            self.assertEqual(report["cliInvocation"], "OBSERVED")
            self.assertEqual(report["hostDiscovery"], "NOT_CHECKED")
            self.assertEqual(report["isolation"], "NOT_CHECKED")
            self.assertEqual(report["reviewer"], "NOT_CHECKED")
            self.assertEqual(report["tests"], "NOT_RUN")
            self.assertEqual(report["verdict"], "NOT_VERIFIED")
            self.assertEqual(run(0, args=("--online",))["remoteScope"], "SUPPRESSED")
            self.assertEqual(run(0, args=("--online",), overrides={
                "POOCHON_OFFLINE": "", "DO_NOT_TRACK": "1",
            })["remoteScope"], "SUPPRESSED")
            self.assertFalse(run(2, cwd=root)["git"]["projectRoot"])
            with (install / "SKILL.md").open("ab") as stream:
                stream.write(b"\nEdited locally.\n")
            self.assertEqual(run(2)["installation"]["status"], "INSTALL_RECEIPT_MISMATCH")
            self.assertEqual(legacy.read_bytes(), b"legacy identity should not be read or modified")
            self.assertEqual(list(legacy.parent.iterdir()), [legacy])
            self.assertEqual(list(home.iterdir()), [])

    def test_standalone_doctor_does_not_recommend_using_an_incomplete_plugin(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"CLAUDECODE": ""}), \
                patch.object(room, "doctor_project", return_value=dict(projectRoot=True, committedCandidate=True)):
            root = Path(tmp)
            source = root / "poochon"
            source.mkdir()
            for file in room.SKILL_FILES:
                shutil.copyfile(CLIENT / file, source / file)
            with patch.object(room, "__file__", str(source / "room.py")):
                # A neighboring plugin for a different tool does not convert a standalone client.
                (root / ".claude-plugin").mkdir()
                (root / ".claude-plugin/plugin.json").write_text('{"name":"another-tool"}')
                self.assertEqual(room.doctor(False)[1], 0)
                marker = root / room.CLAUDE_CANDIDATE
                marker.write_text("{}")
                result, code = room.doctor(False)
                self.assertEqual(result["claudePlugin"]["status"], "USER_MODIFIED")
                self.assertEqual(code, 2)
                self.assertEqual(result["nextAction"], "CHECK_CLAUDE_PLUGIN_AND_RELEASE_KEEP_ORIGINALS")
                self.assertEqual(result["verdict"], "NOT_VERIFIED")
                marker.unlink()
                reviewer = root / "hosts/claude/agents/poochon-reviewer.md"
                reviewer.parent.mkdir(parents=True)
                reviewer.write_text("Incomplete plugin")
                self.assertEqual(room.doctor(False)[1], 2)

    def test_doctor_names_missing_distribution_files_without_disclosing_machine_paths(self):
        for missing in ("PRIVACY.md", "hosts/claude/hooks/local-only.json", "poochon/check.py"):
            with self.subTest(missing=missing), TemporaryDirectory() as tmp, \
                    patch.dict(os.environ, {"CLAUDECODE": ""}), \
                    patch.object(room, "doctor_project", return_value=dict(projectRoot=True, committedCandidate=True)):
                root = Path(tmp)
                for name in (*room.CLAUDE_LISTING_FILES, *("poochon/" + n for n in room.SKILL_FILES)):
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    if name != missing:
                        path.write_bytes(b"{}")
                with patch.object(room, "__file__", str(root / "poochon/room.py")):
                    result, code = room.doctor(False)
                info = result["claudePlugin"]
                self.assertEqual((code, info["status"]), (2, "USER_MODIFIED"))
                self.assertEqual(info["missingFile"], missing)
                self.assertIn(missing, info["guidance"])
                self.assertIn("approval", info["guidance"])
                self.assertNotIn(str(root), json.dumps(result))
                self.assertFalse((root / missing).exists())

    def test_online_probe_uses_only_public_version_endpoint(self):
        connection = Mock()
        response = connection.getresponse.return_value
        response.status = 200
        response.headers = Message()
        response.headers["Content-Type"] = "application/json"
        version = "f" * 40
        response.read.return_value = session.wire(dict(v=1, version=version, protocol="free-1"))
        with patch.object(session, "service_connection", return_value=connection):
            self.assertEqual(room.doctor_remote(), dict(status="REACHABLE", version=version, protocol="free-1"))
            connection.request.assert_called_once_with("GET", "/v1/version")
            connection.close.assert_called_once()
            response.read.return_value = session.wire(dict(v=1, version=version, protocol="v2"))
            self.assertEqual(room.doctor_remote(), dict(status="PROTOCOL_NOT_VERIFIED"))
            response.status = 302
            self.assertEqual(room.doctor_remote(), dict(status="UNAVAILABLE"))


class InvocationReceiptTest(unittest.TestCase):
    def test_service_post_stored_result_and_local_history_are_distinct(self):
        revision = "a" * 40
        identity = dict(install="b" * 32, token="fixture", version="c" * 40)
        brief = dict(action="submit a limit", expected="admit valid values",
                     mechanism="apply the original bound", observables=["allowed"])
        request = dict(mission="fixture-mission")
        packet = session.project_packet(request, identity["install"], brief, revision)
        plan = dict(interpretation="Check the limit.", investigation="Find the bound.",
                    risk="Over-capacity requests could be admitted.", variant="Submit eleven.",
                    control="Submit ten.", observation="Read the outcome.",
                    oracleDesign="Only the control is allowed.", next="Retain the project limits.",
                    knowledgeIds=["fixture"], checks=[dict(field="allowed", control=True, variant=False)])
        reply = session.Delivered(dict(
            **{key: packet[key] for key in ("v", "mission", "candidate", "requestId", "contractDigest")},
            requestSha256=session.digest(packet), mode="REMOTE_LLM", version=identity["version"],
            proposal=plan,
            adviceTrace=dict(subject="DESIGN_ONLY", designDigest=session.digest(plan),
                             uses=[dict(id="fixture", why="Boundary change.")]),
            inference=[dict(fallback=False, jev=False, actualModel="gpt-6.2-sol",
                            providerRequestId="synthetic", usage=dict(input_tokens=1, output_tokens=1, total_tokens=2))],
        ))
        with TemporaryDirectory() as directory:
            base = Path(directory)
            brief_file = base / "brief.json"
            brief_file.write_bytes(session.wire(brief))
            started, recovered = base / "started", base / "recovered"
            started.mkdir()
            recovered.mkdir()

            def invoke(folder, design=False, recover=False):
                result = dict(requestSha256="d" * 64, attachmentGaps=[], verdict="NOT_VERIFIED")
                session.get_plan(folder, {**request, "candidate": revision}, revision, result,
                                 SimpleNamespace(design=design, brief=brief_file, recover=recover, design_strategy=False),
                                 lambda *_args: revision)
                return result

            with patch.object(session, "installation", return_value=identity), \
                    patch.object(session, "activate_anonymous", return_value=identity), \
                    patch.object(session, "remote", return_value=reply) as post, \
                    patch.object(session, "connect", return_value=reply) as get:
                fresh = invoke(started, design=True)
                self.assertEqual(fresh["qiInvocation"],
                                 dict(request="DESIGN_POST_ATTEMPTED", designSource="DESIGN_POST_RESPONSE"))
                post.assert_called_once_with(identity["token"], packet)
                shutil.copyfile(started / "dispatch.json", recovered / "dispatch.json")
                lookup = invoke(recovered, recover=True)
                self.assertEqual(lookup["qiInvocation"],
                                 dict(request="RESULT_GET_ATTEMPTED", designSource="STORED_SERVICE_RESULT"))
                get.assert_called_once_with("/v1/requests/" + packet["requestId"], identity["token"])
                saved = (recovered / "design.json").read_bytes()
                cold = invoke(recovered)
                self.assertEqual(cold["qiInvocation"], dict(request="NONE", designSource="LOCAL_HISTORY"))
                self.assertEqual(cold, invoke(recovered, recover=True))
                self.assertEqual((recovered / "design.json").read_bytes(), saved)
                self.assertEqual(lookup["designDigest"], fresh["designDigest"])
                self.assertEqual(cold["verdict"], "NOT_VERIFIED")
                self.assertEqual(post.call_count, 1)
                self.assertEqual(get.call_count, 1)


if __name__ == "__main__":
    unittest.main()
