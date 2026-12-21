"""Obligation admission and projection under the existing Mission lock."""

from datetime import datetime, timezone
from pathlib import Path
import os
import re

from room import decode, require
import session


METHODS = {
    'CONTROLLED_COMPARISON': 'INDEPENDENT_RERUN',
    'STATE_INVARIANT': 'INDEPENDENT_RERUN',
    'BUSINESS_JOURNEY': 'INDEPENDENT_RERUN',
    'CROSS_SURFACE': 'INDEPENDENT_RERUN',
    'SINGLE_EXECUTION': 'INDEPENDENT_READBACK',
    'INDEPENDENT_READBACK': 'INDEPENDENT_READBACK',
    'SEMANTIC_REVIEW': 'SEMANTIC_REVIEW',
}
OBSERVATION = b'POOCHON_OBSERVATION '
READBACK = b'POOCHON_READBACK '


def _load(value):
    if isinstance(value, dict):
        return decode(session.wire(value), 65536)
    return decode(session.read(Path(value)), 65536)


def _text(value, minimum=1, maximum=1500):
    return isinstance(value, str) and minimum <= len(value.strip()) <= maximum and len(value) <= maximum


def _id(value):
    return isinstance(value, str) and re.fullmatch('[a-z][a-z0-9_]{1,63}', value) is not None


def _instant(value):
    point = datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(point.tzinfo is not None and point.utcoffset() == timezone.utc.utcoffset(None))
    return point


def _primitive(value):
    return type(value) is bool or type(value) is int and abs(value) < 2**53 or _text(value, maximum=500)


def _fields(values, predicate):
    return (type(values) is dict and 1 <= len(values) <= 12
            and all(_id(key) and predicate(value) for key, value in values.items()))


def _checked(ref, maximum=16 * 1024 * 1024):
    path = Path(ref['path'])
    require(path.resolve(strict=True) == path)
    data = session.read(path, maximum)
    require(session.sha256(data).hexdigest() == ref['sha256'])
    return data


def _freeze(value, target, request, design, reviewer, operator, current, now):
    freeze = _load(value)
    keys = {'v', 'target', 'request', 'design', 'obligation', 'source', 'script', 'oracle'}
    require(keys <= freeze.keys() <= keys | {'requiredObligations', 'sourceArtifact', 'steps'})
    require(freeze['target'] == target and freeze['request'] == request and freeze['design'] == design)

    obligation = freeze['obligation']
    require(set(obligation) == {'id', 'revision', 'sourceRefs', 'objective', 'risk', 'scope',
                                'applicability', 'prerequisites', 'dependencies', 'required',
                                'method', 'evidencePolicy'})
    require(_id(obligation['id']) and type(obligation['revision']) is int and obligation['revision'] > 0
            and type(obligation['required']) is bool
            and all(_text(obligation[key], 4) for key in ('objective', 'risk', 'scope')))
    refs = obligation['sourceRefs']
    require(isinstance(refs, list) and 1 <= len(refs) <= 16 and all(_text(ref, maximum=500) for ref in refs)
            and len(set(refs)) == len(refs))
    applies = obligation['applicability']
    require(set(applies) == {'status', 'reason'} and _text(applies['reason'], 4)
            and applies['status'] in ('APPLICABLE', 'NOT_APPLICABLE', 'UNKNOWN'))
    prerequisites = obligation['prerequisites']
    require(type(prerequisites) is list and len(prerequisites) <= 16 and all(
        set(pre) == {'name', 'status', 'reason'} and _text(pre['name'], maximum=180)
        and _text(pre['reason'], 4) and pre['status'] in ('MET', 'BLOCKED', 'UNKNOWN') for pre in prerequisites))
    dependencies = obligation['dependencies']
    require(type(dependencies) is list and len(dependencies) <= 16 and all(
        set(dep) == {'id', 'kind'} and _id(dep['id']) and dep['kind'] in ('BUSINESS', 'EVIDENCE', 'ORDER')
        for dep in dependencies))
    require(len({dep['id'] for dep in dependencies}) == len(dependencies))

    policy = obligation['evidencePolicy']
    require(set(policy) == {'environment', 'evidence', 'maxAgeSeconds'}
            and policy['evidence'] == METHODS[obligation['method']]
            and policy['environment'] in ('ISOLATED', 'PRODUCTION')
            and type(policy['maxAgeSeconds']) is int and 1 <= policy['maxAgeSeconds'] <= 86400)
    source = freeze['source']
    require(set(source) == {'file', 'sha256', 'answer'} and _text(source['answer'], 12, 2000)
            and not Path(source['file']).is_absolute()
            and re.fullmatch('[0-9a-f]{64}', source['sha256']) is not None
            and current(source=source, clean=True) == target)

    evidence = policy['evidence']
    oracle = freeze['oracle']
    artifact = None
    if evidence == 'INDEPENDENT_RERUN':
        boolean = lambda value: type(value) is bool
        require(set(oracle) == {'control', 'variant'} and _fields(oracle['control'], boolean)
                and _fields(oracle['variant'], boolean) and oracle['control'].keys() == oracle['variant'].keys())
    elif evidence == 'INDEPENDENT_READBACK':
        require(set(oracle) == {'values'} and _fields(oracle['values'], _primitive))
    else:
        require(set(oracle) == {'claims'} and _fields(oracle['claims'], lambda value: type(value) is bool))
        artifact = session.snapshot(freeze['sourceArtifact'])
        require(artifact['sha256'] == source['sha256'])
    require(('sourceArtifact' in freeze) == (artifact is not None))

    scope = freeze.get('requiredObligations')
    if scope is not None:
        require(type(scope) is list and 1 <= len(scope) <= 64 and all(_id(key) for key in scope)
                and len(set(scope)) == len(scope) and ((obligation['id'] in scope) == obligation['required']))
        scope = sorted(scope)
    steps = freeze.get('steps', [])
    require(type(steps) is list and len(steps) <= 16 and all(_text(step, 4, 500) for step in steps))
    plan = dict(obligation=obligation, oracle=oracle, requiredObligations=scope, steps=steps)
    anchor = dict(v=1, request=request, design=design, target=target, reviewer=reviewer, operator=operator,
                  source=source, script=session.snapshot(freeze['script']), planDigest=session.digest(plan),
                  nonce=os.urandom(16).hex(), frozenAt=now.isoformat())
    if artifact:
        anchor['sourceArtifact'] = artifact
    return dict(anchor=anchor, plan=plan, proofs=[])


def _graph(selected):
    visited, stack, order = set(), set(), []

    def visit(key):
        if key in visited:
            return
        if key in stack or key not in selected:
            raise ValueError('OBLIGATION_DEPENDENCY_INVALID')
        stack.add(key)
        for dep in selected[key]['plan']['obligation']['dependencies']:
            visit(dep['id'])
        stack.remove(key)
        visited.add(key)
        order.append(key)

    for key in selected:
        visit(key)
    return order


def _artifact_keys(refs):
    return {ref[key] for ref in refs for key in ('path', 'sha256')}


def _proof_refs(proof):
    return [proof[key] for key in ('raw', 'readback', 'replay', 'observations') if key in proof] + list(
        proof.get('runs', {}).values())


def _legacy_keys(state):
    used = set()
    for row in [*state['runs'], *state.get('coverageExtensions', [])]:
        used.update(_artifact_keys(_proof_refs(row.get('proof', {}))))
        failure = row.get('failure', {})
        for role in ('receipt', 'stdout', 'stderr'):
            if role in failure:
                used.update(failure[role][key] for key in ('path', 'sha256', 'original'))
    return used


def _roles(anchor, proof, readback_kind):
    receipts = {key: decode(_checked(ref, 65536), 65536) for key, ref in proof['runs'].items()}
    primary, expert = receipts['primary'], receipts['readback']
    require(primary['actor'] == anchor['operator'] and expert['actor'] == anchor['reviewer']
            and primary['actor'] != expert['actor'] and primary['kind'] == 'EXECUTE' and expert['kind'] == readback_kind
            and primary['environment'] == expert['environment'] == 'ISOLATED'
            and _text(primary['context'], 4, 180) and _text(expert['context'], 4, 180)
            and primary['context'].strip() != expert['context'].strip()
            and _text(primary['objectRef'], 3, 180) and primary['objectRef'] == expert['objectRef'])
    for receipt in receipts.values():
        require(all(_instant(receipt[key]) for key in ('startedAt', 'finishedAt')))
    return primary['objectRef'], _instant(expert['finishedAt'])


def _record(raw, marker, anchor, obj):
    lines = raw.splitlines()
    records = [decode(line[len(marker):], 8192) for line in lines if line.startswith(marker)]
    other = READBACK if marker == OBSERVATION else OBSERVATION
    require(len(records) == 1 and not any(line.startswith(other) for line in lines)
            and len(b'\n'.join(line for line in lines if not line.startswith(marker)).strip()) >= 8)
    record = records[0]
    require(set(record) == {'v', 'challenge', 'objectRef', 'values'}
            and record['challenge'] == session.digest(anchor) and record['objectRef'] == obj)
    return record['values']


def _rows(expected, actual):
    return [dict(name=key, expected=value, actual=actual[key],
                 status='PASS' if type(value) is type(actual[key]) and value == actual[key] else 'FAIL')
            for key, value in sorted(expected.items())]


def _observed(row, proof, target, current):
    anchor, plan = row['anchor'], row['plan']
    policy = plan['obligation']['evidencePolicy']
    if policy['environment'] != 'ISOLATED':
        raise ValueError('OBLIGATION_PRODUCTION_UNADMITTED')
    require(current(source=anchor['source'], clean=True) == target)
    _checked(anchor['script'])
    refs = [anchor['script'], *_proof_refs(proof)]
    require(len(_artifact_keys(refs)) == 2 * len(refs))
    kind = policy['evidence']
    obj, observed_at = _roles(anchor, proof, kind)
    require(0 <= (_instant(proof['checkedAt']) - _instant(anchor['frozenAt'])).total_seconds()
            <= policy['maxAgeSeconds'])
    if kind == 'INDEPENDENT_RERUN':
        checks, decision, _ = session.coverage_comparison(dict(anchor=anchor, design=plan), proof)
        return checks, decision, observed_at

    receipts = session.coverage_runs({key: ref['path'] for key, ref in proof['runs'].items()},
                                     anchor, proof['raw'], proof['readback'], proof['execution'], proof['checkedAt'])
    require(receipts == proof['runs'])
    raw, independent = _checked(proof['raw']), _checked(proof['readback'])
    if kind == 'INDEPENDENT_READBACK':
        before = _record(raw, OBSERVATION, anchor, obj)
        after = _record(independent, READBACK, anchor, obj)
        expected = plan['oracle']['values']
        require(_fields(before, _primitive) and _fields(after, _primitive) and before.keys() == expected.keys())
        if session.wire(before) != session.wire(after):
            raise ValueError('OBLIGATION_READBACK_CONFLICT')
        checks = _rows(expected, after)
    else:
        document = decode(independent, 65536)
        require(set(document) == {'v', 'challenge', 'objectRef', 'claims'}
                and document['challenge'] == session.digest(anchor) and document['objectRef'] == obj)
        expected, claims = plan['oracle']['claims'], document['claims']
        require(claims.keys() == expected.keys() and len(raw.strip()) >= 16)
        source = _checked(anchor['sourceArtifact'])
        for item in claims.values():
            require(set(item) == {'supported', 'outputQuote', 'sourceQuote', 'counterevidence', 'reason'}
                    and type(item['supported']) is bool and _text(item['reason'], 12)
                    and _text(item['counterevidence'], 12) and _text(item['outputQuote'], 8, 500)
                    and _text(item['sourceQuote'], 8, 500)
                    and item['outputQuote'].encode() in raw and item['sourceQuote'].encode() in source)
        checks = _rows(expected, {key: item['supported'] for key, item in claims.items()})
        for item in checks:
            item['review'] = claims[item['name']]['reason']
    decision = 'PASS' if all(item['status'] == 'PASS' for item in checks) else 'FAIL'
    return checks, decision, observed_at


def _admit(row, value, target, current, now):
    require(set(value) == {'v', 'challenge', 'proof'})
    receipt = value['proof']
    policy = row['plan']['obligation']['evidencePolicy']
    paired = policy['evidence'] == 'INDEPENDENT_RERUN'
    require(set(receipt) == {'raw', 'execution', 'runs', 'review', 'gaps'}
            | ({'observations'} if paired else {'readback'}))
    require(all(_text(receipt[key], 10) for key in ('review', 'gaps')))
    proof = dict(raw=session.snapshot(receipt['raw']), execution=receipt['execution'],
                 runs={key: session.snapshot(path) for key, path in receipt['runs'].items()},
                 review=receipt['review'], gaps=receipt['gaps'], checkedAt=now.isoformat())
    if paired:
        proof.update(observations=session.snapshot(receipt['observations']),
                     replay=session.snapshot(receipt['execution']['replay']))
    else:
        require(set(proof['execution']) == {'command', 'startedAt', 'finishedAt', 'exitCode'})
        proof['readback'] = session.snapshot(receipt['readback'])
    _, decision, observed_at = _observed(row, proof, target, current)
    pin = session.digest([row['anchor'], proof, decision])
    return dict(proof=proof, pin=pin, decision=decision, observedAt=observed_at.isoformat(),
                receipt=session.digest(value))


def _row_view(row, target, current, now):
    anchor, plan = row['anchor'], row['plan']
    checked = []
    for receipt in row['proofs']:
        proof, decision = receipt['proof'], receipt['decision']
        require(receipt['pin'] == session.digest([anchor, proof, decision]))
        item = dict(pin=receipt['pin'], frozenAt=anchor['frozenAt'],
                    checkedAt=proof['checkedAt'], observedAt=receipt['observedAt'],
                    decision=decision, evidenceState='HISTORICAL', reviewer=anchor['reviewer'],
                    evidence=_proof_refs(proof), restrictions=proof['gaps'], review=proof['review'])
        if anchor['target'] == target:
            try:
                checks, measured, observed_at = _observed(row, proof, target, current)
                require(measured == decision and observed_at.isoformat() == receipt['observedAt'])
            except (KeyError, TypeError, ValueError, OSError, RuntimeError):
                item['evidenceState'] = 'INVALIDATED'
            else:
                age = (now - observed_at).total_seconds()
                fresh = 0 <= age <= plan['obligation']['evidencePolicy']['maxAgeSeconds']
                item.update(evidenceState='ADMITTED' if fresh else 'EXPIRED', checks=checks)
        checked.append(item)
    return dict(plan['obligation'], oracle=plan['oracle'], steps=plan['steps'],
                challenge=session.digest(anchor), target=anchor['target'],
                design=anchor['design'], reviewer=anchor['reviewer'], frozenAt=anchor['frozenAt'],
                planDigest=anchor['planDigest'], script=anchor['script'], source=anchor['source'], receipts=checked)


def _project(rows, target, current, now, action=None):
    latest = {}
    history, selected = [], {}
    for row in rows:
        view = _row_view(row, target, current, now)
        if view['target'] != target:
            history.append(view)
            continue
        latest.setdefault(view['id'], []).append(view)
        selected[view['id']] = row

    states = {}
    for key in _graph(selected):
        versions = latest[key]
        view = dict(versions[-1])
        eligible = [receipt for version in versions if version['revision'] == view['revision']
                    for receipt in version['receipts']]
        all_receipts = [receipt for version in versions for receipt in version['receipts']]
        accepted = [receipt for receipt in eligible if receipt['evidenceState'] == 'ADMITTED']
        failures = [receipt for receipt in all_receipts if receipt['decision'] == 'FAIL']
        broken = [item for item in view['prerequisites'] if item['status'] != 'MET']
        waiting = [dep for dep in view['dependencies'] if not (
            states[dep['id']]['status'] == 'PASS' or dep['kind'] == 'ORDER'
            and states[dep['id']]['status'] in ('FAIL', 'NOT_APPLICABLE'))]
        status, reason = 'NOT_VERIFIED', 'AWAITING_EVIDENCE'
        if failures:
            valid = any(item['evidenceState'] in ('ADMITTED', 'EXPIRED') for item in failures)
            status = 'FAIL' if valid else 'NOT_VERIFIED'
            reason = 'CONFLICT' if valid and any(item['decision'] == 'PASS' for item in accepted) else (
                'ADMITTED_FAILURE' if valid else 'UNRESOLVED_HISTORICAL_FAILURE')
        elif view['applicability']['status'] == 'NOT_APPLICABLE':
            status, reason = 'NOT_APPLICABLE', view['applicability']['reason']
        elif view['applicability']['status'] == 'UNKNOWN':
            reason = 'APPLICABILITY_UNKNOWN'
        elif view['evidencePolicy']['environment'] == 'PRODUCTION':
            status, reason = 'BLOCKED', 'PRODUCTION_AUTHORITY_UNVERIFIED'
        elif broken:
            status, reason = 'BLOCKED', 'PREREQUISITES_OPEN'
        elif waiting:
            status, reason = 'BLOCKED', 'DEPENDENCIES_OPEN'
        elif accepted:
            status, reason = 'PASS', 'ADMITTED_EVIDENCE'
        elif eligible:
            reason = 'EVIDENCE_INVALIDATED' if any(
                item['evidenceState'] == 'INVALIDATED' for item in eligible) else 'EVIDENCE_EXPIRED'
        view.update(status=status, reason=reason, blockedBy=[dep['id'] for dep in waiting],
                    receipts=all_receipts, admittedCount=len(accepted))
        states[key] = view
        history.extend(versions[:-1])

    scope = {tuple(row['plan']['requiredObligations']) for row in selected.values()
             if row['plan']['requiredObligations'] is not None}
    require(len(scope) <= 1)
    required = {view['id'] for view in states.values() if view['required']}
    scope_complete = bool(scope) and set(next(iter(scope))) == required
    verified = any(view['status'] == 'PASS' for view in states.values())
    verdict = 'PARTIAL' if verified else 'NOT_VERIFIED'
    if any(view['status'] == 'FAIL' for view in states.values()):
        verdict = 'FAIL'
    elif (scope_complete and any(states[key]['status'] == 'PASS' for key in required)
          and all(states[key]['status'] in ('PASS', 'NOT_APPLICABLE') for key in required)
          and not any(view['reason'] == 'UNRESOLVED_HISTORICAL_FAILURE' for view in states.values())):
        verdict = 'PASS'
    out = dict(candidate=target, verdict=verdict, obligations=list(states.values()), history=history,
               declaredRequired=list(next(iter(scope))) if scope else None,
               openScope=not scope_complete, admittedCount=sum(bool(row['admittedCount']) for row in states.values()))
    if action:
        out['action'] = action
    return out


def project(state, target, request, design, reviewer, current, *, operator, freeze=None, verify=None):
    """Validate before changing the in-memory document; the caller owns the Mission lock and save."""
    require(not (freeze and verify))
    rows = state.get('businessObligations', [])
    now = session.datetime.now(timezone.utc)
    require(len(rows) <= 64)
    challenges = set()
    for row in rows:
        anchor = row['anchor']
        require(anchor['request'] == request and anchor['operator'] == operator
                and anchor['planDigest'] == session.digest(row['plan']))
        challenge = session.digest(anchor)
        require(challenge not in challenges)
        challenges.add(challenge)
    if freeze is None and verify is None:
        return _project(rows, target, current, now), False

    require(operator != reviewer and current(clean=True) == target)
    action, changed = {}, False
    if freeze is not None:
        pending = _freeze(freeze, target, request, design, reviewer, operator, current, now)
        identity = pending['plan']['obligation']['id']
        revision = pending['plan']['obligation']['revision']
        matches = [row for row in rows if row['plan']['obligation']['id'] == identity]
        prior = matches[-1] if matches else None
        previous_revision = prior['plan']['obligation']['revision'] if prior else 0
        if revision == previous_revision and prior is not None:
            require(prior['plan'] == pending['plan'])
            previous, following = prior['anchor'], pending['anchor']
            if previous['target'] == target:
                require(previous['design'] == design and previous['source'] == following['source']
                        and previous['script']['sha256'] == following['script']['sha256']
                        and previous.get('sourceArtifact', {}).get('sha256') ==
                        following.get('sourceArtifact', {}).get('sha256'))
                age = (now - _instant(previous['frozenAt'])).total_seconds()
                if previous['reviewer'] == reviewer and age <= pending['plan']['obligation']['evidencePolicy']['maxAgeSeconds']:
                    require(previous['script'] == following['script']
                            and previous.get('sourceArtifact') == following.get('sourceArtifact'))
                    pending = prior
                else:
                    changed = True
            else:
                changed = True
        else:
            require(revision == previous_revision + 1)
            changed = True
        if changed:
            rows = [*rows, pending]
            require(len(rows) <= 64)
        action = dict(status='FROZEN' if changed else 'UNCHANGED', id=identity, revision=revision,
                      challenge=session.digest(pending['anchor']))
    else:
        value = _load(verify)
        require(set(value) == {'v', 'challenge', 'proof'})
        selected, = [row for row in rows if session.digest(row['anchor']) == value['challenge']]
        anchor, obligation = selected['anchor'], selected['plan']['obligation']
        require(anchor['target'] == target and anchor['reviewer'] == reviewer and anchor['design'] == design)
        identity = obligation['id']
        latest = next(row for row in reversed(rows) if row['anchor']['target'] == target
                      and row['plan']['obligation']['id'] == identity)
        require(selected is latest and obligation['applicability']['status'] == 'APPLICABLE')
        before = _project(rows, target, current, now)
        entry = next(row for row in before['obligations'] if row['id'] == identity)
        require(not entry['blockedBy'] and all(pre['status'] == 'MET' for pre in obligation['prerequisites']))
        if obligation['evidencePolicy']['environment'] != 'ISOLATED':
            raise ValueError('OBLIGATION_PRODUCTION_UNADMITTED')
        existing = next((proof for proof in selected['proofs'] if proof['receipt'] == session.digest(value)), None)
        if existing:
            require(any(receipt['pin'] == existing['pin'] and receipt['evidenceState'] in ('ADMITTED', 'EXPIRED')
                        for receipt in entry['receipts']))
            admission = existing
        else:
            if obligation['method'] == 'SINGLE_EXECUTION':
                require(not any(row['proofs'] for row in rows if row['anchor']['target'] == target
                                and row['plan']['obligation']['id'] == identity))
            admission = _admit(selected, value, target, current, now)
            used = _legacy_keys(state)
            for row in rows:
                for recorded in row['proofs']:
                    used.update(_artifact_keys(_proof_refs(recorded['proof'])))
            if used.intersection(_artifact_keys(_proof_refs(admission['proof']))):
                raise ValueError('OBLIGATION_ARTIFACT_ALREADY_USED')
            updated = dict(selected, proofs=[*selected['proofs'], admission])
            rows = [updated if row is selected else row for row in rows]
            changed = True
        action = dict(status='ADMITTED' if changed else 'UNCHANGED', id=identity, revision=obligation['revision'],
                      challenge=value['challenge'], pin=admission['pin'], decision=admission['decision'])

    result = _project(rows, target, current, now, action)
    if changed:
        state['businessObligations'] = rows
    return result, changed
