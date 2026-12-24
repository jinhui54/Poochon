#!/usr/bin/env python3
"""Project-local checks and independent review. Free to use with an independent host reviewer."""

import argparse
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import re
import sys
import subprocess
from urllib.parse import quote, urlsplit


BUILD = "r2.3-preview.3.3-p04.15"
SKILL_FILES = ("SKILL.md", "ASSURANCE.md", "room.py", "session.py", "display.py", "check.py", "obligations.py")
CLAUDE_PLUGIN_FILES = (
    ".claude-plugin/plugin.json", ".claude-plugin/marketplace.json", ".claude-plugin/icon.png",
    "hosts/claude/agents/poochon-reviewer.md", "hosts/claude/hooks/hooks.json",
    "hosts/claude/hooks/witness.py", "hosts/claude/README.md",
)
# The directory bundle carries its own privacy notice and Local QA hooks.
CLAUDE_LISTING_FILES = CLAUDE_PLUGIN_FILES + (
    "hosts/claude/hooks/local-only.json", "hosts/claude/hooks/local_only.py",
    "README.md", "PRIVACY.md", "LICENSE", "poochon/README.md",
)
CLAUDE_CANDIDATE = ".claude-plugin/poochon-candidate.json"
STABLE_RELEASE_API = "/repos/jinhui54/Poochon/releases/latest"
STABLE_MANIFEST = "poochon-release.json"
CLAUDE_BUNDLED = ".claude-plugin/" + STABLE_MANIFEST


def require(ok):
    if not ok:
        raise ValueError()


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def data(value, depth=0):
    require(depth <= 12)
    if isinstance(value, str):
        value.encode("utf-8")
    elif isinstance(value, float):
        require(math.isfinite(value))
    elif isinstance(value, dict):
        for key, item in value.items():
            key.encode("utf-8")
            data(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            data(item, depth + 1)


def decode(raw, limit, *, versions=(1,)):
    require(0 < len(raw) <= limit)
    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    data(doc)
    require(type(doc) is dict and type(doc.get("v")) is int and doc["v"] in versions)
    return doc


def endpoint(base):
    require(re.fullmatch(r"https?://[a-zA-Z0-9.-]+(?::[1-9][0-9]{0,4})?/?", base))
    url = urlsplit(base)
    if url.scheme == "http":
        require(url.hostname == "127.0.0.1" and url.port)
        return http.client.HTTPConnection(url.hostname, url.port, timeout=15), "LOCAL_CONTRACT_TEST"
    labels = url.hostname.split(".")
    require(len(labels) > 1 and re.fullmatch(r"[a-z]{2,63}", labels[-1]))
    require(all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                for part in labels))
    return http.client.HTTPSConnection(url.hostname, url.port, timeout=15), "REMOTE_LLM"


def design(path, digest):
    require(path.is_file() and not path.is_symlink())
    with path.open("rb") as stream:
        raw = stream.read(16385)
    require(hashlib.sha256(raw).hexdigest() == digest)
    packet = decode(raw, 16384)
    keys = ("v", "mission", "candidate", "requestId", "contractDigest")
    require(set(packet) == {*keys, "action", "expected"})
    require(re.fullmatch("[0-9a-f]{40}", packet["candidate"]))
    require(re.fullmatch("[0-9a-f]{64}", packet["contractDigest"]))
    for name in ("mission", "requestId"):
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", packet[name]))
    for name in ("action", "expected"):
        text = packet[name]
        require(isinstance(text, str) and text.strip() and text.isprintable())

    require(not re.search(r"(?:sk-|AIza|xai-)[a-zA-Z0-9_-]{12,}", json.dumps(packet, ensure_ascii=False)))
    token = os.environ["POOCHON_QI_TOKEN"]
    require(re.fullmatch(r"[A-Za-z0-9._~+/-]{1,4096}={0,2}", token))
    require(not token.startswith(("sk-", "AIza", "xai-")))
    require(token not in json.dumps(packet, ensure_ascii=False))
    conn, mode = endpoint(os.environ["POOCHON_QI_URL"])
    require((token == "local-contract-test-only") == (mode == "LOCAL_CONTRACT_TEST"))
    try:
        conn.request("POST", "/v1/design", body=raw, headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + token,
        })
        reply = conn.getresponse()
        require(reply.status == 200)
        require(reply.headers.get_content_type() == "application/json")
        response = decode(reply.read(65537), 65536)
    finally:
        conn.close()

    require(set(response) == {*keys, "requestSha256", "serviceVersion", "mode", "proposal"})
    require(all(response[k] == packet[k] for k in keys))
    require(response["requestSha256"] == digest and response["mode"] == mode)
    require(re.fullmatch("[0-9a-f]{40}", response["serviceVersion"]))
    proposal = response["proposal"]
    fields = ("interpretation", "investigation", "risk", "variant", "control",
              "observation", "oracleDesign", "next")
    require(type(proposal) is dict and set(proposal) == {*fields, "knowledgeIds"})
    ids = proposal["knowledgeIds"]
    require(type(ids) is list and ids)
    for value in [proposal[key] for key in fields] + ids:
        require(type(value) is str and value.strip() and value.isprintable())
    require(token not in json.dumps(response, ensure_ascii=False))
    return {"status": "CANDIDATE_ONLY", "verdict": "NOT_VERIFIED", "response": response}


def resume(packet, report, pin, *, project=False):
    """View a reviewer-pinned snapshot. Never infer a verdict for a local edit."""
    def read(path):
        require(path.is_file() and not path.is_symlink())
        with path.open("rb") as stream:
            return stream.read(1048577)

    raw = read(report)
    require(hashlib.sha256(raw).hexdigest() == pin)
    view = decode(raw, 65536)
    source = read(packet)
    original = decode(source, 1048576)
    # Project reviews must go through the project reader, including on resume.
    require(project == ("report" in view))
    if not project:
        require(original.get("origin") != "AGENT_SUPPLIED_LOCAL" and "validUntil" not in view)
    require(view["requestSha256"] == hashlib.sha256(source).hexdigest())
    require(view["mission"] == original["mission"] and view["contractDigest"] == original["contractDigest"])
    rows = view["reviews"]
    require(isinstance(rows, list) and 0 < len(rows) <= 100)
    require(rows[0]["target"]["commit"] == original["candidate"])
    for row in rows:
        require(set(row)=={"target", "decision", "proof", "reviewedAt"})
        require(set(row["target"])=={"commit", "tree"})
        require(all(re.fullmatch("[0-9a-f]{40}", code) for code in row["target"].values()))
        require(re.fullmatch("[0-9a-f]{64}", row["proof"]))
        require(row["decision"] in ("PASS", "FAIL", "BLOCKED", "NOT_VERIFIED"))
    # Bind to committed history only. Never execute a proposed check.
    pair = subprocess.check_output(
        ["/usr/bin/git", "--no-replace-objects", "-c", "core.hooksPath=/dev/null", "rev-parse", "HEAD", "HEAD^{tree}"],
        timeout=5, stderr=subprocess.DEVNULL,
        env=dict(PATH="/usr/bin:/bin", GIT_NO_LAZY_FETCH="1", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null", GIT_ALLOW_PROTOCOL=""))
    last = rows[-1]["target"]
    require(pair.decode("ascii").splitlines() == [last["commit"], last["tree"]])
    return dict(status="REVIEW_SNAPSHOT_ONLY", mission=view["mission"], reviews=rows,
                next=view["next"], acceptance=view["acceptance"], workingCopy="NOT_VERIFIED")


def activity_key(mode="status"):
    """Local opt-in for this project only. Never derive a public ID from a path."""
    root = Path.cwd().resolve()
    require((root / ".git").exists() and not (root / ".git").is_symlink())
    base = Path.home() / ".poochon"
    folder = base / "usage"
    require(not folder.is_relative_to(root) and folder.resolve() == folder)
    for directory in (base, folder):
        if mode == "on":
            directory.mkdir(mode=0o700, exist_ok=True)
        if not directory.exists():
            return None
        require(directory.is_dir() and not directory.is_symlink() and
                directory.stat().st_uid == os.getuid() and not directory.stat().st_mode & 0o077)
    path = folder / hashlib.sha256(os.fsencode(root)).hexdigest()
    require(not path.is_symlink())
    if path.exists():
        st = path.stat()
        require(path.is_file() and st.st_uid == os.getuid() and not st.st_mode & 0o077
                and st.st_size == 64 and st.st_nlink == 1)
        if mode == "off":
            path.unlink()
            return None
    elif mode == "on":
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600), "wb") as out:
            out.write(os.urandom(32).hex().encode("ascii"))
    else:
        return None
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        secret = stream.read(65)
    require(re.fullmatch(b"[a-f0-9]{64}", secret))
    return secret


def activity_event(args, result):
    # A restored report never counts as a fresh comparison.
    if result.get("attachmentGaps") or result.get("status") in {"REMOTE_UNAVAILABLE", "BUDGET_GUARD_TRIGGERED", "RESPONSE_UNKNOWN",
            "INPUT_CHANGED", "HISTORICAL_ONLY", "REVIEW_OUTDATED", "REVIEWER_UNVERIFIED", "REVIEWER_CONTINUATION_BLOCKED"}:
        return "blocked"
    if args.reopen:
        return "resumed"
    if args.verify:
        if result.get("status") == "INDEPENDENT_COMPARISON" and result.get("scope") == "REVIEWED_OBSERVATIONS_ONLY":
            decision=(result.get("coverageExtension") or {}).get("decision",result.get("verdict"))
            return {"PASS": "pass", "FAIL": "difference"}.get(decision, "blocked")
        return "blocked"
    if args.retry_execution:
        return "execution_retry" if result.get("challenge") else "blocked"
    if args.freeze or getattr(args, "extend", None):
        return "frozen" if result.get("challenge") else "blocked"
    if args.assign:
        return "assigned" if result.get("reviewer") == args.assign else "blocked"
    if args.begin:
        return "started" if result.get("status") in {"LOCAL_HANDOFF", "DESIGN_RECEIVED"} else "resumed"
    return None


def share_activity(args, result):
    """Optional stage signals. Reporting is separate from proof and service metering."""
    if (getattr(args,"discover",False) or getattr(args,"guide",None) or args.current_report or args.export_report or args.report_project is not None or args.report_task is not None
            or args.recover or args.local_review or not args.share_usage
            or os.getenv("DO_NOT_TRACK") or os.getenv("POOCHON_OFFLINE")):
        return
    try:
        import session
        if not activity_key():
            return
        code = activity_event(args, result)
        if not code:
            return
        event = {"started":"mission_started","assigned":"reviewer_assigned","frozen":"oracle_frozen",
                 "pass":"comparison_matched","difference":"comparison_differed",
                 "blocked":"mission_failed","resumed":"resumed","execution_retry":"oracle_frozen"}[code]
        user=session.installation()['install']
        mission = result.get("mission") or args.mission
        m = ""
        if mission and re.fullmatch("mission-[0-9a-f]{24}",mission):
            m=session.digest([user,"open",mission])
        request = result.get("requestId","")
        error = ""
        if code=="blocked":
            error = ("EVIDENCE_REJECTED" if args.verify else "INVOCATION_FAILED" if args.begin
                     else "REMOTE_QI_FAILED" if args.design else "HOST_EXECUTION_BLOCKED")
        token = session.activate_anonymous(telemetry=True)["token"]
        def send(name, failure="", challenge=None):
            binding=challenge or (result.get("coverageExtension") or {}).get("challenge") or result.get("challenge","")
            nonce=session.digest([name,user,m,request,binding,failure])[:32]
            body=dict(v=1,install=user,mission=m,request=request,event=name,build="preview3",
                      id=nonce,error=failure,durationMs=None)
            session.connect("/v1/usage",token,body,1.5)
        if args.begin:
            if Path(__file__).resolve() == Path.cwd().resolve()/".agents/skills/poochon/room.py":
                send("installation_completed")
            send("first_invocation")
        if args.verify and code in ("pass","difference"):
            send("test_execution_observed")
        if code=="execution_retry":
            failure_kind=result["attempts"][-2]["failure"]["kind"]
            error_code=("EVIDENCE_REJECTED" if failure_kind in {"EVIDENCE_INSUFFICIENT","INDEPENDENCE_INSUFFICIENT"}
                        else "HOST_EXECUTION_BLOCKED")
            send("mission_failed",error_code,result["attempts"][-2]["challenge"])
        send(event,error)
        if args.verify and result.get('previous') and code in ('pass','difference'):
            send('retest_completed')
    except Exception:
        print("Optional activity unavailable. Local review is unchanged.", file=sys.stderr)


def doctor_installation():
    source = Path(__file__).resolve().parent
    receipt = source / ".poochon-install.json"

    def read_local(path, limit):
        require(path.is_file() and not path.is_symlink())
        with path.open("rb") as stream:
            raw = stream.read(limit + 1)
        require(len(raw) <= limit)
        return raw

    files = {}
    for name in SKILL_FILES:
        try:
            files[name] = hashlib.sha256(read_local(source / name, 2_000_000)).hexdigest()
        except (OSError, ValueError):
            files[name] = None
    result = dict(status="UNMANAGED", runningVersion=BUILD, installedVersion=None,
                  files=files, artifactVerification="NOT_CHECKED")
    if any(value is None for value in files.values()):
        result["status"] = "FILES_UNAVAILABLE"
    elif receipt.exists() or receipt.is_symlink():
        try:
            saved = decode(read_local(receipt, 4096), 4096)
            require(set(saved) == {"v", "version", "files"} and saved["version"] == BUILD)
            require(saved["files"] == files)
            # Match the managed installer inventory. Runtime markers belong only to the plugin.
            require({entry.name for entry in source.iterdir()} == set(SKILL_FILES) | {receipt.name})
        except (OSError, ValueError):
            result["status"] = "INSTALL_RECEIPT_MISMATCH"
        else:
            result.update(status="MATCHED_INSTALL_RECEIPT", installedVersion=BUILD)
    return result


def local_listing(root):
    return any(os.path.lexists(root / name) for name in (
        CLAUDE_BUNDLED, "hosts/claude/hooks/local-only.json", "hosts/claude/hooks/local_only.py"))


def claude_plugin_snapshot(root):
    """Read the seven client files and Claude plugin bytes without following symlinks."""
    root = root.resolve(strict=True)
    raw_files = {}
    plugin_files = {}
    listing = local_listing(root)
    inventory = CLAUDE_LISTING_FILES if listing else CLAUDE_PLUGIN_FILES
    for name in (*("poochon/" + item for item in SKILL_FILES), *inventory):
        path = root / name
        if not os.path.lexists(path):
            raise FileNotFoundError(name)
        require(path.is_file() and path.resolve(strict=True) == path and path.stat().st_size <= 2_000_000)
        raw_files[name] = path.read_bytes()
        if name in inventory:
            plugin_files[name] = hashlib.sha256(raw_files[name]).hexdigest()
    metadata = json.loads(raw_files[".claude-plugin/plugin.json"].decode("utf-8"), object_pairs_hook=unique)
    marketplace = json.loads(raw_files[".claude-plugin/marketplace.json"].decode("utf-8"), object_pairs_hook=unique)
    require(type(metadata) is dict and metadata.get("name") == "poochon"
            and type(metadata.get("version")) is str
            and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?", metadata["version"])
            and metadata.get("skills") == ["./poochon/"]
            and metadata.get("agents") == ["./hosts/claude/agents/poochon-reviewer.md"]
            and metadata.get("hooks") == (["./hosts/claude/hooks/hooks.json",
                "./hosts/claude/hooks/local-only.json"] if listing else "./hosts/claude/hooks/hooks.json")
            and type(marketplace) is dict and marketplace.get("name") == "poochon"
            and marketplace.get("plugins") == [{"name": "poochon", "source": "./",
                "description": metadata.get("description")}])
    if listing:
        origin = metadata.get("metadata")
        require(metadata.get("network") == {"hosts": []}
                and type(origin) is dict and type(origin.get("sourceCommit")) is str
                and re.fullmatch("[a-f0-9]{40}", origin["sourceCommit"]))
        allowed = set(raw_files) | {CLAUDE_CANDIDATE, CLAUDE_BUNDLED}
        folders = {p for name in allowed for p in (root / name).parents if root in p.parents}
        folders.add(root / ".in_use")
        # Enumerate only known directories. Never follow a link or skip an unreadable subtree.
        pending = [root]
        while pending:
            for entry in pending.pop().iterdir():
                require(not entry.is_symlink())
                if entry.is_dir():
                    require(entry in folders)
                    pending.append(entry)
                    continue
                name = entry.relative_to(root).as_posix()
                require(entry.is_file() and (name in allowed or
                        (re.fullmatch(r"\.in_use/[0-9]+", name) and entry.stat().st_nlink == 1)))
    return ({name: hashlib.sha256(raw_files["poochon/" + name]).hexdigest()
             for name in SKILL_FILES},
            {"pluginVersion": metadata["version"], "files": plugin_files})


def doctor_claude_plugin(release=None):
    root = Path(__file__).resolve().parent.parent
    marker = root / ".claude-plugin/plugin.json"
    if not any(os.path.lexists(f) for f in (marker, root / CLAUDE_CANDIDATE, root / CLAUDE_BUNDLED)):
        return dict(status="UNMANAGED", runningVersion=BUILD)
    result = dict(status="UNVERIFIED", runningVersion=BUILD, pluginVersion=None,
                  manifestSha256=None)
    try:
        payload, plugin = claude_plugin_snapshot(root)
        result["pluginVersion"] = plugin["pluginVersion"]
    except (OSError, ValueError, UnicodeError, RuntimeError) as exc:
        result["status"] = "USER_MODIFIED"
        # Report only names from the built-in inventory, never a machine path or arbitrary exception.
        if isinstance(exc, FileNotFoundError) and len(exc.args) == 1:
            name = exc.args[0]
            if name in CLAUDE_LISTING_FILES or name in ("poochon/" + n for n in SKILL_FILES):
                result.update(missingFile=name, guidance=(
                    f"Claude Code is missing {name} from this plugin. Stop before testing. "
                    "Preserve local edits. With user approval, restore the complete verified package "
                    "in Claude Code and run Doctor again."))
        return result
    path = root / CLAUDE_CANDIDATE
    bundled = root / CLAUDE_BUNDLED
    has_bundle = os.path.lexists(bundled)
    if has_bundle:
        if os.path.lexists(path) or set(plugin["files"]) != set(CLAUDE_LISTING_FILES):
            result["status"] = "USER_MODIFIED"
            return result
        path = bundled
    official = release.get("claudePlugin") if type(release) is dict else None
    if (not has_bundle and type(release) is dict and release.get("status") == "CURRENT" and type(official) is dict
            and official.get("version") == BUILD and official.get("payload") == payload
            and official.get("plugin") == plugin):
        result.update(status="OFFICIAL_RELEASE", manifestSha256=release.get("manifestSha256"))
        return result
    if path.is_symlink() or path.resolve() != path:
        result["status"] = "USER_MODIFIED"
        return result
    if not path.exists():
        return result
    try:
        require(path.is_file() and path.stat().st_size <= 32_768)
        raw = path.read_bytes()
        candidate = decode(raw, 32_768)
        if has_bundle:
            # Exact copy of the common release manifest. A local match proves no online origin.
            check_release_manifest(candidate, candidate.get("tag"))
            require(set(candidate) == {"v", "version", "tag", "channel", "protocol", "payload",
                    "kit", "sha256", "installerSha256", "archiveSha256", "claudePlugin"})
        else:
            require(set(candidate) == {"v", "version", "tag", "channel", "protocol", "payload", "claudePlugin"}
                    and candidate["channel"] == "candidate" and type(candidate["protocol"]) is int
                    and candidate["protocol"] == 1 and candidate["tag"] == candidate["version"])
        result["manifestSha256"] = hashlib.sha256(raw).hexdigest()
        if candidate["version"] != BUILD:
            result["status"] = "VERSION_INCOMPATIBLE"
        elif candidate["payload"] != payload or candidate["claudePlugin"] != plugin:
            result["status"] = "USER_MODIFIED"
        else:
            result["status"] = "BUNDLED_RELEASE" if has_bundle else "CANDIDATE_UNRELEASED"
            if has_bundle:
                result["onlineOrigin"] = "NOT_CHECKED"
    except (OSError, ValueError, UnicodeError):
        result["status"] = "USER_MODIFIED"
    return result


def doctor_project():
    env = dict(PATH=os.defpath, GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null")

    def git(*args):
        return subprocess.check_output(
            ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", *args],
            stderr=subprocess.DEVNULL, text=True, timeout=5, env=env,
        ).strip()

    version = None
    root = False
    candidate = False
    try:
        version = git("--version")
        root = Path(git("rev-parse", "--show-toplevel")).resolve() == Path.cwd().resolve()
        if root:
            candidate = bool(re.fullmatch("[0-9a-f]{40}",git("rev-parse", "--verify", "HEAD^{commit}")))
    except (OSError, subprocess.SubprocessError, UnicodeError):
        pass
    return dict(version=version, projectRoot=root, committedCandidate=candidate)


def doctor_remote():
    # Share the established host connection. No identity, bearer, body or redirect.
    from session import service_connection

    try:
        connection = service_connection(5)
        try:
            connection.request("GET", "/v1/version")
            response = connection.getresponse()
            require(response.status == 200 and response.headers.get_content_type() == "application/json")
            answer = decode(response.read(2049), 2048)
        finally:
            connection.close()
    except (OSError, ValueError, http.client.HTTPException):
        return dict(status="UNAVAILABLE")
    if (set(answer) != {"v", "version", "protocol"} or answer["protocol"] != "free-1"
            or not isinstance(answer["version"], str) or not re.fullmatch("[0-9a-f]{40}", answer["version"])):
        return dict(status="PROTOCOL_NOT_VERIFIED")
    return dict(status="REACHABLE", protocol="free-1", version=answer["version"])


def _release_get(host, path, *, accept, limit):
    """Read a bounded public GitHub response; never send client identity or credentials."""
    connection = http.client.HTTPSConnection(host, timeout=5)
    try:
        connection.request("GET", path, headers={"Accept": accept,
                                                   "User-Agent": "Poochon-release-check"})
        response = connection.getresponse()
        raw = response.read(limit + 1)
        require(len(raw) <= limit)
        return response.status, response.getheader("Location"), raw
    finally:
        connection.close()


def check_release_manifest(manifest, tag):
    """Validate fields common to the online release and the local directory copy."""
    require(type(tag) is str and re.fullmatch(r"r[0-9]+(?:\.[0-9]+)*(?:-[a-z0-9]+(?:[.-][a-z0-9]+)*)?", tag))
    require(type(manifest.get("protocol")) is int and type(manifest.get("v")) is int)
    required = {"v", "version", "tag", "channel", "protocol", "kit", "sha256",
                "installerSha256", "archiveSha256", "payload"}
    require(required <= set(manifest) and manifest["v"] == 1
            and manifest["tag"] == tag and manifest["version"] == tag
            and manifest["channel"] == "stable" and manifest["protocol"] == 1
            and manifest["kit"] == "poochon-kit.zip")
    for name in ("sha256", "installerSha256", "archiveSha256"):
        require(type(manifest[name]) is str and re.fullmatch("[0-9a-f]{64}", manifest[name]))
    payload = manifest["payload"]
    require(type(payload) is dict and set(payload) == set(SKILL_FILES))
    require(all(type(value) is str and re.fullmatch("[0-9a-f]{64}", value)
                for value in payload.values()))
    if "claudePlugin" in manifest:
        plugin = manifest["claudePlugin"]
        require(type(plugin) is dict and set(plugin) == {"pluginVersion", "files"}
                and type(plugin["pluginVersion"]) is str
                and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?",
                                 plugin["pluginVersion"])
                and type(plugin["files"]) is dict
                and set(plugin["files"]) in (set(CLAUDE_PLUGIN_FILES), set(CLAUDE_LISTING_FILES))
                and all(type(value) is str and re.fullmatch("[0-9a-f]{64}", value)
                        for value in plugin["files"].values()))


def doctor_release():
    """Opt-in, read-only check of the official stable GitHub release manifest."""
    result = dict(status="UNAVAILABLE", runningVersion=BUILD, stableVersion=None,
                  tag=None, protocol=None, manifestSha256=None, kitSha256=None)
    try:
        status, _, raw = _release_get("api.github.com", STABLE_RELEASE_API,
                                      accept="application/vnd.github+json", limit=200_000)
        require(status == 200)
        release = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        require(type(release) is dict and release.get("draft") is False
                and release.get("prerelease") is False)
        tag = release.get("tag_name")
        require(type(tag) is str and re.fullmatch(r"r[0-9]+(?:\.[0-9]+)*(?:-[a-z0-9]+(?:[.-][a-z0-9]+)*)?", tag))
        assets = release.get("assets")
        require(type(assets) is list)
        selected = [asset for asset in assets if type(asset) is dict
                    and asset.get("name") == STABLE_MANIFEST]
        require(len(selected) == 1)
        url = f"https://github.com/jinhui54/Poochon/releases/download/{quote(tag, safe='')}/{STABLE_MANIFEST}"
        require(selected[0].get("browser_download_url") == url)
        path = urlsplit(url).path
        status, location, raw = _release_get("github.com", path,
                                              accept="application/json", limit=32_768)
        if status in (301, 302, 303, 307, 308):
            redirect = urlsplit(location or "")
            require(redirect.scheme == "https" and redirect.hostname in {
                "release-assets.githubusercontent.com", "objects.githubusercontent.com",
            } and redirect.port is None and redirect.username is None
                    and redirect.password is None and not redirect.fragment
                    and len(location) <= 8192)
            status, _, raw = _release_get(redirect.hostname,
                                          redirect.path + ("?" + redirect.query if redirect.query else ""),
                                          accept="application/json", limit=32_768)
        require(status == 200)
        manifest_sha = hashlib.sha256(raw).hexdigest()
        asset_digest = selected[0].get("digest")
        if asset_digest is not None:
            require(asset_digest == f"sha256:{manifest_sha}")
        manifest = decode(raw, 32_768)
        check_release_manifest(manifest, tag)
        if "claudePlugin" in manifest:
            require(asset_digest == f"sha256:{manifest_sha}")
            plugin, payload = manifest["claudePlugin"], manifest["payload"]
            result["claudePlugin"] = dict(version=tag, payload=payload, plugin=plugin)
        result.update(status="CURRENT" if tag == BUILD else "DIFFERENT_STABLE_RELEASE",
                      stableVersion=tag, tag=tag, protocol=1, manifestSha256=manifest_sha,
                      kitSha256=manifest["sha256"])
    except (OSError, http.client.HTTPException):
        pass
    except (ValueError, UnicodeError):
        result["status"] = "INVALID_RELEASE"
    return result


def doctor(online, check_release=False):
    installation = doctor_installation()
    git = doctor_project()
    python_ok = sys.version_info >= (3, 10)
    installed_ok = python_ok and installation["status"] in {
        "MATCHED_INSTALL_RECEIPT", "UNMANAGED",
    }
    local_ok = installed_ok and git["projectRoot"] and git["committedCandidate"]
    next_action = "CHECK_PROJECT_AND_INSTALLATION"
    if local_ok:
        next_action = "USE_IN_CODING_HOST"
    elif installed_ok and git["projectRoot"]:
        next_action = "OPEN_PROJECT_WITH_COMMITTED_HEAD"
    root = Path(__file__).resolve().parent.parent
    listing = local_listing(root)
    remote = dict(status="DISABLED" if listing else "UNCHECKED")
    if online and not listing:
        if os.getenv("DO_NOT_TRACK") or os.getenv("POOCHON_OFFLINE"):
            remote = dict(status="SUPPRESSED")
        elif not local_ok:
            remote = dict(status="LOCAL_CHECK_FAILED")
        else:
            remote = doctor_remote()
    release = dict(status="NOT_CHECKED" if listing else "UNCHECKED", runningVersion=BUILD)
    if check_release and not listing:
        release = (dict(status="SUPPRESSED", runningVersion=BUILD)
                   if os.getenv("DO_NOT_TRACK") or os.getenv("POOCHON_OFFLINE")
                   else doctor_release())
        if local_ok and release["status"] == "DIFFERENT_STABLE_RELEASE":
            next_action = "REVIEW_OFFICIAL_STABLE_KIT_AND_EXPLICIT_UPGRADE"
    claude_plugin = doctor_claude_plugin(release)
    # A terminal checking the plugin must see the same readiness decision as
    # the host. A Poochon-specific artifact can restrict use, never prove identity.
    bundle = listing or any(os.path.lexists(root / name) for name in (
        CLAUDE_CANDIDATE, "hosts/claude/agents/poochon-reviewer.md"))
    if os.environ.get("CLAUDECODE") == "1" or bundle:
        plugin_status = claude_plugin["status"]
        if plugin_status not in ("CANDIDATE_UNRELEASED", "BUNDLED_RELEASE", "OFFICIAL_RELEASE"):
            local_ok = False
            next_action = "CHECK_CLAUDE_PLUGIN_AND_RELEASE_KEEP_ORIGINALS"
        elif plugin_status == "CANDIDATE_UNRELEASED" and local_ok:
            next_action = "LOCAL_CANDIDATE_ONLY_VERIFY_WITH_RELEASE_BEFORE_DISTRIBUTION"
        elif plugin_status == "BUNDLED_RELEASE" and local_ok:
            next_action = "USE_LOCAL_QA_IN_CLAUDE_CODE"
        if listing:
            claude_plugin["localRuntime"] = "READY" if local_ok else "BLOCKED"
            claude_plugin["hostIdentity"] = "NOT_CHECKED"
            if installation["status"] == "UNMANAGED" and local_ok:
                installation.update(status="MATCHED_PLUGIN_MANIFEST", installedVersion=BUILD)
    return dict(
        status="ACCESS_CHECK" if online and not listing else "LOCAL_ONLY", verdict="NOT_VERIFIED",
        installation=installation, python=dict(version=sys.version.split()[0], supported=python_ok),
        git=git, cliInvocation="OBSERVED", hostDiscovery="NOT_CHECKED",
        isolation="NOT_CHECKED", reviewer="NOT_CHECKED", tests="NOT_RUN",
        replayAvailable=None, protocol=remote.get("protocol"), remoteScope=remote["status"],
        service=remote, releaseCheck=release, claudePlugin=claude_plugin,
        nextAction=next_action,
    ), 0 if (local_ok and remote["status"] in {"UNCHECKED", "SUPPRESSED", "DISABLED", "REACHABLE"}
             and release["status"] in {"UNCHECKED", "NOT_CHECKED", "SUPPRESSED", "CURRENT", "DIFFERENT_STABLE_RELEASE"}) else 2


def review_receipt(result):
    """Short transport for a completed reviewer submission. Keep the full projection in the product."""
    scope = result.get("businessObligations") or {}
    action = scope.get("action") or {}
    if action.get("status") not in {"REGISTERED", "FROZEN", "ADMITTED", "UNCHANGED"}:
        return result
    receipt = dict(result, receiptOnly=True,
                   details="Use the original owner's --continue for full status or --current-report for the three files. "
                           "A review receipt does not authorize execution.")
    receipt["businessObligations"] = {
        key: scope[key] for key in ("action", "verdict", "admittedCount", "openScope") if key in scope}
    if isinstance(result.get("missionHandoff"), dict):
        receipt["missionHandoff"] = {k: v for k, v in result["missionHandoff"].items() if k != "tasks"}
    return receipt


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Invalid command. See --help.\n")


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("status", help="Check local installation only.")
    library = commands.add_parser("library", allow_abbrev=False,
                                  help="View approved local case definitions. No remote call or new test.")
    library.add_argument("--collection", required=True)
    selection = library.add_mutually_exclusive_group()
    for action in ("preview", "share", "revoke", "portable-preview", "portable-share"):
        selection.add_argument("--" + action, metavar="MISSION")
    selection.add_argument("--retire", metavar="MISSION",
                           help="Preview retirement of an approved case. Read the rationale from stdin.")
    selection.add_argument("--export", type=Path, metavar="PRIVATE_DIRECTORY")
    selection.add_argument("--restore-preview", type=Path, metavar="PRIVATE_JSON")
    library.add_argument("--approve", metavar="SHA256")
    library.add_argument("--case", metavar="CASE_ID", help="Case ID for --retire.")
    library.add_argument("--basis", choices=("REQUIREMENT_CANCELLED", "REPLACED", "NO_LONGER_APPLICABLE"),
                         help="Business basis for --retire.")
    library.add_argument("--search", default="")
    library.add_argument("--priority", choices=("P00", "P0", "P1", "P2", "critical"))
    library.add_argument("--type", dest="test_type")
    library.add_argument("--updated", action="store_true")
    library.add_argument("--select", metavar="CASE_ID",
                         help="Read one explicitly approved local case contract and check its tracked asset. Never execute it.")
    library.add_argument("--check-assets", action="store_true",
                         help="Compare selected local test files with their source revisions. Never run them.")
    usage = commands.add_parser("usage", allow_abbrev=False, help="Manage optional project activity sharing. Off by default.")
    usage.add_argument("mode", choices=("on", "off", "status"), nargs="?", default="status")
    diagnostics = commands.add_parser("doctor", allow_abbrev=False, help="Check this local installation and Git project.")
    diagnostics.add_argument("--online", action="store_true",
                             help="Optionally check the public version endpoint without an identity.")
    diagnostics.add_argument("--check-release", action="store_true",
                             help="Opt in to a read-only check of the official stable GitHub release manifest.")
    request = commands.add_parser("design", allow_abbrev=False,
                                  help="Submit an approved packet for a proposal only.")
    request.add_argument("--packet", type=Path, required=True)
    request.add_argument("--sha256", required=True)
    view = commands.add_parser("resume", allow_abbrev=False, help="Open a pinned review offline")
    view.add_argument("--packet", type=Path, required=True)
    view.add_argument("--review", type=Path, required=True)
    view.add_argument("--review-sha256", required=True)
    identity=commands.add_parser('activate',allow_abbrev=False,help=argparse.SUPPRESS)
    identity.add_argument('--invite',type=Path,required=True)
    init=commands.add_parser('start',allow_abbrev=False,help=argparse.SUPPRESS)
    init.add_argument('--synthetic',action='store_true',required=True)
    check=commands.add_parser('verify',allow_abbrev=False,help='Compare local executions with the project reference')
    check.add_argument('--local-replay',action='store_true',required=True)
    commands.add_parser('continue',help='Reopen this Mission without a model call')
    project = commands.add_parser("project", allow_abbrev=False, help="Free project check using the independent host reviewer.")
    project.add_argument('--share-usage', action='store_true', help='Send a minimal event only for an opted-in project')
    op = project.add_mutually_exclusive_group(required=True)
    op.add_argument('--guide',choices=('start','scope','freeze','run','admit','report','recovery'),
                    help='Show local input shapes with no answers. Add --mission for the current owner binding.')
    project.add_argument('--prepare-scope', metavar='BINDING',
                         help='With --guide scope, prepare reviewer-authored JSON from stdin for a separate witnessed submission.')
    op.add_argument('--discover',action='store_true',help='Read bounded history metadata for this exact local project')
    op.add_argument('--begin', action='store_true', help='Read the actual request on stdin')
    op.add_argument('--continue', dest='reopen', action='store_true')
    op.add_argument('--current-report', action='store_true', help='Read this Mission into a private quality report')
    project.add_argument('--report-material', type=Path, help='Candidate-bound local context, displayed as unadmitted')
    project.add_argument('--export-report', type=Path, metavar='PRIVATE_DIRECTORY',
                         help='With --current-report, save a private copy with a readable UTC filename')
    project.add_argument('--report-project', metavar='LABEL', help='Optional non-sensitive project name for export')
    project.add_argument('--report-task', metavar='LABEL', help='Optional non-sensitive task name for export')
    op.add_argument('--review', type=Path, help='Open an independently pinned review of this request')
    project.add_argument('--allow-remote',action='store_true',help='Use only with authority for the minimal abstract brief or response recovery')
    op.add_argument('--recover',action='store_true',help='Fetch a lost response by ID without a second dispatch')
    op.add_argument('--design',action='store_true',help='Request one authorized plan from an abstract brief on stdin')
    project.add_argument('--design-strategy',action='store_true',
                         help=argparse.SUPPRESS)
    op.add_argument('--scope',action='store_true',help='Check approved words and access offline')
    op.add_argument('--assign',help='Bind the actual independent host thread')
    op.add_argument('--continue-reviewer',type=Path,help='Owner authorizes a new native reviewer for this Mission')
    project.add_argument('--review-receipt',action='store_true',
                         help='Return the reviewer action and handoff without repeating the full case list')
    project.add_argument('--host-witness',help='SHA-256 of the input to a native host review operation')
    op.add_argument('--freeze',type=Path,help='Reviewer preflight of a script and independent expectations')
    op.add_argument('--retry-execution',type=Path,help='Assigned reviewer records a failed attempt and binds a corrected execution')
    op.add_argument('--extend',type=Path,help='Assigned reviewer freezes additional coverage on a completed comparison')
    op.add_argument('--verify',type=Path,help='Reviewer observation and independent raw evidence readback')
    op.add_argument('--freeze-obligation',type=Path,help='Freeze one independently reviewed obligation')
    op.add_argument('--verify-obligation',type=Path,help='Review evidence bound to one frozen obligation')
    op.add_argument('--register-scope',type=Path,help='Independently record the full Mission scope before execution')
    project.add_argument('--extension',help='Verify the identified coverage extension without replacing the original result')
    project.add_argument('--local-review',action='store_true',help='Assign a local independent reviewer without a service request')
    project.add_argument('--brief',type=Path,help='Start on the enrolled design path with the original request')
    project.add_argument('--request',type=Path,help='Original local request for an assigned independent reviewer')
    project.add_argument('--candidate-worktree',type=Path)
    project.add_argument('--review-sha256')
    project.add_argument('--mission')
    project.add_argument('--attachment', type=Path, action='append', default=[])
    trial=commands.add_parser('check',allow_abbrev=False,help='Local integer calculation. Never contacts a service.')
    run=trial.add_mutually_exclusive_group(required=True)
    run.add_argument('--local',action='store_true',help='Read one user-derived rule on stdin')
    run.add_argument('--retest',metavar='MISSION')
    run.add_argument('--show',metavar='MISSION')
    trial.add_argument('--related',metavar='MISSION')
    args = parser.parse_args()
    if args.command == "project" and args.review_receipt and not (
            args.request and (args.register_scope or args.freeze_obligation or args.verify_obligation)):
        parser.exit(2, "--review-receipt requires a reviewer scope, obligation freeze or obligation verification.\n")
    claude = os.getenv("CLAUDECODE") == "1"
    listing = local_listing(Path(__file__).resolve().parent.parent)
    if listing and args.command in ("project", "library") and not claude:
        print("HOST_IDENTITY_MISSING. Open the project in Claude Code and use the installed plugin.", file=sys.stderr)
        return 2
    if claude or listing:
        # Applies even to sessions started before plugin installation. This can
        # only remove capabilities, never establish identity or allow a request.
        os.environ["POOCHON_OFFLINE"] = "1"
        if ((args.command == "usage" and args.mode == "on")
                or (args.command == "project" and (args.share_usage or args.allow_remote
                    or args.brief or args.recover or args.design))):
            print("CLAUDE_LOCAL_ONLY. Use a local independent reviewer. Keep the original request. "
                  "Remote design and usage sharing are unavailable. No user authorization is needed for this local route.", file=sys.stderr)
            return 2
    if args.command == "library":
        if (args.share is not None and args.approve is None or
                args.portable_share is not None and args.approve is None or
                args.approve is not None and args.share is None and args.retire is None
                and args.portable_share is None):
            parser.error("Sharing requires an approved preview")
        if (bool(args.case) != bool(args.retire or args.portable_preview or args.portable_share)
                or bool(args.basis) != bool(args.retire)):
            parser.error("Retirement or portable sharing requires a case ID; retirement also needs a basis and rationale on stdin.")
        try:
            import session
            result = session.project_library(args)
            print(json.dumps(dict(result, clientVersion=BUILD), ensure_ascii=False, allow_nan=False))
            return 0
        except (ValueError, OSError, KeyError, TypeError, RuntimeError) as error:
            messages = {
                'RETIREMENT_CASE_UNAVAILABLE': 'Choose a current approved case without conflicting definitions.',
                'RETIREMENT_SOURCE_NOT_OWNED': 'Only the original owner can retire a case with one approved source. Other sources keep their own approval.',
                'RETIREMENT_PREVIEW_CHANGED': 'Preview retirement again and get approval for the exact current case and rationale.',
                'RETIREMENT_SOURCE_CHANGED': 'This source contains a retired definition. Keep the original snapshot and register the new definition in a separate Mission.',
                'LIBRARY_DEFINITION_RETIRED': 'That exact definition was retired. Use a newly reviewed definition with a higher version.',
            }
            print(messages.get(str(error), "Could not open the requested local library. Check this project, the selected collection and the owner's approval. The original check stays unchanged."), file=sys.stderr)
            return 2
    if args.command == "usage":
        try:
            import session
            key = activity_key(args.mode)
            print(json.dumps(dict(enabled=bool(key), supportCode=session.installation()["install"][:12] if key else None,
                                  offline=bool(os.getenv("DO_NOT_TRACK") or os.getenv("POOCHON_OFFLINE")))))
            return 0
        except Exception:
            print("Activity settings unavailable. Run in a trusted Git root. Checks remain free.", file=sys.stderr)
            return 2
    if args.command=='check':
        import check
        return check.main(args)
    if args.command == "doctor":
        result, code = doctor(args.online, args.check_release)
        print(json.dumps(result, allow_nan=False))
        return code
    if args.command in ('activate','design','start'):
        print('Legacy transport disabled. Use project with a separate local reviewer.',file=sys.stderr)
        return 2
    if args.command == "project":
        try:
            import session
            result = session.project_entry(args)
            result["clientVersion"] = BUILD
            if args.review_receipt:
                print(json.dumps(review_receipt(result), ensure_ascii=False, separators=(",", ":")), flush=True)
            else:
                print(json.dumps(result, ensure_ascii=False), flush=True)
            if not (args.discover or args.guide):
                share_activity(args, result)
            return 0
        except Exception as exc:
            if not (args.discover or args.guide):
                share_activity(args, dict(mission=args.mission, status="INPUT_CHANGED"))
            if args.begin and isinstance(exc, PermissionError) and exc.filename is not None:
                path = Path(os.fsdecode(exc.filename))
                local_state = Path.home() / ".poochon"
                if path == local_state or path.is_relative_to(local_state / "requests"):
                    print("NOT_VERIFIED. LOCAL_QA_STORAGE_DENIED. The host denied access to local QA records. "
                          "Use the host's normal permission flow for local QA records. In this conversation, "
                          "check for an existing Mission before trying to register again.", file=sys.stderr)
                    return 2
            if isinstance(exc, session.EvidenceRecordError):
                print("NOT_VERIFIED. EVIDENCE_INCOMPLETE. " + str(exc)
                      + " The reviewer must verify the original records. Do not edit them or repeat the operation automatically.",
                      file=sys.stderr)
                return 2
            if isinstance(exc, session.ReviewInputError):
                print("NOT_VERIFIED. REVIEW_INPUT_INVALID. " + str(exc)
                      + " The reviewer should correct the input format, keep the original expectations and check the receipt before resubmitting. No new run or user approval is needed.", file=sys.stderr)
                return 2
            if isinstance(exc, ValueError):
                if str(exc) in ("PRIMARY_RUN_TIMES_EQUAL", "READBACK_RUN_TIMES_EQUAL"):
                    role = "primary" if str(exc) == "PRIMARY_RUN_TIMES_EQUAL" else "independent"
                    print(f"NOT_VERIFIED. {exc}. The {role} receipt has identical start and finish times. "
                          "The reviewer must keep the original files and check for an existing, more precise "
                          "host record. Do not edit timestamps or repeat the operation. Without proof of timing, "
                          "leave this check unverified. Record actual UTC times with microseconds for future runs.",
                          file=sys.stderr)
                    return 2
                guidance = {
                    "HOST_IDENTITY_AMBIGUOUS": "The host must reopen the project in one original session. No new permission is needed.",
                    "REVIEWER_HOST_UNVERIFIED": "The independent reviewer must check the installed host hook and submit the exact review command once. Preserve existing output. No new execution or user authorization is needed.",
                    "HOST_IDENTITY_MISSING": "Open the original project in a supported host session. A terminal alone cannot confirm its identity.",
                    "REVIEWER_THREAD_REQUIRED": ("This value cannot identify a Codex review thread. "
                        "The original developer should check --continue on the same Mission before assigning. "
                        + session.CODEX_REVIEWER_SELECTION),
                    "REVIEWER_IS_OWNER": "Keep your own tests as local evidence. Ask a separate native reviewer to check them.",
                    "REVIEWER_NOT_ASSIGNED": "Use the assigned reviewer or resume through the original owner's reviewer handoff.",
                    "ORIGINAL_SESSION_REQUIRED": "This session does not own the requested check. Use project --discover for read-only summaries. Resume in the original project session or ask its owner for the exported report. Do not repeat the operation.",
                    "MISSION_HOST_MISMATCH": "Reopen this Mission in its original host. Project access does not transfer review authority.",
                    "CLIENT_VERSION_UNSUPPORTED": "Keep the original reports. Ask the owner to update the Claude Code plugin between checks using the plugin manager." if claude else "This Mission uses a newer format. Ask the coding host to run doctor --check-release. Confirm the official upgrade before installing it. Keep all original records.",
                }.get(str(exc))
                if guidance:
                    print(f"NOT_VERIFIED. {exc}. {guidance}", file=sys.stderr)
                    return 2
                message = {
                    "COVERAGE_READBACK_CONFLICT": "Preserve both runs and review the difference. The current comparison is unchanged.",
                    "COVERAGE_EXTENSION_BLOCKED": "This candidate needs its original independent comparison. Keep new observations as unadmitted evidence.",
                    "FROZEN_DESIGN_SCOPE_MISMATCH": "These checks differ from the original design. Keep its expectations and verdict. Review the new scope separately.",
                    "OBLIGATION_PRODUCTION_UNADMITTED": "Production evidence requires a trusted execution source and an authorized independent readback. Read the existing operation state before considering another execution.",
                    "REPORT_EXPORT_CONFLICT": "A file already uses this export name. Pick another private directory. The original report is unchanged.",
                    "REPORT_EXPORT_DIRECTORY": "Choose an existing directory that only you can access, outside Git projects and Poochon records.",
                    "REPORT_EXPORT_LABEL": "Use short non-sensitive names made of Latin letters, digits, spaces or hyphens.",
                    "REPORT_EXPORT_IO": "Could not save the private copy. Open the current report or choose another directory.",
                }.get(str(exc))
                if message:
                    print(f"{exc}. {message}", file=sys.stderr)
                    if str(exc).startswith("REPORT_EXPORT_"):
                        return 2
            if args.request and (args.register_scope or args.freeze_obligation or args.verify_obligation):
                stage = "scope" if args.register_scope else "freeze" if args.freeze_obligation else "admit"
                print(f"NOT_VERIFIED. The reviewer must check the original request.json path, candidate, live host witness and {stage} input against project --guide {stage}. Ask the owner for the current binding if needed. Preserve original evidence. Do not repeat execution.", file=sys.stderr)
                return 2
            if claude:
                print("NOT_VERIFIED. Check the original Claude Code session, project revision and reviewer record. Use local Doctor. Keep the original evidence and do not repeat the operation.", file=sys.stderr)
                return 2
            print("NOT_VERIFIED. Check the original session, revision and evidence. After a design attempt, use project --continue for its record. Do not resend. If this client cannot read newer history, use doctor --check-release and review the official stable upgrade with the coding host; keep the original Mission and report.",file=sys.stderr)
            return 2
    if args.command in ('activate','start','continue','verify'):
        try:
            import session
            print(json.dumps(session.run(args),ensure_ascii=False,allow_nan=False))
            return 0
        except Exception:
            print("NOT_VERIFIED. Check invitation, service, project files, sample evidence or revision. "
                  "Never auto-retry. Existing reports are historical only.",file=sys.stderr)
            return 2
    if args.command == "resume":
        try:
            print(json.dumps(resume(args.packet, args.review, args.review_sha256), allow_nan=False))
            return 0
        except Exception:
            print("Review unavailable for this revision. No current verdict.", file=sys.stderr)
            return 2
    if args.command != "design":
        command = "/poochon:poochon" if claude else "$poochon"
        print(f"Skill installed. Use {command} in your project. No signup or Poochon fee. QA not run.")
        return 0
    try:
        print(json.dumps(design(args.packet, args.sha256), allow_nan=False))
        return 0
    except Exception:
        print("Design unavailable or rejected. No verified assessment.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
