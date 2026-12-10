#!/usr/bin/env python3
"""Offline production-delivery structure checks. No evidence or authority authentication."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys


RECORD_FIELDS = (
    "mission_id", "owner", "assurer", "outcome", "target", "scope",
    "non_goals", "authority_ref", "baseline_ref", "spec_ref", "applicability_scope",
)
TIMING_FIELDS = ("first_slice_due", "candidate_freeze", "latest_safe_release", "deadline")
REQUIREMENT_FIELDS = ("id", "clause", "requirement", "negative_case")
HARNESS_VERSION = "1.2"
HARNESS_VERSIONS = (HARNESS_VERSION, "2.0")
UI_IMPACTS = ("UI", "NO_UI")
HARNESS_CONTRACT_FIELDS = ("harness_version", "skill_pin_ref", "g1_independence", "g1_tailoring_reason")
BAC_FIELDS = (
    "priority", "applicable_gates", "hard_gate", "role", "data_shape", "preconditions",
    "entry", "environment_mode", "author", "steps", "invariants", "allowed_evidence",
    "independent_assurer", "exclusion",
)
EVIDENCE_LEVELS = ("STATIC", "LOCAL", "CI", "SERVING", "LIVE")
EVIDENCE_MODES = ("FIXTURE", "SANDBOX", "LIVE")
BAC_GATES = ("G1", "G2", "G3", "G4")
SERVING_GATES = ("G3", "G4")


def digest(record):
    """Hash the frozen contract. Evidence, gate results and release results can evolve."""
    contract = {key: record.get(key) for key in (*RECORD_FIELDS, *TIMING_FIELDS, "route")}
    if "harness_version" in record:
        contract.update((key, record.get(key)) for key in HARNESS_CONTRACT_FIELDS)
    if "ui_impact" in record:
        contract["ui_impact"] = record["ui_impact"]
    v2 = record.get("harness_version") == "2.0"
    if v2:
        contract["scope_revision"] = record.get("scope_revision")
        contract["authority_expires_at"] = record.get("authority_expires_at")
    contract["requirements"] = [
        {key: requirement.get(key) for key in (*REQUIREMENT_FIELDS, *(BAC_FIELDS if v2 else ()))}
        for requirement in record["requirements"]
    ]
    content = json.dumps(contract, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def present(value):
    return isinstance(value, str) and bool(value.strip())


def git_oid(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", value))


def sha256_ref(value):
    return isinstance(value, str) and bool(re.fullmatch(r"sha256:[0-9a-f]{64}", value))


def timestamp(value):
    if not present(value):
        return None
    try:
        dt = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
        return dt if dt.utcoffset() is not None else None
    except ValueError:
        return None


def unexpired(value):
    expires_at = timestamp(value)
    return expires_at is not None and expires_at > datetime.now(timezone.utc)


def review_due(stage, independence, receipt):
    # Optional G1 review may be absent. An actual review still applies.
    verdict = receipt.get("independent_review_verdict")
    return (stage != "G1" or independence == "REQUIRED"
            or verdict not in (None, "", "NOT_VERIFIED", "NOT_RUN"))


def bac_contract_errors(record, requirements):
    """Validate frozen BAC shape. Results are checked separately at each applicable gate."""
    errors = []

    def need(ok, message):
        if not ok:
            errors.append(message)

    need(present(record.get("scope_revision")), "missing scope_revision")
    need(record.get("ui_impact") in UI_IMPACTS, "UI impact classification required")
    for case in requirements:
        cid = case.get("id", "<missing id>")
        need(case.get("priority") in ("P00", "P0", "P1", "P2", "P3"), f"{cid}: invalid priority")
        gates = case.get("applicable_gates")
        need(isinstance(gates, list) and bool(gates) and len(gates) == len(set(map(str, gates)))
             and all(g in BAC_GATES for g in gates), f"{cid}: invalid applicable_gates")
        if not isinstance(gates, list):
            gates = []
        need(type(case.get("hard_gate")) is bool, f"{cid}: hard_gate required")
        for field in ("role", "data_shape", "entry", "environment_mode", "author", "independent_assurer"):
            need(present(case.get(field)), f"{cid}: missing {field}")
        need(present(case.get("independent_assurer")) and
             case.get("independent_assurer", "").strip().casefold() !=
             (record.get("owner", "").strip().casefold() if present(record.get("owner")) else "")
             and case.get("independent_assurer", "").strip().casefold() !=
             (case.get("author", "").strip().casefold() if present(case.get("author")) else ""),
             f"{cid}: independent assurer required")
        pre = case.get("preconditions")
        need(isinstance(pre, list) and bool(pre) and all(
            isinstance(p, dict) and present(p.get("id")) and present(p.get("description")) for p in pre
        ) and len({p.get("id") for p in pre if isinstance(p, dict) and present(p.get("id"))}) == len(pre),
             f"{cid}: invalid preconditions")
        steps = case.get("steps")
        need(isinstance(steps, list) and bool(steps) and all(
            isinstance(s, dict) and present(s.get("action")) and present(s.get("expected")) for s in steps
        ), f"{cid}: missing action/expected")
        invariants = case.get("invariants")
        need(isinstance(invariants, list) and bool(invariants) and all(present(x) for x in invariants),
             f"{cid}: invalid invariants")
        pairs = case.get("allowed_evidence")
        need(isinstance(pairs, list) and bool(pairs) and all(
            isinstance(p, dict) and p.get("gate") in (gates or [])
            and p.get("level") in EVIDENCE_LEVELS and p.get("mode") in EVIDENCE_MODES
            and (p.get("gate") not in SERVING_GATES or
                 (p.get("level") in ("SERVING", "LIVE") and p.get("mode") != "FIXTURE"))
            for p in pairs
        ) and all(any(p.get("gate") == g for p in pairs if isinstance(p, dict)) for g in (gates or [])),
             f"{cid}: invalid allowed_evidence gate/level/mode")
        mode = case.get("environment_mode")
        need(mode in EVIDENCE_MODES, f"{cid}: invalid terminal environment_mode")
        if gates and all(g in BAC_GATES for g in gates) and isinstance(pairs, list):
            last_gate = max(gates)
            need(all(p.get("mode") == mode for p in pairs if isinstance(p, dict) and p.get("gate") == last_gate),
                 f"{cid}: final evidence mode differs from the case outcome")
        excluded = case.get("exclusion")
        if excluded is not None:
            need(not case.get("hard_gate"), f"{cid}: hard gate cannot be excluded")
            need(isinstance(excluded, dict) and all(present(excluded.get(k)) for k in
                 ("scope", "reason", "authority_ref", "scope_revision"))
                 and excluded.get("scope_revision") == record.get("scope_revision")
                 and ("authority_expires_at" not in excluded or unexpired(excluded["authority_expires_at"])),
                 f"{cid}: exclusion requires frozen scope/reason/authority/revision")
    return errors


def bac_result_errors(record, requirements, target):
    errors = []
    results = record.get("bac_results")
    if not isinstance(results, dict):
        return ["BAC results required"]
    release = record.get("release") if isinstance(record.get("release"), dict) else {}
    refs = {
        "G1": (record.get("gates") or {}).get("G1", {}).get("slice_ref"),
        "G2": release.get("final_sha"),
        "G3": release.get("production_readback_ref"),
        "G4": release.get("production_readback_ref"),
    }
    for index in range(2, target + 1):
        stage = f"G{index}"
        if not any(stage in case["applicable_gates"] and case.get("exclusion") is None for case in requirements):
            errors.append(f"{stage}: no applicable business outcome to verify")
    for case in requirements:
        cid = case["id"]
        for gate in case["applicable_gates"]:
            if int(gate[1]) > target:
                continue
            result = results.get(gate, {}).get(cid) if isinstance(results.get(gate), dict) else None
            if not isinstance(result, dict):
                errors.append(f"{cid}/{gate}: missing BAC result")
                continue
            if result.get("scope_revision") != record.get("scope_revision"):
                errors.append(f"{cid}/{gate}: scope revision mismatch")
            if case.get("exclusion") is not None:
                if result.get("status") != "N/A":
                    errors.append(f"{cid}/{gate}: excluded case must be N/A")
                continue
            if result.get("status") != "PASS":
                errors.append(f"{cid}/{gate}: BAC case not PASS")
            if result.get("preconditions_met") is not True:
                errors.append(f"{cid}/{gate}: preconditions not met")
            pre = result.get("precondition_results")
            expected_pre = {p["id"] for p in case["preconditions"]}
            if not isinstance(pre, list) or len(pre) != len(expected_pre) or {
                p.get("id") for p in pre if isinstance(p, dict) and present(p.get("id"))
            } != expected_pre or any(not isinstance(p, dict) or p.get("met") is not True
                            or not present(p.get("observation")) or not present(p.get("evidence_ref"))
                            for p in pre):
                errors.append(f"{cid}/{gate}: actual preconditions incomplete")
            if result.get("complete") is not True:
                errors.append(f"{cid}/{gate}: incomplete execution")
            for field in ("executed_by", "data_ref"):
                if not present(result.get(field)):
                    errors.append(f"{cid}/{gate}: missing {field}")
            steps = result.get("steps")
            if not isinstance(steps, list) or len(steps) != len(case["steps"]) or any(
                not isinstance(s, dict) or not present(s.get("actual_action"))
                or not present(s.get("observation")) or s.get("expectation_met") is not True for s in steps
            ):
                errors.append(f"{cid}/{gate}: actual steps/expectations incomplete")
            evidence = result.get("evidence")
            allowed = {(p["gate"], p["level"], p["mode"]) for p in case["allowed_evidence"]}
            if not isinstance(evidence, list) or not evidence or not all(
                isinstance(e, dict) and isinstance(e.get("level"), str)
                and isinstance(e.get("mode"), str)
                and (gate, e.get("level"), e.get("mode")) in allowed
                and present(e.get("ref")) and e.get("version_ref") == refs[gate]
                and present(refs[gate]) and e.get("role") == case["role"]
                and present(e.get("environment"))
                and timestamp(e.get("observed_at")) is not None for e in evidence
            ):
                errors.append(f"{cid}/{gate}: evidence level/mode/version invalid")
            if review_due(gate, record["g1_independence"], result):
                reviewed = timestamp(result.get("independent_review_at"))
                if (result.get("independent_review_by") != case["independent_assurer"]
                        or result.get("independent_review_verdict") != "PASS" or reviewed is None
                        or not present(result.get("independent_review_ref"))
                        or result.get("independent_reviewed_version_ref") != refs[gate]):
                    errors.append(f"{cid}/{gate}: independent review invalid")
                elif isinstance(evidence, list):
                    for item in evidence:
                        observed = timestamp(item.get("observed_at")) if isinstance(item, dict) else None
                        if observed is not None and observed > reviewed:
                            errors.append(f"{cid}/{gate}: review predates its evidence")
                            break
            if gate == "G2" and not (
                result.get("combined_sha") == release.get("final_sha")
                and result.get("combined_tree") == release.get("final_tree")
                and result.get("combined_context_digest") == release.get("candidate_context_digest")
            ):
                errors.append(f"{cid}/{gate}: combined candidate mismatch")
            if gate in SERVING_GATES and result.get("serving_readback_ref") != refs[gate]:
                errors.append(f"{cid}/{gate}: serving readback mismatch")
            if gate == "G4":
                receipt_ref = result.get("receipt_ref")
                if not present(receipt_ref) or (present(refs[gate]) and receipt_ref.strip() == refs[gate].strip()):
                    errors.append(f"{cid}/{gate}: distinct business receipt_ref required")
    return errors


def validate(record, target, frozen, expected_harness=None, expected_ui_impact=None):
    errors = []

    def need(condition, message):
        if not condition:
            errors.append(message)

    if not isinstance(record, dict) or target not in range(5):
        return ["invalid record or gate"]

    for key in RECORD_FIELDS:
        need(present(record.get(key)), "missing " + key)
    if present(record.get("owner")) and present(record.get("assurer")):
        need(
            record["owner"].strip().casefold() != record["assurer"].strip().casefold(),
            "independent assurer required",
        )
    need(record.get("route") == "production_delivery", "checker supports production_delivery only")

    if "harness_version" in record or expected_harness is not None:
        wanted = expected_harness or HARNESS_VERSION
        need(record.get("harness_version") in HARNESS_VERSIONS
             and (expected_harness is None or record.get("harness_version") == expected_harness),
             f"Harness {wanted} record required")
    harness = record.get("harness_version") in HARNESS_VERSIONS
    v2 = record.get("harness_version") == "2.0"
    if harness:
        for key in ("skill_pin_ref", "claim_ref", "dependency_preflight_ref"):
            need(present(record.get(key)), "missing " + key)
        independence = record.get("g1_independence")
        need(independence in ("REQUIRED", "RISK_TAILORED"), "missing G1 independence policy")
        if independence == "RISK_TAILORED":
            need(present(record.get("g1_tailoring_reason")), "missing G1 risk tailoring reason")

    ui_impact = record.get("ui_impact")
    if "ui_impact" in record or expected_ui_impact is not None:
        need(ui_impact in UI_IMPACTS, "UI impact classification required")
        need(expected_ui_impact is None or ui_impact == expected_ui_impact,
             "UI impact differs from the required classification")
        need(harness, "UI impact classification requires a supported Harness")
    requirements = record.get("requirements")
    if not isinstance(requirements, list) or not requirements or any(
        not isinstance(requirement, dict) for requirement in requirements
    ):
        return errors + ["requirements required and must contain objects"]
    ids = []
    for requirement in requirements:
        identifier = requirement.get("id")
        if present(identifier):
            ids.append(identifier.strip())
        for key in REQUIREMENT_FIELDS:
            need(present(requirement.get(key)), f"{identifier}: missing or invalid {key}")
    need(len(set(ids)) == len(requirements), "unique requirement IDs required")
    if v2:
        errors.extend(bac_contract_errors(record, requirements))
        if record.get("authority_expires_at") is not None:
            need(unexpired(record.get("authority_expires_at")), "mission authority expired or invalid")
    has_g4 = v2 and any(
        case.get("exclusion") is None and isinstance(case.get("applicable_gates"), list)
        and "G4" in case["applicable_gates"] for case in requirements
    )
    if target == 4:
        need(has_g4, "G4 requires a Harness 2.0 contract with an applicable business case")
    elif (ui_impact == "UI" or v2) and record.get("status") in ("DONE", "DELIVERED"):
        target = 4 if has_g4 else 3
    need(
        digest(record) == frozen and record.get("contract_sha256") == frozen,
        "frozen contract digest mismatch",
    )

    try:
        times = [datetime.fromisoformat(record[key]) for key in TIMING_FIELDS]
        need(
            all(value.utcoffset() is not None for value in times) and times == sorted(times),
            "invalid deadline ordering/timezone",
        )
    except (KeyError, ValueError, TypeError):
        errors.append("invalid deadlines")

    gates = record.get("gates")
    if not isinstance(gates, dict):
        return errors + ["invalid gates"]
    for index in range(target + 1):
        name = f"G{index}"
        gate = gates.get(name)
        need(
            isinstance(gate, dict) and gate.get("verdict") == "PASS" and present(gate.get("evidence_ref")),
            f"{name} missing PASS/evidence",
        )

    if harness and target >= 1 and isinstance(gates.get("G1"), dict):
        slice_gate = gates["G1"]
        slice_ref = slice_gate.get("slice_ref")
        need(git_oid(slice_ref) or sha256_ref(slice_ref), "missing exact G1 slice identity")
        need(present(slice_gate.get("developer_check_ref")), "missing G1 developer self-test")
        if independence == "REQUIRED" or (v2 and review_due("G1", independence, slice_gate)):
            need(
                slice_gate.get("independent_review_by") == record.get("assurer")
                and slice_gate.get("independent_review_verdict") == "PASS"
                and slice_gate.get("independent_reviewed_slice_ref") == slice_ref
                and present(slice_gate.get("independent_review_ref")),
                "missing independent G1 PASS for this slice",
            )

    if v2 and target >= 1 and not errors:
        errors.extend(bac_result_errors(record, requirements, target))

    if target < 2:
        return errors

    if not v2:
        for requirement in requirements:
            need(
                requirement.get("verdict") == "PASS" and present(requirement.get("evidence_ref")),
                f'{requirement.get("id")}: no PASS/evidence',
            )
    release = record.get("release")
    if not isinstance(release, dict):
        return errors + ["invalid release"]
    sha = release.get("final_sha")
    need(
        git_oid(sha)
        and release.get("ci_sha") == sha and release.get("ci_result") == "PASS"
        and present(release.get("ci_ref")),
        "final SHA CI mismatch/missing",
    )
    need(
        release.get("candidate_review_by") == record.get("assurer")
        and present(release.get("candidate_review_ref")),
        "independent candidate review missing",
    )
    if harness:
        tree = release.get("final_tree")
        context = release.get("candidate_context_digest")
        need(
            git_oid(release.get("base_sha")) and git_oid(tree)
            and sha256_ref(context) and present(release.get("integration_evidence_ref"))
            and present(release.get("combined_self_test_ref")),
            "missing combined candidate base/tree/context/impact or developer evidence",
        )
        need(
            release.get("candidate_review_verdict") == "PASS"
            and release.get("candidate_reviewed_sha") == sha
            and release.get("candidate_reviewed_tree") == tree
            and release.get("candidate_reviewed_context_digest") == context,
            "independent review does not match the final combined candidate",
        )
    need(present(release.get("rollback_ref")), "rollback missing")
    if target >= 3:
        need(
            all(present(release.get(key)) for key in (
                "merge_artifact_ref", "deployment_mapping_ref", "production_readback_ref",
            )),
            "deployment identity evidence missing",
        )
        need(
            release.get("production_review_by") == record.get("assurer")
            and present(release.get("production_review_ref")),
            "independent production review missing",
        )
    if v2 and ui_impact == "NO_UI":
        for stage, ref in (("G2", sha), ("G3", release.get("production_readback_ref"))):
            gate = gates.get(stage)
            axes = gate.get("ui_acceptance") if isinstance(gate, dict) else None
            if int(stage[1]) <= target and isinstance(axes, dict) and present(ref):
                for axis, review in axes.items():
                    if (isinstance(review, dict) and review.get("target_ref") == ref
                            and review.get("verdict") in ("FAIL", "BLOCKED")):
                        errors.append(f"{stage}: unresolved {axis} review on the target")
    if ui_impact == "UI":
        ui_targets = [("G2", sha)]
        if target >= 3:
            ui_targets.append(("G3", release.get("production_readback_ref")))
        for gate_name, target_ref in ui_targets:
            gate = gates.get(gate_name)
            acceptance = gate.get("ui_acceptance") if isinstance(gate, dict) else None
            for axis in ("functional", "experience"):
                receipt = acceptance.get(axis) if isinstance(acceptance, dict) else None
                need(
                    isinstance(receipt, dict) and receipt.get("verdict") == "PASS"
                    and present(receipt.get("evidence_ref")) and present(target_ref)
                    and receipt.get("target_ref") == target_ref,
                    f"{gate_name} UI {axis} requires PASS evidence for the exact target",
                )
    return errors


def strict_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("ambiguous duplicate key")
        obj[key] = value
    return obj


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("--gate", choices=("G0", *BAC_GATES), default="G0")
    parser.add_argument("--frozen-digest", help="Trusted digest from the approved record")
    parser.add_argument("--harness-version", choices=HARNESS_VERSIONS,
                        help="Require a new Harness record instead of accepting the legacy format")
    parser.add_argument("--ui-impact", choices=UI_IMPACTS,
                        help="Require the approved UI impact classification for a newly pinned record")
    parser.add_argument("--print-contract-digest", action="store_true", help="Print the digest for independent review")
    args = parser.parse_args()
    if args.print_contract_digest == bool(args.frozen_digest):
        parser.error("provide either --frozen-digest or --print-contract-digest")
    try:
        record = json.loads(args.record.read_text(encoding="utf-8"), object_pairs_hook=strict_object)
        if args.print_contract_digest:
            print(digest(record))
            return 0
        errors = validate(record, int(args.gate[1]), args.frozen_digest,
                          args.harness_version, args.ui_impact)
    except (ValueError, TypeError, AttributeError, OSError, KeyError):
        errors = ["invalid record format or unreadable file"]
    print(json.dumps({
        "structural_verdict": "FAIL" if errors else "PASS",
        "errors": errors,
        "limitation": "Does not authenticate evidence, approval, identity, CI or product quality",
    }, ensure_ascii=False))
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
