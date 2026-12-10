#!/usr/bin/env python3
"""Verify an offline execution receipt against independently supplied anchors.

This checks integrity and declared check outcomes, not actor identity, approval,
or whether the observations actually happened.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat


ARTIFACTS = ("contract", "before", "after", "policy", "result")
STATUSES = ("PASS", "FAIL", "NOT_VERIFIED", "BLOCKED")
MAX_PROOF_BYTES = 256 * 1024
MAX_ARTIFACT_BYTES = 1024 * 1024
MAX_CHECKS = 256
MAX_DEPTH = 32
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
GIT_RE = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
SHA_RE = re.compile(r"[0-9a-f]{64}\Z")


class InvalidProof(ValueError):
    """A receipt is malformed or fails an integrity check."""


def strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidProof("duplicate JSON key")
        result[key] = value
    return result


def bounded_json(value, depth=0):
    if depth > MAX_DEPTH:
        raise InvalidProof("JSON nesting limit exceeded")
    if isinstance(value, dict):
        if len(value) > 1024:
            raise InvalidProof("JSON object too large")
        for key, item in value.items():
            if not isinstance(key, str) or len(key) > 256:
                raise InvalidProof("invalid JSON key")
            bounded_json(item, depth + 1)
    elif isinstance(value, list):
        if len(value) > 1024:
            raise InvalidProof("JSON array too large")
        for item in value:
            bounded_json(item, depth + 1)
    elif isinstance(value, str) and len(value) > 65536:
        raise InvalidProof("JSON string too large")


def parse_json(data):
    try:
        value = json.loads(data, object_pairs_hook=strict_object,
                           parse_constant=lambda _: (_ for _ in ()).throw(InvalidProof("non-finite JSON number")))
        bounded_json(value)
        return value
    except InvalidProof:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError) as exc:
        raise InvalidProof("malformed JSON") from exc


def exact_keys(value, keys, label):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise InvalidProof(f"invalid {label} fields")


def required_keys(value, keys, label):
    if not isinstance(value, dict) or not set(keys) <= set(value):
        raise InvalidProof(f"missing {label} fields")


def valid_id(value):
    return isinstance(value, str) and ID_RE.fullmatch(value) is not None


def valid_git(value):
    return isinstance(value, str) and GIT_RE.fullmatch(value) is not None


def valid_sha(value):
    return isinstance(value, str) and SHA_RE.fullmatch(value) is not None


def read_regular(path, limit):
    try:
        if not stat.S_ISREG(path.lstat().st_mode) or path.is_symlink():
            raise InvalidProof("reference is not a real regular file")
        if path.stat().st_size > limit:
            raise InvalidProof("file exceeds size limit")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(path, flags), "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise InvalidProof("reference is not a regular file")
            data = stream.read(limit + 1)
        if len(data) > limit:
            raise InvalidProof("file exceeds size limit")
        return data
    except (OSError, ValueError) as exc:
        if isinstance(exc, InvalidProof):
            raise
        raise InvalidProof("unreadable reference") from exc


def artifact_path(root, reference):
    if not isinstance(reference, str) or not reference or len(reference) > 1024:
        raise InvalidProof("invalid artifact path")
    relative = Path(reference)
    if relative.is_absolute() or any(part in (".", "..") for part in relative.parts):
        raise InvalidProof("unsafe artifact path")
    current = root
    try:
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                raise InvalidProof("artifact path uses a symlink")
        resolved = current.resolve(strict=True)
        if not resolved.is_relative_to(root):
            raise InvalidProof("artifact path escapes proof root")
        return resolved
    except (OSError, RuntimeError) as exc:
        raise InvalidProof("unreadable artifact path") from exc


def validate_contract(contract, case_id):
    required_keys(contract, ("schema", "caseId", "expectedChecks"), "contract")
    if contract["schema"] != "poochon.execution-case/v1" or contract["caseId"] != case_id:
        raise InvalidProof("contract version or case mismatch")
    checks = contract["expectedChecks"]
    if not isinstance(checks, list) or not 1 <= len(checks) <= MAX_CHECKS:
        raise InvalidProof("invalid expectedChecks")
    ids = []
    for check in checks:
        exact_keys(check, ("id", "hard"), "expected check")
        if not valid_id(check["id"]) or type(check["hard"]) is not bool:
            raise InvalidProof("invalid expected check")
        ids.append(check["id"])
    if len(set(ids)) != len(ids):
        raise InvalidProof("duplicate expected check")
    return ids


def validate_result(result, case_id, target, expected_ids):
    exact_keys(result, ("schema", "caseId", "target", "checks"), "result")
    if result["schema"] != "poochon.execution-result/v1" or result["caseId"] != case_id:
        raise InvalidProof("result version or case mismatch")
    if result["target"] != target:
        raise InvalidProof("result target mismatch")
    checks = result["checks"]
    if not isinstance(checks, list) or len(checks) != len(expected_ids):
        raise InvalidProof("incomplete result checks")
    ids = []
    statuses = []
    for check in checks:
        exact_keys(check, ("id", "status", "reason"), "result check")
        if (not valid_id(check["id"]) or check["status"] not in STATUSES
                or not isinstance(check["reason"], str) or not check["reason"].strip()
                or len(check["reason"]) > 4096):
            raise InvalidProof("invalid result check")
        ids.append(check["id"])
        statuses.append(check["status"])
    if len(set(ids)) != len(ids) or set(ids) != set(expected_ids):
        raise InvalidProof("result checks do not cover contract")
    for status in ("FAIL", "BLOCKED", "NOT_VERIFIED"):
        if status in statuses:
            return status
    return "PASS"


def verify(proof_path, proof_sha256, expected_commit, expected_tree, case_id):
    """Return (machine-readable finding, exit code). Only an external digest anchors proof."""
    try:
        if not (valid_sha(proof_sha256) and valid_git(expected_commit)
                and valid_git(expected_tree) and valid_id(case_id)):
            raise InvalidProof("invalid external anchor")
        proof_file = Path(proof_path).absolute()
        proof_bytes = read_regular(proof_file, MAX_PROOF_BYTES)
        if hashlib.sha256(proof_bytes).hexdigest() != proof_sha256:
            raise InvalidProof("proof digest mismatch")
        proof = parse_json(proof_bytes)
        exact_keys(proof, ("schema", "caseId", "target", "artifacts"), "proof")
        if proof["schema"] != "poochon.execution-proof/v1" or proof["caseId"] != case_id:
            raise InvalidProof("proof version or case mismatch")
        target = proof["target"]
        exact_keys(target, ("commit", "tree"), "target")
        if (not valid_git(target["commit"]) or not valid_git(target["tree"])
                or target != {"commit": expected_commit, "tree": expected_tree}):
            raise InvalidProof("target revision mismatch")
        artifacts = proof["artifacts"]
        exact_keys(artifacts, ARTIFACTS, "artifacts")
        root = proof_file.parent.resolve(strict=True)
        seen = {proof_file.resolve(strict=True)}
        documents = {}
        for name in ARTIFACTS:
            ref = artifacts[name]
            exact_keys(ref, ("path", "sha256"), f"{name} reference")
            if not valid_sha(ref["sha256"]):
                raise InvalidProof(f"invalid {name} digest")
            path = artifact_path(root, ref["path"])
            if path in seen:
                raise InvalidProof("duplicate artifact file")
            seen.add(path)
            data = read_regular(path, MAX_ARTIFACT_BYTES)
            if hashlib.sha256(data).hexdigest() != ref["sha256"]:
                raise InvalidProof(f"{name} digest mismatch")
            document = parse_json(data)
            if not isinstance(document, dict):
                raise InvalidProof(f"{name} must be a JSON object")
            documents[name] = document
        expected_ids = validate_contract(documents["contract"], case_id)
        assessment = validate_result(documents["result"], case_id, target, expected_ids)
        return {"proofStatus": "VERIFIED", "assessmentStatus": assessment,
                "caseId": case_id, "target": target,
                "note": "Evidence integrity only; actor and observation authenticity are not verified."}, (0 if assessment == "PASS" else 1)
    except InvalidProof as exc:
        return {"proofStatus": "INVALID", "error": str(exc)}, 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proof", required=True)
    parser.add_argument("--proof-sha256", required=True)
    parser.add_argument("--expected-commit", required=True)
    parser.add_argument("--expected-tree", required=True)
    parser.add_argument("--case-id", required=True)
    args = parser.parse_args()
    finding, code = verify(args.proof, args.proof_sha256, args.expected_commit,
                           args.expected_tree, args.case_id)
    print(json.dumps(finding, sort_keys=True, separators=(",", ":")))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
