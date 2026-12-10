#!/usr/bin/env python3
"""Offline, synthetic support-routing preview. No service or model is called."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path


CASE_ID = "SUPPORT-ROUTE-01"
SOURCE = Path(__file__).resolve()
REPO = SOURCE.parents[3]
SOURCE_REL = SOURCE.relative_to(REPO).as_posix()
CHECKS = (
    "open_billing_to_manual",
    "open_access_to_manual",
    "closed_billing_retained",
    "generic_open_retained",
    "no_other_effects",
    "cold_read_monotonic",
)


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=REPO, stderr=subprocess.DEVNULL).decode().strip()


def bound_target():
    """Reject when this self-contained executable is not in the exact HEAD tree."""
    commit, tree = git("rev-parse", "HEAD", "HEAD^{tree}").splitlines()
    try:
        committed = subprocess.check_output(
            ["git", "show", f"HEAD:{SOURCE_REL}"], cwd=REPO, stderr=subprocess.DEVNULL
        )
    except subprocess.CalledProcessError as exc:
        raise ValueError("preview source is absent from Git HEAD") from exc
    if SOURCE.read_bytes() != committed:
        raise ValueError("preview source differs from Git HEAD")
    return {"commit": commit, "tree": tree}


def contract():
    return {
        "schema": "poochon.execution-case/v1",
        "caseId": CASE_ID,
        "expectedChecks": [{"id": item, "hard": True} for item in CHECKS],
        "domain": {
            "expectedRoute": {
                "BILL-OPEN": "manual",
                "ACCESS-OPEN": "manual",
                "BILL-CLOSED": "retain",
                "GENERAL-OPEN": "retain",
            }
        },
    }


def initial_state():
    return {
        "requests": [
            {"id": "BILL-OPEN", "type": "BILLING", "status": "open", "route": "retain"},
            {"id": "ACCESS-OPEN", "type": "ACCESS", "status": "open", "route": "retain"},
            {"id": "BILL-CLOSED", "type": "BILLING", "status": "closed", "route": "retain"},
            {"id": "GENERAL-OPEN", "type": "GENERAL", "status": "open", "route": "retain"},
        ],
        "manualQueue": [],
        "notifications": [],
        "payments": [],
    }


def route(before, policy):
    """Execute the configured transition; a replay cannot duplicate queue entries."""
    state = json.loads(json.dumps(before))
    for request in state["requests"]:
        if request["status"] == "open" and request["type"] in policy["manualReviewTypes"]:
            request["route"] = "manual"
            if request["id"] not in state["manualQueue"]:
                state["manualQueue"].append(request["id"])
    return state


def assess_from_disk(case_dir):
    """Cold read saved snapshots; expected outcomes come from the frozen contract."""
    read = lambda name: json.loads((case_dir / name).read_text())
    frozen, before, after, policy = (read(n) for n in ("contract.json", "before.json", "after.json", "policy.json"))
    expected = frozen["domain"]["expectedRoute"]
    original = {r["id"]: r for r in before["requests"]}
    observed = {r["id"]: r for r in after["requests"]}
    routed = lambda key: observed.get(key, {}).get("route") == expected[key]
    check = {
        "open_billing_to_manual": routed("BILL-OPEN") and "BILL-OPEN" in after["manualQueue"],
        "open_access_to_manual": routed("ACCESS-OPEN") and "ACCESS-OPEN" in after["manualQueue"],
        "closed_billing_retained": routed("BILL-CLOSED") and "BILL-CLOSED" not in after["manualQueue"],
        "generic_open_retained": routed("GENERAL-OPEN") and "GENERAL-OPEN" not in after["manualQueue"],
        "no_other_effects": (
            set(original) == set(observed)
            and all({k: v for k, v in observed[i].items() if k != "route"} ==
                    {k: v for k, v in original[i].items() if k != "route"} for i in original)
            and after["notifications"] == before["notifications"] == []
            and after["payments"] == before["payments"] == []
            and after.keys() == before.keys()
            and set(after["manualQueue"]) ==
                {key for key, request in observed.items() if request["route"] == "manual"}
            and len(after["manualQueue"]) == len(set(after["manualQueue"]))
        ),
        "cold_read_monotonic": route(after, policy) == after,
    }
    return [{"id": item["id"], "status": "PASS" if check[item["id"]] else "FAIL",
             "reason": "observed cold-read state satisfies frozen expectation" if check[item["id"]]
             else "observed cold-read state violates frozen expectation"}
            for item in frozen["expectedChecks"]]


def write_demo(out_dir, target):
    if out_dir.exists():
        raise ValueError("output directory already exists; refusing overwrite")
    out_dir.mkdir(parents=True)
    summaries = {}
    frozen_bytes = encoded(contract())
    for label, types in (("baseline", ["BILLING"]), ("repaired", ["BILLING", "ACCESS"])):
        directory = out_dir / label
        directory.mkdir()
        policy = {"schema": "poochon.support-routing/v1", "manualReviewTypes": types}
        before = initial_state()
        after = route(before, policy)
        documents = {"contract": frozen_bytes, "before": encoded(before), "after": encoded(after),
                     "policy": encoded(policy)}
        for name, data in documents.items():
            (directory / f"{name}.json").write_bytes(data)
        checks = assess_from_disk(directory)
        result = {"schema": "poochon.execution-result/v1", "caseId": CASE_ID,
                  "target": target, "checks": checks}
        documents["result"] = encoded(result)
        (directory / "result.json").write_bytes(documents["result"])
        proof = {"schema": "poochon.execution-proof/v1", "caseId": CASE_ID, "target": target,
                 "artifacts": {name: {"path": f"{name}.json", "sha256": sha(data)}
                               for name, data in documents.items()}}
        (directory / "proof.json").write_bytes(encoded(proof))
        summaries[label] = {"verdict": "PASS" if all(c["status"] == "PASS" for c in checks) else "FAIL",
                            "failedChecks": [c["id"] for c in checks if c["status"] == "FAIL"]}
    comparison = {"caseId": CASE_ID, "target": target, "assessment": summaries,
                  "changedPolicyField": "manualReviewTypes", "source": SOURCE_REL,
                  "sourceSha256": sha(SOURCE.read_bytes()),
                  "scope": "synthetic local routing only; no external queue, model, payment, or customer effect"}
    (out_dir / "compare.json").write_bytes(encoded(comparison))
    return comparison


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        target = bound_target()
        summary = write_demo(args.out_dir, target)
    except (ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(2, f"preview refused: {exc}\n")
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
