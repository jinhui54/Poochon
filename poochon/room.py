#!/usr/bin/env python3
"""Project-local checks and independent review. Project design requires an invitation."""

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
from urllib.parse import urlsplit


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


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Invalid command. See --help.\n")


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("status", help="Check local installation only.")
    doctor=commands.add_parser("doctor", allow_abbrev=False, help="Check local replay and assignment.")
    doctor.add_argument("--online", action="store_true", help="Check invitation with the service. No design call.")
    request = commands.add_parser("design", allow_abbrev=False,
                                  help="Submit an approved packet for a proposal only.")
    request.add_argument("--packet", type=Path, required=True)
    request.add_argument("--sha256", required=True)
    view = commands.add_parser("resume", allow_abbrev=False, help="Open a pinned review offline")
    view.add_argument("--packet", type=Path, required=True)
    view.add_argument("--review", type=Path, required=True)
    view.add_argument("--review-sha256", required=True)
    identity=commands.add_parser('activate',allow_abbrev=False,help='Activate this project once')
    identity.add_argument('--invite',type=Path,required=True)
    init=commands.add_parser('start',allow_abbrev=False,help='Invite only. Read the invoking line on stdin')
    init.add_argument('--synthetic',action='store_true',required=True)
    check=commands.add_parser('verify',allow_abbrev=False,help='Compare local executions with the project reference')
    check.add_argument('--local-replay',action='store_true',required=True)
    commands.add_parser('continue',help='Reopen this Mission without a model call')
    project = commands.add_parser("project", allow_abbrev=False, help="Local project, with optional invited remote design.")
    op = project.add_mutually_exclusive_group(required=True)
    op.add_argument('--begin', action='store_true', help='Read the actual request on stdin')
    op.add_argument('--continue', dest='reopen', action='store_true')
    op.add_argument('--review', type=Path, help='Open an independently pinned review of this request')
    op.add_argument('--activate',type=Path,help='Enroll this checkout using a private project invitation')
    op.add_argument('--design',action='store_true',help='Request one authorized plan from an abstract brief on stdin')
    op.add_argument('--scope',action='store_true',help='Check approved words and access offline')
    op.add_argument('--assign',help='Bind the actual independent host thread')
    op.add_argument('--freeze',type=Path,help='Reviewer preflight of a script and independent expectations')
    op.add_argument('--verify',type=Path,help='Reviewer observation and independent raw evidence readback')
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
    if args.command=='check':
        import check
        return check.main(args)
    if args.command in ('activate','design','start') or getattr(args,'online',False):
        print('Legacy transport disabled. Use project with a scoped invitation or a separate local review.',file=sys.stderr)
        return 2
    if args.command == "project":
        try:
            import session
            print(json.dumps(session.project_entry(args),ensure_ascii=False))
            return 0
        except Exception:
            print("NOT_VERIFIED. Check the original session, revision and evidence. After a design attempt, use project --continue for its record. Do not resend.",file=sys.stderr)
            return 2
    if args.command in ('activate','start','continue','verify') or (
            args.command=='doctor' and Path('.git/poochon/identity').is_file()):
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
        print("Local invitation stored. Use continue for current review." if Path(".git/poochon/identity").is_file() else "No local invitation. QA not run.")
        return 0
    try:
        print(json.dumps(design(args.packet, args.sha256), allow_nan=False))
        return 0
    except Exception:
        print("Design unavailable or rejected. No verified assessment.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
