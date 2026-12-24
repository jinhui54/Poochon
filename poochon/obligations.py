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
SCOPE_STATUSES = {'REQUIRED', 'OPTIONAL', 'DEFERRED', 'NOT_APPLICABLE'}
CASE_TYPES = {'FUNCTION', 'INTEGRATION', 'API', 'E2E', 'SEMANTIC', 'VISUAL', 'PERSISTENCE'}
PROFESSIONAL_TYPES = CASE_TYPES | {'UNIT', 'DATA', 'PERFORMANCE'}
PRIORITIES = {'P00', 'P0', 'P1', 'P2'}
ENVIRONMENTS = ('ISOLATED', 'PRODUCTION')
# Classification informs triage only. Only a witnessed finding confirms a defect.
FAILURE_KINDS = ('SUSPECTED_PRODUCT_DEFECT', 'TEST_DESIGN_ERROR', 'TEST_IMPLEMENTATION_ERROR',
                 'TEST_MEASUREMENT_ERROR', 'ENVIRONMENT_ERROR', 'EVIDENCE_INSUFFICIENCY',
                 'EVIDENCE_CONFLICT', 'REQUIREMENT_OR_ORACLE_CHANGE', 'UNCLASSIFIED')


def _load(value):
    if isinstance(value, dict):
        return decode(session.wire(value), 65536)
    return decode(session.read(Path(value)), 65536)


def _text(value, minimum=1, maximum=1500):
    return isinstance(value, str) and minimum <= len(value.strip()) <= maximum and len(value) <= maximum


def _id(value):
    return isinstance(value, str) and re.fullmatch('[a-z][a-z0-9_]{1,63}', value) is not None


def _refs(values):
    return (type(values) is list and 1 <= len(values) <= 16
            and all(_text(value, maximum=500) for value in values) and len(set(values)) == len(values))


def _digest(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def _prerequisites(values):
    return type(values) is list and len(values) <= 16 and all(
        type(pre) is dict and set(pre) == {'name', 'status', 'reason'} and _text(pre['name'], maximum=180)
        and _text(pre['reason'], 4) and pre['status'] in ('MET', 'BLOCKED', 'UNKNOWN') for pre in values)


def _dependencies(values):
    return (type(values) is list and len(values) <= 16 and all(
        type(dep) is dict and set(dep) == {'id', 'kind'} and _id(dep['id'])
        and dep['kind'] in ('BUSINESS', 'EVIDENCE', 'ORDER') for dep in values)
        and len({dep['id'] for dep in values}) == len(values))


def _steps(values):
    return type(values) is list and len(values) <= 16 and all(_text(step, 4, 500) for step in values)


def _instant(value):
    point = datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(point.tzinfo is not None and point.utcoffset() == timezone.utc.utcoffset(None))
    return point


def _same_contract(left, right):
    # Frozen JSON is type-sensitive, including nested values (true != 1, false != 0).
    return session.wire(left) == session.wire(right)


def _primitive(value):
    return type(value) is bool or type(value) is int and abs(value) < 2**53 or _text(value, maximum=500)


def _fields(values, predicate):
    return (type(values) is dict and 1 <= len(values) <= 12
            and all(_id(key) and predicate(value) for key, value in values.items()))


def _review_keys(value, label, required, optional=()):
    """Name only fields defined here. Unknown input keys and values stay private."""
    if type(value) is not dict:
        raise session.ReviewInputError(label + ' must be a JSON object.')
    missing = set(required) - value.keys()
    if missing:
        raise session.ReviewInputError(label + ' requires ' + ', '.join(sorted(missing)) + '.')
    if value.keys() - set(required) - set(optional):
        raise session.ReviewInputError(label + ' has unexpected fields. Check the current guide and remove extras.')


def _freeze(value, target, request, design, reviewer, operator, current, now):
    freeze = _load(value)
    keys = {'v', 'target', 'request', 'design', 'obligation', 'source', 'script', 'oracle'}
    _review_keys(freeze, 'Freeze input', keys, ('requiredObligations', 'sourceArtifact', 'steps'))
    require(freeze['target'] == target and freeze['request'] == request and freeze['design'] == design)

    obligation = freeze['obligation']
    _review_keys(obligation, 'obligation', ('id', 'revision', 'sourceRefs', 'objective', 'risk', 'scope',
                                           'applicability', 'prerequisites', 'dependencies', 'required',
                                           'method', 'evidencePolicy'))
    if not _text(obligation['scope'], 4):
        raise session.ReviewInputError('obligation.scope requires a business boundary of 4–1500 characters.')
    require(_id(obligation['id']) and type(obligation['revision']) is int and obligation['revision'] > 0
            and type(obligation['required']) is bool
            and all(_text(obligation[key], 4) for key in ('objective', 'risk')))
    _input_fields(obligation, 'obligation', complete=True)
    applies = obligation['applicability']
    require(set(applies) == {'status', 'reason'} and _text(applies['reason'], 4)
            and applies['status'] in ('APPLICABLE', 'NOT_APPLICABLE', 'UNKNOWN'))

    policy = obligation['evidencePolicy']
    if type(policy) is not dict or policy.get('environment') not in ENVIRONMENTS:
        raise session.ReviewInputError('obligation.evidencePolicy.environment ' + INPUT_FORMAT['environment'])
    _review_keys(policy, 'obligation.evidencePolicy', ('environment', 'evidence', 'maxAgeSeconds'))
    if policy['evidence'] != METHODS[obligation['method']]:
        raise session.ReviewInputError('obligation.evidencePolicy.evidence must match the registered method. '
                                       'Use ' + METHODS[obligation['method']] + '.')
    if type(policy['maxAgeSeconds']) is not int or not 1 <= policy['maxAgeSeconds'] <= 86400:
        raise session.ReviewInputError('obligation.evidencePolicy.maxAgeSeconds must be an integer from 1 to 86400.')
    source = freeze['source']
    _review_keys(source, 'source', ('file', 'sha256', 'answer'))
    if not _text(source['answer'], 12, 2000):
        raise session.ReviewInputError('source.answer requires a rationale of 12–2000 characters.')
    require(not Path(source['file']).is_absolute()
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
    require(_steps(steps))
    plan = dict(obligation=obligation, oracle=oracle, requiredObligations=scope, steps=steps)
    anchor = dict(v=1, request=request, design=design, target=target, reviewer=reviewer, operator=operator,
                  source=source, script=session.snapshot(freeze['script']), planDigest=session.digest(plan),
                  nonce=os.urandom(16).hex(), frozenAt=now.isoformat())
    if artifact:
        anchor['sourceArtifact'] = artifact
    return dict(anchor=anchor, plan=plan, proofs=[])


def _graph(dependencies):
    visited, stack, order = set(), set(), []

    def visit(key):
        if key in visited:
            return
        if key in stack or key not in dependencies:
            raise ValueError('OBLIGATION_DEPENDENCY_INVALID')
        stack.add(key)
        for dep in dependencies[key]:
            visit(dep['id'])
        stack.remove(key)
        visited.add(key)
        order.append(key)

    for key in dependencies:
        visit(key)
    return order


def _professional_input(scope):
    professional = scope['professional']
    require(type(professional) is dict and set(professional) == {'strategy', 'requirements', 'coreRisks'}
            and professional['strategy'] in ('FOCUSED', 'CHANGE', 'RELEASE'))
    inventories = {}
    for kind in ('requirements', 'coreRisks'):
        inventory = professional[kind]
        fields = {'confirmedComplete', 'sourceRefs', 'items'}
        require(type(inventory) is dict and fields <= inventory.keys() <= fields | {'emptyReason'}
                and type(inventory['confirmedComplete']) is bool
                and type(inventory['sourceRefs']) is list and len(inventory['sourceRefs']) <= 16
                and (not inventory['sourceRefs'] or _refs(inventory['sourceRefs']))
                and type(inventory['items']) is list and len(inventory['items']) <= 64)
        require(not inventory['confirmedComplete'] or _refs(inventory['sourceRefs']))
        if 'emptyReason' in inventory:
            require(kind == 'coreRisks' and inventory['confirmedComplete'] and not inventory['items']
                    and _text(inventory['emptyReason'], 8, 500))
        if inventory['confirmedComplete'] and not inventory['items']:
            require(kind == 'coreRisks' and 'emptyReason' in inventory)
        seen = set()
        for entry in inventory['items']:
            fields = {'id', 'title', 'sourceRefs'} | ({'priority'} if kind == 'coreRisks' else set())
            require(type(entry) is dict and set(entry) == fields and _id(entry['id'])
                    and entry['id'] not in seen and _text(entry['title'], 4, 240)
                    and _refs(entry['sourceRefs']))
            if kind == 'coreRisks':
                require(entry['priority'] in ('P00', 'P0'))
            seen.add(entry['id'])
        inventories[kind] = seen
    for item in scope['obligations']:
        definition = item.get('definition')
        required = {'businessTitle', 'expected', 'purpose', 'data', 'priority', 'version',
                    'primaryTestType', 'method', 'requirementIds', 'coreRiskIds'}
        require(type(definition) is dict and required <= definition.keys() <= required | {
            'executableRef', 'requirementChecks', 'riskChecks'})
        require(all(_text(definition[key], 4, 1500) for key in
                    ('businessTitle', 'expected', 'purpose', 'data'))
                and type(definition['version']) is int and definition['version'] > 0
                and definition['priority'] in PRIORITIES
                and definition['primaryTestType'] in PROFESSIONAL_TYPES)
        method = definition['method']
        require(type(method) is dict and set(method) == {'name', 'reason', 'sourceRefs'}
                and method['name'] in METHODS and method['name'] == item.get('method', 'SINGLE_EXECUTION')
                and _text(method['reason'], 4, 500) and _refs(method['sourceRefs']))
        if 'executableRef' in definition:
            require(_text(definition['executableRef'], 4, 500))
        for kind, field in (('requirements', 'requirementIds'), ('coreRisks', 'coreRiskIds')):
            links = definition[field]
            require(type(links) is list and len(links) <= 64 and len(set(links)) == len(links)
                    and all(_id(identity) and identity in inventories[kind] for identity in links))
            key = 'requirementChecks' if kind == 'requirements' else 'riskChecks'
            if key in definition:
                mapping = definition[key]
                require(isinstance(scope.get('frozenPlans'), dict) and item['id'] in scope['frozenPlans']
                        and links and type(mapping) is dict and set(mapping) == set(links))
                oracle = item.get('oracle')
                require(type(oracle) is dict and all(type(fields) is dict for fields in oracle.values()))
                names = {f'{branch}.{name}' for branch, fields in oracle.items() for name in fields}
                for refs in mapping.values():
                    require(type(refs) is list and 0 < len(refs) <= 24
                            and all(isinstance(ref, str) and ref in names for ref in refs)
                            and len(set(refs)) == len(refs))
                if kind == 'requirements':
                    require(set().union(*mapping.values()) == names)
        if item['scopeStatus'] == 'REQUIRED':
            require(definition['requirementIds'])


SCOPE_REQUIRED = ('v', 'target', 'request', 'design', 'revision', 'previous', 'reason', 'obligations')
SCOPE_OBLIGATIONS = 'Supply obligations as a list of 1–64 items. Give each its own reason and business scope.'
SCOPE_REASON = ('The top-level reason must explain why this scope is needed or has changed. '
                'Use 4–1500 characters and exclude surrounding spaces when counting the minimum.')

INPUT_FORMAT = {
    'environment': 'Use ISOLATED for isolated tests or PRODUCTION for production. Keep the actual environment. A label cannot authorize execution.',
    'method': 'Choose an exact method name from the current guide. Keep its evidence requirements.',
    'prerequisites': 'Each entry needs name, status (MET, BLOCKED or UNKNOWN) and reason (4+ characters). List environment and tool requirements here.',
    'dependencies': 'Use [] when independent. Otherwise link another registered obligation by id and kind (BUSINESS, EVIDENCE or ORDER). Files and tools are not obligation IDs.',
    'steps': 'Use up to 16 plain strings of 4–500 characters each.',
    'evidenceRequirements': 'Use up to 16 plain strings of 4–500 characters each.',
    'oracle': 'Each map needs 1–12 keys, lowercase snake_case, 2–64 characters, starting with a letter. Rerun control and variant must use identical keys with boolean expectations. Use values for readback or claims for semantics.',
    'sourceRefs': 'Give 1–16 distinct source strings of up to 500 characters.',
}


def _input_fields(item, index, *, complete=False):
    """Validate common fields once. Point at the form, not the user's input."""
    problems=[]
    for field, validator in (('prerequisites',_prerequisites),('dependencies',_dependencies),
                            ('steps',_steps),('evidenceRequirements',_steps),('sourceRefs',_refs)):
        if (field in item or field=='sourceRefs' or complete and field in ('prerequisites','dependencies')):
            try:
                ok=validator(item.get(field))
            except (ValueError, TypeError, KeyError):
                ok=False
            if not ok:
                problems.append(field)
    if 'environment' in item and item['environment'] not in ENVIRONMENTS:
        problems.append('environment')
    if 'method' in item and (not isinstance(item['method'], str) or item['method'] not in METHODS):
        problems.append('method')
    if 'oracle' in item:
        oracle=item['oracle']
        if not (type(oracle) is dict and 1<=len(oracle)<=4 and
                all(_id(key) and _fields(values,_primitive) for key,values in oracle.items())):
            problems.append('oracle')
    if problems:
        raise session.ReviewInputError(index + ' ' + ' '.join(key + ' ' + INPUT_FORMAT[key] for key in problems))


def _scope_input(value):
    scope = _load(value)
    if not _text(scope.get('reason'), 4):
        raise session.ReviewInputError(SCOPE_REASON)
    _review_keys(scope, 'Scope', SCOPE_REQUIRED,
                 ('legacyDisposition','frozenPlans','findings','professional','measurementCorrections'))
    require(type(scope['target']) is dict and set(scope['target']) == {'commit', 'tree'}
            and all(_text(value, 40, 64) and re.fullmatch('[0-9a-f]{40}|[0-9a-f]{64}', value)
                    for value in scope['target'].values())
            and all(_digest(scope[key]) for key in ('request', 'design'))
            and type(scope['revision']) is int and scope['revision'] > 0)
    previous = scope['previous']
    require(previous is None or _digest(previous))
    legacy = scope.setdefault('legacyDisposition', None)
    if legacy is not None:
        require(type(legacy) is dict and set(legacy) == {'status', 'reason', 'sourceRefs'}
                and legacy['status'] in ('REQUIRED', 'DEFERRED', 'NOT_APPLICABLE')
                and _text(legacy['reason'], 4) and _refs(legacy['sourceRefs']))

    obligations = scope['obligations']
    fields = {'id', 'objective', 'risk', 'sourceRefs', 'scopeStatus', 'reason', 'case'}
    optional = {'environment', 'method', 'prerequisites', 'dependencies', 'steps', 'oracle', 'evidenceRequirements',
                'reuse', 'definition'}
    if type(obligations) is not list or not 1 <= len(obligations) <= 64:
        raise session.ReviewInputError(SCOPE_OBLIGATIONS)
    for index,item in enumerate(obligations):
        _review_keys(item, f'obligations[{index}]', fields, optional)
        if not _text(item['reason'], 4):
            raise session.ReviewInputError(f'obligations[{index}].reason needs 4–1500 characters explaining its scope status.')
        _input_fields(item,f'obligations[{index}]')
        # Give actionable guidance on an incomplete submitted plan without
        # requiring optional design fields for a draft or an older record.
        plan_ids = scope.get('frozenPlans')
        missing = set()
        if isinstance(plan_ids,dict) and isinstance(item['id'],str) and item['id'] in plan_ids:
            missing = {'environment','method','prerequisites','dependencies','steps','oracle',
                       'evidenceRequirements'} - item.keys()
        if 'professional' in scope and 'definition' not in item:
            missing.add('definition')
        if missing:
            raise session.ReviewInputError(f'obligations[{index}] Missing ' + ', '.join(sorted(missing))
                                           + '. Use project --guide scope for field rules.')
        case = item['case']
        require(_id(item['id']) and all(_text(item[key], 4) for key in ('objective', 'risk'))
                and item['scopeStatus'] in SCOPE_STATUSES
                and type(case) is dict and set(case) == {'id', 'type'}
                and isinstance(case['id'], str) and re.fullmatch('[A-Za-z][A-Za-z0-9_.:-]{0,63}', case['id'])
                and case['type'] in CASE_TYPES)
        if 'reuse' in item:
            if 'professional' in scope:
                raise session.ReviewInputError(
                    f'obligations[{index}] Remove reuse. Reference a reviewed definition instead of importing '
                    'an older result. Check current evidence before deciding whether another run is needed.')
            reuse = item['reuse']
            require(type(reuse) is dict and set(reuse) == {'challenge', 'planDigest'}
                    and all(_digest(value) for value in reuse.values()))
    require(len({item['id'] for item in obligations}) == len(obligations)
            and len({item['case']['id'].casefold() for item in obligations}) == len(obligations))
    require(all(('definition' in item) == ('professional' in scope) for item in obligations))
    if 'professional' in scope:
        _professional_input(scope)
    _graph({item['id']: item.get('dependencies', []) for item in obligations})
    by_id = {item['id']: item for item in obligations}
    plans = scope.get('frozenPlans', {})
    require(type(plans) is dict and plans.keys() <= by_id.keys())
    for identity, conditions in plans.items():
        item = by_id[identity]
        _review_keys(conditions, 'Frozen plan', ('failWhen', 'blockWhen'))
        for field in ('failWhen', 'blockWhen'):
            if not conditions[field] or not _steps(conditions[field]):
                raise session.ReviewInputError('Frozen plan ' + field + ' needs 1–16 strings of 4–500 characters.')
        if not item.get('steps') or not item.get('evidenceRequirements'):
            raise session.ReviewInputError('Each frozen case needs nonempty steps and evidenceRequirements.')
        require(item['scopeStatus'] in ('REQUIRED','OPTIONAL')
                and item.get('environment') in ENVIRONMENTS and item.get('method') in METHODS
                and 'prerequisites' in item and 'dependencies' in item)
        method = METHODS[item['method']]
        oracle = item.get('oracle', {})
        boolean = lambda value: type(value) is bool
        if method == 'INDEPENDENT_RERUN':
            require(set(oracle) == {'control','variant'} and all(_fields(row, boolean) for row in oracle.values())
                    and oracle['control'].keys() == oracle['variant'].keys())
        elif method == 'INDEPENDENT_READBACK':
            require(set(oracle) == {'values'} and _fields(oracle['values'], _primitive))
        else:
            require(set(oracle) == {'claims'} and _fields(oracle['claims'], boolean))
    findings = scope.get('findings', [])
    require(type(findings) is list and len(findings) <= 64)
    related_pins = []
    for finding in findings:
        require(type(finding) is dict and set(finding) - {'recurrences'} == {'id','obligation','receipt','title','cause'}
                and _id(finding['id']) and finding['obligation'] in by_id and _digest(finding['receipt'])
                and _text(finding['title'], 4, 240) and _text(finding['cause'], 8, 1200))
        links = finding.get('recurrences', [])
        require(type(links) is list and len(links) <= 32)
        for link in links:
            require(type(link) is dict and set(link) == {'repair', 'failure', 'basis'}
                    and _digest(link['repair']) and _digest(link['failure']) and _text(link['basis'], 12, 800))
            related_pins.append(link['failure'])
        related_pins.append(finding['receipt'])
    require(len(related_pins) == len(set(related_pins)))
    require(len({row['id'] for row in findings}) == len(findings)
            and len({row['receipt'] for row in findings}) == len(findings))
    corrections = scope.get('measurementCorrections', [])
    require(type(corrections) is list and len(corrections) <= 32)
    for correction in corrections:
        require(type(correction) is dict and set(correction) ==
                {'kind','obligation','failure','replacement','assertions','reason','evidence'}
                and correction['kind'] == 'TEST_MEASUREMENT_ERROR'
                and _id(correction['obligation']) and correction['obligation'] in by_id
                and _digest(correction['failure']) and _digest(correction['replacement'])
                and correction['failure'] != correction['replacement']
                and _refs(correction['assertions']) and _text(correction['reason'], 20, 1200))
        evidence = correction['evidence']
        require(type(evidence) is dict and set(evidence) ==
                {'originalScript','replacementScript','primary','independent'}
                and all(_text(quote, 12, 460) and '\n' not in quote and '\r' not in quote
                        for quote in evidence.values()))
    failures = [row['failure'] for row in corrections]
    require(len(set(failures)) == len(failures) and not set(failures).intersection(related_pins))
    return scope


def _scope_successor(scope, ledger):
    previous = ledger[-1] if ledger else None
    require(scope['revision'] == (previous['scope']['revision'] + 1 if previous else 1)
            and scope['previous'] == (previous['pin'] if previous else None))
    old_corrections = previous['scope'].get('measurementCorrections', []) if previous else []
    corrections = scope.get('measurementCorrections', [])
    require(corrections[:len(old_corrections)] == old_corrections)
    if len(corrections) > len(old_corrections):
        require(previous is not None and len(corrections) == len(old_corrections) + 1)
        changes = {'revision', 'previous', 'reason', 'measurementCorrections'}
        require(_same_contract({k: v for k, v in scope.items() if k not in changes},
                               {k: v for k, v in previous['scope'].items() if k not in changes}))
    present = {item['id']: item for item in scope['obligations']}
    owners = {item['case']['id'].casefold(): item['id'] for item in present.values()}
    for record in ledger:
        for earlier in record['scope']['obligations']:
            key = earlier['id']
            require(owners.get(earlier['case']['id'].casefold(), key) == key)
            if earlier['scopeStatus'] == 'REQUIRED':
                require(key in present and present[key]['scopeStatus'] == 'REQUIRED')
            if key in present:
                item = present[key]
                require(item['case'] == earlier['case'] and item['objective'] == earlier['objective']
                        and item['risk'] == earlier['risk'] and set(earlier['sourceRefs']) <= set(item['sourceRefs']))
    if previous:
        old_scope = previous['scope']
        if 'professional' in old_scope:
            require('professional' in scope)
            for kind in ('requirements', 'coreRisks'):
                old_inventory = old_scope['professional'][kind]
                new_inventory = scope['professional'][kind]
                require(not old_inventory['confirmedComplete'] or new_inventory['confirmedComplete'])
                require(set(old_inventory['sourceRefs']) <= set(new_inventory['sourceRefs']))
                old_entries = {entry['id']: entry for entry in old_inventory['items']}
                new_entries = {entry['id']: entry for entry in new_inventory['items']}
                require(all(new_entries.get(identity) == entry for identity, entry in old_entries.items()))
            for old_item in old_scope['obligations']:
                if 'definition' in old_item:
                    require(old_item['id'] in present
                            and _same_contract(present[old_item['id']].get('definition'), old_item['definition']))
        old_cases = {item['id']: item for item in old_scope['obligations']}
        for identity, conditions in old_scope.get('frozenPlans', {}).items():
            require(scope.get('frozenPlans', {}).get(identity) == conditions and identity in present)
            old, new = old_cases[identity], present[identity]
            require(all(_same_contract(old[key], new.get(key)) for key in ('method','environment','steps','oracle','dependencies','evidenceRequirements'))
                    and {row['name'] for row in old['prerequisites']} == {row['name'] for row in new['prerequisites']})
        findings = {row['id']: row for row in scope.get('findings', [])}
        for prior in old_scope.get('findings', []):
            following = findings.get(prior['id'])
            require(following and all(following.get(key) == value for key, value in prior.items()
                                      if key != 'recurrences'))
            links = prior.get('recurrences', [])
            require(following.get('recurrences', [])[:len(links)] == links)


def _scope_ledger(state, request):
    records = state.get('scopeLedger', [])
    require(type(records) is list and len(records) <= 64)
    validated = []
    for record in records:
        fields = {'scope', 'reviewer', 'registeredAt', 'pin'}
        require(type(record) is dict and fields <= record.keys() <= fields | {'reviewWitness'})
        scope = _scope_input(record['scope'])
        require(_same_contract(scope, record['scope']) and scope['request'] == request
                and _text(record['reviewer'], maximum=128) and _instant(record['registeredAt'])
                and record['pin'] == session.digest({key: value for key, value in record.items() if key != 'pin'}))
        if 'reviewWitness' in record:
            require(_digest(record['reviewWitness']))
        if scope.get('frozenPlans') or scope.get('findings') or scope.get('measurementCorrections') or 'professional' in scope:
            require('reviewWitness' in record)
        _scope_successor(scope, validated)
        validated.append(record)
    return validated


def _register(value, ledger, rows, target, request, design, reviewer, now, review_witness, current,
              *, evidence_folder=None):
    scope = _scope_input(value)
    require(scope['target'] == target and scope['request'] == request and scope['design'] == design)
    if ledger and _same_contract(scope, ledger[-1]['scope']):
        require(reviewer == ledger[-1]['reviewer'])
        return ledger[-1], False
    _scope_successor(scope, ledger)
    # Enforce the existing required-case rule on new registrations only.
    # Keep historical snapshots readable, including older scope revisions.
    if ledger and (ledger[-1]['scope'].get('legacyDisposition') or {}).get('status') == 'REQUIRED':
        require((scope.get('legacyDisposition') or {}).get('status') == 'REQUIRED')
    if scope.get('frozenPlans') or scope.get('findings') or scope.get('measurementCorrections') or 'professional' in scope:
        require(_digest(review_witness))
    earlier = ledger[-1]['scope'].get('measurementCorrections', []) if ledger else []
    if len(scope.get('measurementCorrections', [])) > len(earlier):
        correction = scope['measurementCorrections'][-1]
        original, replacement = _measurement_pair(correction, rows, scope, reviewer)
        require(all(_live_scope_row(row, ledger, True) for row, _ in (original, replacement)))
        fresh = _row_view(replacement[0], target, current, now, evidence_folder=evidence_folder)
        require(any(proof['pin'] == correction['replacement'] and proof['evidenceState'] == 'ADMITTED'
                    for proof in fresh['receipts']))
        require(_instant(replacement[1]['proof']['checkedAt']) <= now)
        _measurement_basis(correction, original, replacement, current, evidence_folder=evidence_folder)
    required = {item['id'] for item in scope['obligations'] if item['scopeStatus'] == 'REQUIRED'}
    for row in rows:
        plan = row['plan']
        require(set(plan['requiredObligations'] or []) <= required)
        obligation = plan['obligation']
        if obligation['required']:
            require(obligation['id'] in required)
    for row in _scope_reuse(scope, rows):
        sealed = _row_view(row, target, current, now, scoped=True, evidence_folder=evidence_folder)
        require(any(receipt['evidenceState'] == 'ADMITTED' for receipt in sealed['receipts']))
    previous_findings = {f['id']: f for f in ledger[-1]['scope'].get('findings', [])} if ledger else {}
    prior_view = None
    for finding in scope.get('findings', []):
        prior = previous_findings.get(finding['id'], {})
        links = finding.get('recurrences', [])
        old_count = len(prior.get('recurrences', []))
        if len(links) > old_count:
            require(prior and len(links) == old_count + 1)
            if prior_view is None:
                prior_view = _scoped_project(rows, ledger, target, design, current, now,
                                             evidence_folder=evidence_folder)
            earlier, = [r for r in prior_view['findings'] if r['id'] == finding['id']]
            require(earlier['state'] == 'RESOLVED' and links[-1]['repair'] == earlier['repairReceipt']
                    and links[-1]['failure'] in earlier['pendingFailurePins'])
        if prior:
            continue
        row, = [row for row in rows if row['plan']['obligation']['id'] == finding['obligation']
                and any(p['decision'] == 'FAIL' and p['pin'] == finding['receipt'] for p in row['proofs'])]
        originals = _row_view(row, None, current, now, scoped=True, evidence_folder=evidence_folder)['receipts']
        require(any(p['pin'] == finding['receipt'] and p.get('checks')
                    and p['failureKind'] in ('UNCLASSIFIED', 'SUSPECTED_PRODUCT_DEFECT') for p in originals))
    record = dict(scope=scope, reviewer=reviewer, registeredAt=now.isoformat())
    if review_witness is not None:
        require(_digest(review_witness))
        record['reviewWitness'] = review_witness
    record['pin'] = session.digest(record)
    return record, True


def _same_measurement_requirement(first, second):
    left, right = first['plan'], second['plan']
    a, b = left['obligation'], right['obligation']
    return (all(_same_contract(left[key], right[key]) for key in ('oracle','steps','requiredObligations'))
            and _same_contract({key: value for key, value in a.items() if key != 'revision'},
                               {key: value for key, value in b.items() if key != 'revision'})
            and first['anchor']['source'] == second['anchor']['source']
            and first['anchor'].get('sourceArtifact') == second['anchor'].get('sourceArtifact')
            and a['evidencePolicy']['environment'] == 'ISOLATED')


def _measurement_pair(correction, rows, scope, reviewer):
    matches = []
    for key, decision in (('failure','FAIL'), ('replacement','PASS')):
        found = [(row, proof) for row in rows for proof in row['proofs'] if proof['pin'] == correction[key]]
        require(len(found) == 1)
        row, proof = found[0]
        anchor = row['anchor']
        require(proof['decision'] == decision and proof['pin'] == session.digest([anchor, proof['proof'], decision])
                and row['plan']['obligation']['id'] == correction['obligation']
                and all(anchor[key] == scope[key] for key in ('target','request','design')))
        matches.append((row, proof))
    (first, failure), (second, replacement) = matches
    require(_same_measurement_requirement(first, second)
            and first['plan']['obligation']['revision'] < second['plan']['obligation']['revision']
            and first['anchor']['script']['sha256'] != second['anchor']['script']['sha256']
            and second['anchor']['reviewer'] == reviewer
            and _instant(failure['proof']['checkedAt']) < _instant(second['anchor']['frozenAt'])
            and _instant(second['anchor']['frozenAt']) < _instant(replacement['observedAt']))
    return matches


def _measurement_basis(correction, original, replacement, current, *, evidence_folder=None):
    first, failure = original
    second, _ = replacement
    # Each measurement is bound to a different challenge, even on the same candidate.
    first_reader = (session.checked_evidence if evidence_folder is None else
                    session.evidence_reader(evidence_folder, first['anchor']))
    second_reader = (session.checked_evidence if evidence_folder is None else
                     session.evidence_reader(evidence_folder, second['anchor']))
    expected, decision, _, _ = _observed(first, failure['proof'], first['anchor']['target'], current,
                                         read_ref=first_reader)
    require(decision == 'FAIL' and set(correction['assertions']) ==
            {item['name'] for item in expected if item['status'] == 'FAIL'})
    basis = correction['evidence']
    old_script = first_reader(first['anchor']['script'])
    new_script = second_reader(second['anchor']['script'])
    old, new = (basis[name].encode() for name in ('originalScript','replacementScript'))
    require(old in old_script and new in new_script and old not in new_script and new not in old_script)
    proof = failure['proof']
    independent = proof.get('replay') or proof['readback']
    for quote, ref in ((basis['primary'],proof['raw']), (basis['independent'],independent)):
        require(any(quote.encode() in line for line in first_reader(ref).splitlines()
                    if not line.startswith((OBSERVATION, READBACK))))


def _measurement_projection(rows, ledger, target, design, current, bound, views, *, evidence_folder=None):
    result = []
    effective = set()
    recorded = 0
    for record in ledger:
        scope = record['scope']
        corrections = scope.get('measurementCorrections', [])
        for correction in corrections[recorded:]:
            original, replacement = _measurement_pair(correction, rows, scope, record['reviewer'])
            status = 'HISTORICAL'
            if bound and scope['target'] == target and scope['design'] == design and all(
                    _live_scope_row(row, ledger, bound) for row, _ in (original, replacement)):
                status = 'UNVERIFIED'
                try:
                    admission = views[correction['replacement']]
                    require(admission.get('checks') and admission['evidenceState'] in ('ADMITTED','EXPIRED'))
                    _measurement_basis(correction, original, replacement, current, evidence_folder=evidence_folder)
                except (KeyError, TypeError, ValueError, OSError, RuntimeError):
                    pass
                else:
                    status = 'APPLIED'
                    effective.add(correction['failure'])
            fields = ('kind','obligation','failure','replacement','assertions','reason')
            result.append(dict({key: correction[key] for key in fields}, status=status,
                               reviewer=record['reviewer'], registeredAt=record['registeredAt'], scopePin=record['pin']))
        recorded = len(corrections)
    return result, effective


def _scope_view(record, *, history=False):
    scope = record['scope']
    fields = ('revision', 'previous', 'target', 'reason', 'legacyDisposition')
    view = dict({key: scope[key] for key in fields}, pin=record['pin'], reviewer=record['reviewer'],
                registeredAt=record['registeredAt'])
    if 'reviewWitness' in record:
        view['reviewWitness'] = record['reviewWitness']
    if history and 'professional' in scope:
        view['professional'] = scope['professional']
    if history:
        view['obligations'] = [{key: item[key] for key in ('id', 'case', 'scopeStatus', 'objective', 'reason')}
                               for item in scope['obligations']]
        view['declaredRequired'] = sorted(item['id'] for item in scope['obligations']
                                          if item['scopeStatus'] == 'REQUIRED')
    return view


def _reuse_identifies(item, row):
    return (item['id'] == row['plan']['obligation']['id']
            and item.get('reuse') == dict(challenge=session.digest(row['anchor']),
                                         planDigest=row['anchor']['planDigest']))


def _match_scope(row, scope, *, reuse=False):
    plan = row['plan']
    frozen = plan['obligation']
    item, = [item for item in scope['obligations'] if item['id'] == frozen['id']]
    require(scope['target'] == row['anchor']['target'] and scope['design'] == row['anchor']['design']
            and item['scopeStatus'] in ('REQUIRED', 'OPTIONAL')
            and frozen['required'] == (item['scopeStatus'] == 'REQUIRED')
            and frozen['applicability']['status'] != 'NOT_APPLICABLE'
            and all(frozen[key] == item[key] for key in ('objective', 'risk'))
            and set(frozen['sourceRefs']) == set(item['sourceRefs']))
    required = {entry['id'] for entry in scope['obligations'] if entry['scopeStatus'] == 'REQUIRED'}
    if 'definition' in item:
        require(item['definition']['method']['name'] == frozen['method'])
    if plan['requiredObligations'] is not None:
        declared = set(plan['requiredObligations'])
        require(declared <= required if reuse else declared == required)
    actual = dict(prerequisites=frozen['prerequisites'], dependencies=frozen['dependencies'], steps=plan['steps'],
                  oracle=plan['oracle'], environment=frozen['evidencePolicy']['environment'], method=frozen['method'])
    require(all(_same_contract(actual[key], item[key]) for key in actual.keys() & item.keys())
            and all(dep['id'] in {entry['id'] for entry in scope['obligations']} for dep in frozen['dependencies']))


def _freeze_in_scope(pending, record):
    _match_scope(pending, record['scope'])
    pending['anchor']['scopePin'] = record['pin']


def _scope_reuse(scope, rows):
    for item in scope['obligations']:
        if 'reuse' in item:
            row, = [row for row in rows if _reuse_identifies(item, row)]
            _match_scope(row, scope, reuse=True)
            yield row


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


def _roles(anchor, proof, readback_kind, read_ref):
    receipts = {key: decode(read_ref(ref, 65536), 65536) for key, ref in proof['runs'].items()}
    primary, expert = receipts['primary'], receipts['readback']
    require(primary['actor'] == anchor['operator'] and expert['actor'] == anchor['reviewer']
            and primary['actor'] != expert['actor'] and primary['kind'] == 'EXECUTE' and expert['kind'] == readback_kind
            and primary['environment'] == expert['environment'] == 'ISOLATED'
            and _text(primary['context'], 4, 180) and _text(expert['context'], 4, 180)
            and primary['context'].strip() != expert['context'].strip()
            and _text(primary['objectRef'], 3, 180) and primary['objectRef'] == expert['objectRef'])
    for receipt in receipts.values():
        require(all(_instant(receipt[key]) for key in ('startedAt', 'finishedAt')))
    timeline = {role:{key:receipt[key] for key in ('startedAt','finishedAt','exitCode')}
                for role,receipt in receipts.items()}
    return primary['objectRef'], _instant(expert['finishedAt']), timeline


def _record(raw, marker, anchor, obj):
    lines = raw.splitlines()
    records = [decode(line[len(marker):], 8192) for line in lines if line.startswith(marker)]
    other = READBACK if marker == OBSERVATION else OBSERVATION
    require(len(records) == 1 and not any(line.startswith(other) for line in lines)
            and len(b'\n'.join(line for line in lines if not line.startswith((marker,b'POOCHON_COMPLETION '))).strip()) >= 8)
    record = records[0]
    require(set(record) == {'v', 'challenge', 'objectRef', 'values'}
            and record['challenge'] == session.digest(anchor) and record['objectRef'] == obj)
    return record['values']


def _rows(expected, actual):
    return [dict(name=key, expected=value, actual=actual[key],
                 status='PASS' if type(value) is type(actual[key]) and value == actual[key] else 'FAIL')
            for key, value in sorted(expected.items())]


def _observed(row, proof, target, current, *, historical=False, read_ref=session.checked_evidence):
    anchor, plan = row['anchor'], row['plan']
    policy = plan['obligation']['evidencePolicy']
    if policy['environment'] != 'ISOLATED':
        raise ValueError('OBLIGATION_PRODUCTION_UNADMITTED')
    if not historical:
        require(current(source=anchor['source'], clean=True) == target)
    read_ref(anchor['script'])
    refs = [anchor['script'], *_proof_refs(proof)]
    require(len(_artifact_keys(refs)) == 2 * len(refs))
    kind = policy['evidence']
    obj, observed_at, timeline = _roles(anchor, proof, kind, read_ref)
    require(0 <= (_instant(proof['checkedAt']) - _instant(anchor['frozenAt'])).total_seconds()
            <= policy['maxAgeSeconds'])
    if kind == 'INDEPENDENT_RERUN':
        checks, decision, _ = session.coverage_comparison(dict(anchor=anchor, design=plan), proof, read_ref=read_ref)
        return checks, decision, observed_at, timeline

    receipts = session.coverage_runs({key: ref['path'] for key, ref in proof['runs'].items()},
                                     anchor, proof['raw'], proof['readback'], proof['execution'], proof['checkedAt'],
                                     pinned=proof['runs'], read_ref=read_ref)
    require(receipts == proof['runs'])
    raw, independent = read_ref(proof['raw']), read_ref(proof['readback'])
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
        source = read_ref(anchor['sourceArtifact'])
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
    if any(record['exitCode'] == 1 for record in timeline.values()):
        require(decision == 'FAIL')
    return checks, decision, observed_at, timeline


def _admit(row, value, target, current, now):
    require(set(value) == {'v', 'challenge', 'proof'})
    receipt = value['proof']
    policy = row['plan']['obligation']['evidencePolicy']
    paired = policy['evidence'] == 'INDEPENDENT_RERUN'
    _review_keys(receipt, 'proof', ('raw', 'execution', 'runs', 'review', 'gaps',
                                    'observations' if paired else 'readback'), ('failureKind',))
    _review_keys(receipt['runs'], 'proof.runs', ('primary', 'readback'))
    execution_fields = ('command', 'startedAt', 'finishedAt', 'exitCode')
    if paired:
        execution_fields += ('count', 'replay', 'extracts')
    _review_keys(receipt['execution'], 'proof.execution', execution_fields)
    for field in ('review', 'gaps'):
        if not _text(receipt[field], 10):
            raise session.ReviewInputError('proof.' + field + ' requires 10–1500 characters. Use the existing evidence.')
    proof = dict(raw=session.snapshot(receipt['raw']), execution=receipt['execution'],
                 runs={key: session.snapshot(path) for key, path in receipt['runs'].items()},
                 review=receipt['review'], gaps=receipt['gaps'], checkedAt=now.isoformat())
    if paired:
        proof.update(observations=session.snapshot(receipt['observations']),
                     replay=session.snapshot(receipt['execution']['replay']))
    else:
        proof['readback'] = session.snapshot(receipt['readback'])
    _, decision, observed_at, _ = _observed(row, proof, target, current)
    if 'failureKind' in receipt:
        require(decision == 'FAIL' and receipt['failureKind'] in FAILURE_KINDS)
        proof['failureKind'] = receipt['failureKind']
    pin = session.digest([row['anchor'], proof, decision])
    return dict(proof=proof, pin=pin, decision=decision, observedAt=observed_at.isoformat(),
                receipt=session.digest(value))


def _parameter_counts(primary, independent):
    """Optional matched data rows. These describe the run, never decide it."""
    def parse(data):
        result = {}
        for line in data.splitlines():
            if not line.startswith((b'control ', b'variant ')):
                continue
            fields = line.split()
            if (len(fields) < 5 or fields[-1] not in (b'ok', b'MISMATCH')
                    or not all(re.fullmatch(rb'[A-Za-z_][A-Za-z_0-9]*=[^=\s]+', f) for f in fields[1:-1])):
                return None
            pairs = dict(f.split(b'=', 1) for f in fields[1:-1])
            if len(pairs) != len(fields) - 2 or not {b'actual', b'expected'} <= pairs.keys():
                return None
            expected, actual = pairs.pop(b'expected'), pairs.pop(b'actual')
            key = (fields[0], tuple(sorted(pairs.items())))
            if not pairs or key in result or (expected == actual) != (fields[-1] == b'ok'):
                return None
            result[key] = expected, actual
        return result
    rows = parse(primary)
    if not rows or rows != parse(independent):
        return None
    counts = {}
    for branch in ('control', 'variant'):
        values = [pair for (label, _), pair in rows.items() if label == branch.encode()]
        if not values:
            return None
        counts[branch] = dict(total=len(values), mismatches=sum(a != b for a, b in values))
    return counts


def _row_view(row, target, current, now, *, scoped=False, evidence_folder=None):
    anchor, plan = row['anchor'], row['plan']
    checked = []
    challenge = session.digest(anchor)
    read_ref = (session.checked_evidence if evidence_folder is None else
                session.evidence_reader(evidence_folder, anchor))
    for receipt in row['proofs']:
        proof, decision = receipt['proof'], receipt['decision']
        require(receipt['pin'] == session.digest([anchor, proof, decision]))
        item = dict(pin=receipt['pin'], frozenAt=anchor['frozenAt'],
                    checkedAt=proof['checkedAt'], observedAt=receipt['observedAt'],
                    decision=decision, evidenceState='HISTORICAL', reviewer=anchor['reviewer'],
                    evidence=_proof_refs(proof), restrictions=proof['gaps'], review=proof['review'])
        if decision == 'FAIL':
            item['failureKind'] = proof.get('failureKind', 'UNCLASSIFIED')
            require(item['failureKind'] in FAILURE_KINDS)
        if scoped:
            item.update(candidate=anchor['target'], challenge=challenge, revision=plan['obligation']['revision'])
            if 'scopePin' in anchor:
                item['scopePin'] = anchor['scopePin']
        historical = anchor['target'] != target
        if not historical or scoped:
            try:
                checks, measured, observed_at, timeline = _observed(
                    row, proof, target, current, historical=historical, read_ref=read_ref)
                require(measured == decision and observed_at.isoformat() == receipt['observedAt'])
                if scoped and 'replay' in proof:
                    counts = _parameter_counts(read_ref(proof['raw']), read_ref(proof['replay']))
                    if counts:
                        item['parameterRows'] = counts
            except (KeyError, TypeError, ValueError, OSError, RuntimeError):
                if not historical:
                    item['evidenceState'] = 'INVALIDATED'
            else:
                item['checks'] = checks
                item['executionTimeline'] = timeline
                if not historical:
                    age = (now - observed_at).total_seconds()
                    # A future observation is outside the same admission window,
                    # but it has not aged past the evidence limit.
                    item['evidenceState'] = ('CLOCK_SKEW' if age < 0 else
                                             'ADMITTED' if age <= plan['obligation']['evidencePolicy']['maxAgeSeconds']
                                             else 'EXPIRED')
        checked.append(item)
    return dict(plan['obligation'], oracle=plan['oracle'], steps=plan['steps'],
                challenge=challenge, target=anchor['target'],
                design=anchor['design'], reviewer=anchor['reviewer'], frozenAt=anchor['frozenAt'],
                planDigest=anchor['planDigest'], script=anchor['script'], source=anchor['source'], receipts=checked)


def _project(rows, target, current, now, action=None, *, evidence_folder=None):
    latest = {}
    history, selected = [], {}
    for row in rows:
        view = _row_view(row, target, current, now, evidence_folder=evidence_folder)
        if view['target'] != target:
            history.append(view)
            continue
        latest.setdefault(view['id'], []).append(view)
        selected[view['id']] = row

    states = {}
    for key in _graph({key: row['plan']['obligation']['dependencies'] for key, row in selected.items()}):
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
            valid = any(item['evidenceState'] in ('ADMITTED', 'EXPIRED', 'CLOCK_SKEW') for item in failures)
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
            reason = ('EVIDENCE_INVALIDATED' if any(
                item['evidenceState'] == 'INVALIDATED' for item in eligible) else
                'EVIDENCE_CLOCK_SKEW' if any(item['evidenceState'] == 'CLOCK_SKEW' for item in eligible)
                else 'EVIDENCE_EXPIRED')
        view.update(status=status, reason=reason, blockedBy=[dep['id'] for dep in waiting],
                    receipts=all_receipts, admittedCount=len(accepted),
                    admittedPins=[receipt['pin'] for receipt in accepted])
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


def _live_scope_row(row, ledger, bound):
    if not bound:
        return False
    pin = row['anchor'].get('scopePin')
    if pin is None:
        starts = [index for index, record in enumerate(ledger)
                  if any(_reuse_identifies(item, row) for item in record['scope']['obligations'])]
        if not starts:
            return False
        start = starts[0]
    else:
        start = next(index for index, record in enumerate(ledger) if record['pin'] == pin)
    identity = row['plan']['obligation']['id']
    case_versions = []
    for record in ledger[start:]:
        scope = record['scope']
        if scope['target'] != row['anchor']['target'] or scope['design'] != row['anchor']['design']:
            return False
        case = next((item for item in scope['obligations'] if item['id'] == identity), None)
        if case is None or pin is None and not _reuse_identifies(case, row):
            return False
        case_versions.append({key: value for key, value in case.items() if key not in ('reason', 'reuse')})
    return all(_same_contract(version, case_versions[0]) for version in case_versions[1:])


def _scope_row_metadata(view, record):
    scope = record['scope']
    item = next(item for item in scope['obligations'] if item['id'] == view['id'])
    if 'definition' in item:
        view['definition'] = item['definition']
    view.update(case=item['case'], registered=True, scopeRevision=scope['revision'], scopePin=record['pin'],
                scopeStatus=item['scopeStatus'], scopeReason=item['reason'])


def _professional_metric(numerator, denominator, *, known=True, empty_applicable=False):
    if not known:
        return dict(numerator=None, denominator=None, percent=None, status='UNKNOWN')
    if denominator == 0:
        return dict(numerator=0, denominator=0, percent=None,
                    status='NOT_APPLICABLE' if empty_applicable else 'UNKNOWN')
    return dict(numerator=numerator, denominator=denominator,
                percent=round(100 * numerator / denominator, 1), status='KNOWN')


def _professional_decision(row):
    decision = row['status']
    if decision in ('PASS', 'FAIL') and any(
            receipt['decision'] == decision and receipt['evidenceState'] == 'ADMITTED'
            and receipt['pin'] in row['admittedPins'] for receipt in row['receipts']):
        return decision
    return 'NOT_VERIFIED'


def _linked_decision(row, kind, identity):
    """Assess only the checks assigned by the reviewer before execution."""
    whole = _professional_decision(row)
    if whole == 'NOT_VERIFIED' or row.get('reason') == 'CONFLICT':
        return 'NOT_VERIFIED'
    definition = row['definition']
    ids, field = (('requirementIds', 'requirementChecks') if kind == 'requirements'
                  else ('coreRiskIds', 'riskChecks'))
    if field not in definition:
        # All expectations were met, or this is the sole linked objective.
        # A mixed legacy failure supplies no attribution to individual links.
        return whole if whole == 'PASS' or len(definition[ids]) == 1 else 'NOT_VERIFIED'
    if not row.get('planFreeze'):
        return 'NOT_VERIFIED'
    prefixes = {'control': '对照 · ', 'variant': '变体 · ', 'values': '', 'claims': ''}
    names = {prefixes[branch] + name for branch, name in
             (ref.split('.', 1) for ref in definition[field][identity])}
    decisions = set()
    for proof in row['receipts']:
        if (proof['evidenceState'] != 'ADMITTED' or proof['pin'] not in row['admittedPins']
                or proof.get('disposition') == 'MEASUREMENT_ERROR'):
            continue
        checks = {item['name']: item['status'] for item in proof['checks']}
        if not names <= checks.keys():
            return 'NOT_VERIFIED'
        decisions.add('FAIL' if any(checks[name] == 'FAIL' for name in names) else 'PASS')
    return decisions.pop() if len(decisions) == 1 else 'NOT_VERIFIED'


def _professional_view(scope, states, bound):
    professional = scope['professional']
    rows = list(states.values())
    required = [row for row in rows if row['scopeStatus'] == 'REQUIRED']
    completed = [row for row in required if _professional_decision(row) in ('PASS', 'FAIL')]
    cases = dict(registered=len(rows), required=len(required),
                 optional=sum(row['scopeStatus'] == 'OPTIONAL' for row in rows),
                 deferred=sum(row['scopeStatus'] == 'DEFERRED' for row in rows),
                 notApplicable=sum(row['scopeStatus'] == 'NOT_APPLICABLE' for row in rows),
                 requiredCompletion=_professional_metric(len(completed), len(required), known=bound),
                 adjudicatedPass=_professional_metric(sum(_professional_decision(row) == 'PASS' for row in completed),
                                                      len(completed), known=bound))
    result = dict(strategy=professional['strategy'], cases=cases)
    def reviewed_design(row):
        # A definition link is an index, not an executable, reviewed test design.
        plan = row.get('planFreeze')
        return bool(plan and plan.get('reviewer') and plan.get('pin')
                    and row.get('steps') and row.get('evidenceRequirements')
                    and row.get('oracle') and plan.get('failWhen') and plan.get('blockWhen'))
    for kind in ('requirements', 'coreRisks'):
        inventory = professional[kind]
        entries = []
        for entry in inventory['items']:
            linked = [row for row in required if entry['id'] in row['definition'][
                'requirementIds' if kind == 'requirements' else 'coreRiskIds']]
            status = 'NOT_VERIFIED'
            if bound and linked:
                decisions = [_linked_decision(row, kind, entry['id']) for row in linked]
                if 'FAIL' in decisions:
                    status = 'FAIL'
                elif all(value == 'PASS' for value in decisions):
                    status = 'PASS'
            field = 'requirementChecks' if kind == 'requirements' else 'riskChecks'
            refs = {row['case']['id']: row['definition'][field][entry['id']]
                    for row in linked if field in row['definition']}
            result_entry = dict(entry, caseIds=sorted(row['case']['id'] for row in linked), status=status,
                                designCovered=any(reviewed_design(row) for row in linked))
            if refs:
                result_entry['checkRefs'] = refs
            entries.append(result_entry)
        complete = inventory['confirmedComplete']
        eligible = complete and bound
        count = len(entries)
        view = dict(confirmedComplete=complete, registered=count, sourceRefs=inventory['sourceRefs'], items=entries)
        if 'emptyReason' in inventory:
            view['emptyReason'] = inventory['emptyReason']
        if kind == 'requirements':
            view.update(designCoverage=_professional_metric(sum(entry['designCovered'] for entry in entries), count,
                                                            known=eligible),
                        verificationCoverage=_professional_metric(sum(entry['status'] != 'NOT_VERIFIED' for entry in entries),
                                                                  count, known=eligible),
                        satisfaction=_professional_metric(sum(entry['status'] == 'PASS' for entry in entries),
                                                          count, known=eligible))
        else:
            view.update(verificationCoverage=_professional_metric(sum(entry['status'] != 'NOT_VERIFIED' for entry in entries),
                                                                  count, known=eligible, empty_applicable=complete),
                        controlled=sum(entry['status'] == 'PASS' for entry in entries),
                        exposed=sum(entry['status'] == 'FAIL' for entry in entries),
                        unknown=sum(entry['status'] == 'NOT_VERIFIED' for entry in entries))
        result[kind] = view
    return result


def _current_receipts(receipts, latest):
    """A revision filters positive evidence without erasing earlier failures."""
    return [receipt for receipt in receipts if receipt['revision'] == latest['revision']]


def _scope_case_changes(ledger, bound):
    """Classify current case definitions from the validated Mission scope chain."""
    cases = ledger[-1]['scope']['obligations']
    if not bound:
        return {item['case']['id']: 'UNKNOWN' for item in cases}
    prior_scopes = ledger[:-1]
    adjacent = {item['case']['id']: item.get('definition')
                for item in prior_scopes[-1]['scope']['obligations']} if prior_scopes else {}
    seen = {item['case']['id'].casefold() for record in prior_scopes for item in record['scope']['obligations']}
    changes = {}
    for item in cases:
        identity = item['case']['id']
        definition = item.get('definition')
        if identity.casefold() not in seen:
            changes[identity] = 'FIRST_IN_MISSION'
        elif definition and _same_contract(definition, adjacent.get(identity)):
            changes[identity] = 'RETAINED'
        else:
            changes[identity] = 'UNKNOWN'
    return changes


def _scoped_project(rows, ledger, target, design, current, now, action=None, *, legacy_failed=False,
                    evidence_folder=None):
    if not ledger:
        return _project(rows, target, current, now, action, evidence_folder=evidence_folder)
    record = ledger[-1]
    scope = record['scope']
    bound = scope['target'] == target and scope['design'] == design
    by_pin = {entry['pin']: entry for entry in ledger}
    plan_records = {}
    for entry in ledger:
        previous = entry['scope']
        if previous['target'] == target and previous['design'] == design:
            for identity in previous.get('frozenPlans', {}):
                plan_records.setdefault(identity, entry)
    mapped_cases = {(entry['scope']['design'],item['id'],item['reuse']['planDigest']): (entry['pin'],item['case'])
                    for entry in ledger for item in entry['scope']['obligations'] if 'reuse' in item}
    active, history, previous_failures = {}, [], {}
    for row in rows:
        frozen_under = by_pin.get(row['anchor'].get('scopePin'))
        if _live_scope_row(row, ledger, bound):
            view = _row_view(row, target, current, now, scoped=True, evidence_folder=evidence_folder)
            _scope_row_metadata(view, frozen_under or record)
            active.setdefault(view['id'], []).append(view)
        else:
            historical = _row_view(row, None, current, now, scoped=True, evidence_folder=evidence_folder)
            if frozen_under:
                _scope_row_metadata(historical, frozen_under)
            else:
                mapping = mapped_cases.get((historical['design'],historical['id'],historical['planDigest']))
                if mapping:
                    historical.update(case=mapping[1], caseMapping=dict(kind='MATCHED_FROZEN_PLAN',scopePin=mapping[0]))
            history.append(historical)
            if row['anchor']['target'] == target:
                failures = [receipt for receipt in historical['receipts'] if receipt['decision'] == 'FAIL']
                if failures:
                    previous_failures.setdefault(historical['id'], []).extend(failures)

    corrections, corrected = [], set()
    if scope.get('measurementCorrections'):
        views = {proof['pin']: proof for version in [*history, *(v for versions in active.values() for v in versions)]
                 for proof in version['receipts']}
        corrections, corrected = _measurement_projection(rows, ledger, target, design, current, bound, views,
                                                          evidence_folder=evidence_folder)
        for pin in corrected:
            views[pin]['disposition'] = 'MEASUREMENT_ERROR'
        for key in previous_failures:
            previous_failures[key] = [proof for proof in previous_failures[key] if proof['pin'] not in corrected]
    items = {item['id']: item for item in scope['obligations']}
    dependencies = {key: active[key][-1]['dependencies'] if key in active else item.get('dependencies', [])
                    for key, item in items.items()}
    states = {}
    for key in _graph(dependencies):
        item = items[key]
        versions = active.get(key, [])
        frozen = versions[-1] if versions else {}
        receipts = [receipt for version in versions for receipt in version['receipts']]
        eligible = _current_receipts(receipts, frozen)
        admitted = [receipt for receipt in eligible if receipt['evidenceState'] == 'ADMITTED']
        failures = [receipt for receipt in receipts if receipt['decision'] == 'FAIL'
                    and receipt['pin'] not in corrected] + previous_failures.get(key, [])
        valid_failure = any(receipt['evidenceState'] in ('ADMITTED', 'EXPIRED', 'CLOCK_SKEW') or
                            receipt['evidenceState'] == 'HISTORICAL' and 'checks' in receipt for receipt in failures)
        prerequisites = frozen.get('prerequisites', item.get('prerequisites', []))
        waiting = [dep['id'] for dep in dependencies[key] if not (
            states[dep['id']]['status'] == 'PASS' or dep['kind'] == 'ORDER'
            and states[dep['id']]['status'] in ('FAIL', 'NOT_APPLICABLE'))]
        environment = frozen.get('evidencePolicy', {}).get('environment', item.get('environment'))
        status, why = 'NOT_VERIFIED', 'AWAITING_FREEZE' if not frozen else 'AWAITING_EVIDENCE'
        if valid_failure:
            status = 'FAIL'
            why = 'CONFLICT' if any(receipt['decision'] == 'PASS' for receipt in admitted) else 'ADMITTED_FAILURE'
        elif failures:
            why = 'UNRESOLVED_HISTORICAL_FAILURE'
        elif item['scopeStatus'] in ('DEFERRED', 'NOT_APPLICABLE'):
            status, why = item['scopeStatus'], item['reason']
        elif not bound:
            why = 'SCOPE_CANDIDATE_CHANGED'
        elif environment == 'PRODUCTION':
            status, why = 'BLOCKED', 'PRODUCTION_AUTHORITY_UNVERIFIED'
        elif any(pre['status'] != 'MET' for pre in prerequisites):
            status, why = 'BLOCKED', 'PREREQUISITES_OPEN'
        elif waiting:
            status, why = 'BLOCKED', 'DEPENDENCIES_OPEN'
        elif frozen.get('applicability', {}).get('status') == 'UNKNOWN':
            why = 'APPLICABILITY_UNKNOWN'
        elif admitted:
            status, why = 'PASS', 'ADMITTED_EVIDENCE'
        elif eligible:
            why = ('EVIDENCE_INVALIDATED' if any(receipt['evidenceState'] == 'INVALIDATED' for receipt in eligible)
                   else 'EVIDENCE_CLOCK_SKEW' if any(receipt['evidenceState'] == 'CLOCK_SKEW' for receipt in eligible)
                   else 'EVIDENCE_EXPIRED')
        elif frozen and not receipts:
            status, why = 'NOT_RUN', 'READY_NOT_ATTEMPTED'
        states[key] = dict(frozen, **item)
        _scope_row_metadata(states[key], record)
        states[key].update(target=target, status=status, reason=why, environment=environment,
                           required=item['scopeStatus'] == 'REQUIRED', prerequisites=prerequisites,
                           dependencies=dependencies[key], blockedBy=waiting, receipts=receipts,
                           admittedCount=len(admitted), admittedPins=[receipt['pin'] for receipt in admitted])
        if bound and key in plan_records:
            plan_record = plan_records[key]
            conditions = plan_record['scope']['frozenPlans'][key]
            states[key]['planFreeze'] = dict(conditions, pin=session.digest([plan_record['pin'], key]),
                                            reviewer=plan_record['reviewer'], frozenAt=plan_record['registeredAt'])
        history.extend(versions[:-1])

    required = sorted(key for key, item in states.items() if item['required'])
    required_states = [states[key] for key in required]
    statuses = {item['status'] for item in required_states}
    earlier = [receipt for key, failures in previous_failures.items() if key in required
               for receipt in failures]
    if legacy_failed or 'FAIL' in statuses or any('checks' in receipt for receipt in earlier):
        verdict = 'FAIL'
    elif bound and required and not earlier and all(states[key]['status'] == 'PASS' for key in required) and not any(
            item['reason'] == 'UNRESOLVED_HISTORICAL_FAILURE' for item in required_states):
        verdict = 'PASS'
    else:
        verdict = 'PARTIAL' if 'PASS' in statuses else 'NOT_VERIFIED'
    out = dict(candidate=target, verdict=verdict, obligations=list(states.values()), history=history,
               declaredRequired=required, openScope=not bound, admittedCount=sum(bool(row['admittedCount'])
                                                                                for row in states.values()),
               scope=dict(_scope_view(record), candidateBound=bound),
               scopeHistory=[_scope_view(entry, history=True) for entry in ledger[:-1]],
               scopeCaseChanges=_scope_case_changes(ledger, bound))
    if corrections:
        out['measurementCorrections'] = corrections
    if scope.get("findings"):
        receipts = {receipt["pin"]: receipt for row in [*states.values(), *history]
                    for receipt in row["receipts"]}
        origins = {proof["pin"]: row for row in rows for proof in row["proofs"]}
        out["findings"] = []
        for finding in scope["findings"]:
            original = receipts.get(finding["receipt"])
            require(original and original["decision"] == "FAIL")
            case = states[finding["obligation"]]
            links = finding.get("recurrences", [])
            latest = receipts[links[-1]["failure"]] if links else original
            reviewed = bool(original.get("checks")) and bool(latest.get("checks"))
            repair = missing = None
            pending = []
            if reviewed:
                first = origins[finding["receipt"]]
                compatible = lambda row: (
                    row["plan"]["obligation"]["id"] == finding["obligation"]
                    and row["plan"]["obligation"]["method"] == first["plan"]["obligation"]["method"]
                    and row["plan"]["obligation"]["scope"] == first["plan"]["obligation"]["scope"]
                    and row["plan"]["obligation"]["evidencePolicy"]["environment"] ==
                        first["plan"]["obligation"]["evidencePolicy"]["environment"]
                    and row["plan"]["obligation"]["objective"] == first["plan"]["obligation"]["objective"]
                    and row["plan"]["obligation"]["risk"] == first["plan"]["obligation"]["risk"]
                    and _same_contract(row["plan"]["oracle"], first["plan"]["oracle"])
                    and row["plan"]["steps"] == first["plan"]["steps"])
                candidates = [receipt for receipt in receipts.values()
                              if receipt["decision"] == "PASS"
                              and receipt["candidate"] != latest["candidate"]
                              and _instant(receipt["observedAt"]) > _instant(latest["observedAt"])
                              and compatible(origins[receipt["pin"]])]
                candidates.sort(key=lambda receipt: (_instant(receipt["observedAt"]), receipt["pin"]), reverse=True)
                for candidate in candidates:
                    # A later conflict does not erase an earlier repair. A pass
                    # after failure on the very same revision cannot establish one.
                    if any(r["decision"] == "FAIL" and r["candidate"] == candidate["candidate"]
                           and _instant(r["observedAt"]) <= _instant(candidate["observedAt"])
                           and compatible(origins[r["pin"]]) for r in receipts.values()):
                        continue
                    if not candidate.get("checks"):
                        missing = candidate
                        break
                    repair = candidate
                    break
            if repair:
                policy = origins[repair["pin"]]["plan"]["obligation"]["evidencePolicy"]
                age = (now - _instant(repair["observedAt"])).total_seconds()
                pending = [r["pin"] for r in receipts.values() if r["candidate"] == target
                           and r["decision"] == "FAIL" and r.get("checks") and r["pin"] not in corrected
                           and _instant(r["observedAt"]) > _instant(repair["observedAt"])
                           and compatible(origins[r["pin"]])]
                validity = ("CLOCK_SKEW" if age < 0 else "STALE" if age > policy["maxAgeSeconds"] else
                            "SUPERSEDED" if repair["candidate"] != target else "VALID")
                applies = bound and repair["candidate"] == target and validity == "VALID" and not pending and (
                    repair["pin"] in case["admittedPins"])
                reason = ("ADMITTED_REPAIR" if applies else "LATER_CONFLICT_PENDING_ATTRIBUTION" if pending else
                          "SCOPE_CANDIDATE_CHANGED" if not bound or
                          repair["candidate"] != target else "REPAIR_NOT_ADOPTED" if validity == "VALID"
                          else "REPAIR_EVIDENCE_" + validity)
            elif missing:
                validity, applies, reason = "UNVERIFIABLE", False, "RESTORE_REPAIR_ORIGINALS"
            else:
                validity, applies, reason = None, False, "NO_CONFIRMED_REPAIR"
            out["findings"].append(dict(
                finding, caseId=case["case"]["id"], candidate=original["candidate"],
                state="RESOLVED" if repair else "OPEN" if reviewed and not missing else "REVIEW_REQUIRED",
                pendingFailurePins=pending, unverifiedRepairReceipt=missing["pin"] if missing else None,
                recurrenceStatus=("CONFIRMED" if links else
                                  "NEEDS_REVIEW" if pending else "NO_CONFIRMED_RECURRENCE"),
                repairReceipt=repair["pin"] if repair else None,
                repairCandidate=repair["candidate"] if repair else None,
                repairObservedAt=repair["observedAt"] if repair else None,
                repairEvidenceValidity=validity,
                currentApplicability="APPLICABLE" if applies else "UNKNOWN",
                currentApplicabilityReason=reason))
    # A confirmed root cause is registered once, even for many failing data rows.
    for finding in out.get('findings', []):
        for pin in [finding['receipt'], *(link['failure'] for link in finding.get('recurrences', []))]:
            receipt = receipts[pin]
            require(receipt['failureKind'] in ('UNCLASSIFIED', 'SUSPECTED_PRODUCT_DEFECT'))
            if receipt.get('checks'):
                receipt['findingId'] = finding['id']
    if 'professional' in scope:
        out['professional'] = _professional_view(scope, states, bound)
        inventories = (out['professional']['requirements'], out['professional']['coreRisks'])
        if out['verdict'] == 'PASS' and any(
                not inventory['confirmedComplete'] or
                any(entry['status'] != 'PASS' for entry in inventory['items'])
                for inventory in inventories):
            out['verdict'] = 'PARTIAL'
    if action:
        out['action'] = action
    return out


def project(state, target, request, design, reviewer, current, *, operator,
            freeze=None, verify=None, register_scope=None, legacy_failed=False, review_witness=None,
            evidence_folder=None):
    """Validate before changing the in-memory document; the caller owns the Mission lock and save."""
    require(sum(value is not None for value in (freeze, verify, register_scope)) <= 1)
    rows = state.get('businessObligations', [])
    ledger = _scope_ledger(state, request)
    scopes = {record['pin']: record for record in ledger}
    now = session.datetime.now(timezone.utc)
    require(len(rows) <= 64)
    challenges = set()
    for row in rows:
        anchor = row['anchor']
        require(anchor['request'] == request and anchor['operator'] == operator
                and anchor['planDigest'] == session.digest(row['plan']))
        if 'scopePin' in anchor:
            require(anchor['scopePin'] in scopes)
            _freeze_in_scope(dict(anchor=dict(anchor), plan=row['plan']), scopes[anchor['scopePin']])
        challenge = session.digest(anchor)
        require(challenge not in challenges)
        challenges.add(challenge)
    for record in ledger:
        for _ in _scope_reuse(record['scope'], rows):
            pass
    def view(action=None, after=None):
        return _scoped_project(rows, ledger if after is None else after, target, design, current, now, action,
                               legacy_failed=legacy_failed, evidence_folder=evidence_folder)

    if freeze is None and verify is None and register_scope is None:
        return view(), False

    require(operator != reviewer and current(clean=True) == target)
    if register_scope is not None:
        registered, changed = _register(register_scope, ledger, rows, target, request, design, reviewer, now,
                                        review_witness, current, evidence_folder=evidence_folder)
        after = [*ledger, registered] if changed else ledger
        require(len(after) <= 64)
        action = dict(status='REGISTERED' if changed else 'UNCHANGED', pin=registered['pin'],
                      revision=registered['scope']['revision'])
        result = view(action, after)
        if changed:
            state['scopeLedger'] = after
        return result, changed

    action, changed = {}, False
    if freeze is not None:
        pending = _freeze(freeze, target, request, design, reviewer, operator, current, now)
        if ledger:
            _freeze_in_scope(pending, ledger[-1])
        identity = pending['plan']['obligation']['id']
        revision = pending['plan']['obligation']['revision']
        matches = [row for row in rows if row['plan']['obligation']['id'] == identity]
        prior = matches[-1] if matches else None
        previous_revision = prior['plan']['obligation']['revision'] if prior else 0
        if revision == previous_revision and prior is not None:
            require(_same_contract(prior['plan'], pending['plan']))
            previous, following = prior['anchor'], pending['anchor']
            if previous['target'] == target:
                require(previous['design'] == design and previous['source'] == following['source']
                        and previous['script']['sha256'] == following['script']['sha256']
                        and previous.get('sourceArtifact', {}).get('sha256') ==
                        following.get('sourceArtifact', {}).get('sha256'))
                age = (now - _instant(previous['frozenAt'])).total_seconds()
                if (previous.get('scopePin') == following.get('scopePin') and previous['reviewer'] == reviewer
                        and 0 <= age <= pending['plan']['obligation']['evidencePolicy']['maxAgeSeconds']):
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
            if evidence_folder is not None:
                # Preserve the exact reviewed script before either actor starts.
                anchor = pending['anchor']
                session.retain_evidence(evidence_folder, anchor, [anchor['script']])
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
        if ledger:
            require('scopePin' in anchor and _live_scope_row(selected, ledger, ledger[-1]['scope']['target'] == target
                                    and ledger[-1]['scope']['design'] == design))
        before = view()
        entry = next(row for row in before['obligations'] if row['id'] == identity)
        require(not entry['blockedBy'] and all(pre['status'] == 'MET' for pre in obligation['prerequisites']))
        if obligation['evidencePolicy']['environment'] != 'ISOLATED':
            raise ValueError('OBLIGATION_PRODUCTION_UNADMITTED')
        existing = next((proof for proof in selected['proofs'] if proof['receipt'] == session.digest(value)), None)
        if existing:
            require(any(receipt['pin'] == existing['pin'] and receipt['evidenceState'] in ('ADMITTED', 'EXPIRED', 'CLOCK_SKEW')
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
            if evidence_folder is not None:
                sources = [anchor['script'], *_proof_refs(admission['proof'])]
                if 'sourceArtifact' in anchor:
                    sources.append(anchor['sourceArtifact'])
                session.retain_evidence(evidence_folder, anchor, sources)
            updated = dict(selected, proofs=[*selected['proofs'], admission])
            rows = [updated if row is selected else row for row in rows]
            changed = True
        action = dict(status='ADMITTED' if changed else 'UNCHANGED', id=identity, revision=obligation['revision'],
                      challenge=value['challenge'], pin=admission['pin'], decision=admission['decision'])

    result = view(action)
    if changed:
        state['businessObligations'] = rows
    return result, changed


def require_shareable_library_text(value):
    # The owner still reviews the exact preview. Block obvious private references
    # before they can enter the project library, even with approval.
    unsafe = (r'(?i)(?:file:|https?://|(?:^|[\s"=(])(?:/|~|[a-z]:\\|\.\./)|'
              r'\b(?:password|secret|authorization|api[_-]?key|access[_-]?token)\s*[:=]|'
              r'\b(?:bearer\s+|sk-|ghp_|github_pat_|mission-[0-9a-f]{24})|-----BEGIN |'
              r'[\w.+-]+@[\w.-]+\.[a-z]{2,}|[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})')
    require(not re.search(unsafe, session.wire(value).decode()))


def library_projection(state, request, design, reviewers, portable_case=None):
    """Produce a reviewable summary without dereferencing any evidence or runner."""
    # Stored records must be inline. The interactive registration parser also
    # accepts file paths, which are never valid references inside a saved ledger.
    require(all(type(r) is dict and type(r.get('scope')) is dict for r in state.get('scopeLedger', [])))
    ledger = _scope_ledger(state, request)
    require(ledger and all(r['reviewer'] in reviewers and r['scope']['design'] == design for r in ledger))
    record = ledger[-1]
    scope = record['scope']
    require('reviewWitness' in record and 'professional' in scope)
    inventories = {kind: {e['id']: e for e in scope['professional'][kind]['items']}
                   for kind in ('requirements', 'coreRisks')}
    cases = []
    for item in scope['obligations']:
        identity = item['id']
        conditions = scope.get('frozenPlans', {}).get(identity)
        if not conditions:
            continue
        definition = item['definition']
        # Exclude raw test data, paths, source references, literal oracle values,
        # user identities, commands and observations. Their digests distinguish
        # non-equivalent definitions without transferring those fields.
        fields = ('businessTitle', 'expected', 'purpose', 'priority', 'primaryTestType')
        case = {key: definition[key] for key in fields}
        case.update(id=item['case']['id'], objective=item['objective'], risk=item['risk'],
                    method=item['method'], environment=item['environment'], steps=item['steps'],
                    requirements=[inventories['requirements'][k]['title'] for k in definition['requirementIds']],
                    risks=[inventories['coreRisks'][k]['title'] for k in definition['coreRiskIds']],
                    prerequisites=[p['name'] for p in item['prerequisites']],
                    evidenceRequirements=item['evidenceRequirements'], **conditions)
        mapping = {key: definition[key] for key in ('requirementChecks', 'riskChecks') if key in definition}
        semantics = [case, definition['data'], item['oracle'], item['dependencies'],
                     definition['requirementIds'], definition['coreRiskIds']]
        if mapping:
            semantics.append(mapping)
        semantic = session.digest(semantics)
        asset = definition.get('executableRef')
        if asset and (not re.fullmatch(r'[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*', asset)
                      or any(p.startswith('.') for p in asset.split('/'))):
            asset = None
        defects = [dict(title=f['title'], cause=f['cause'], recurrenceCount=len(f.get('recurrences', ())))
                   for f in scope.get('findings', ()) if f['obligation'] == identity]
        case.update(version=definition['version'], definitionDigest=semantic, executableRef=asset,
                    historicalFindings=defects, scopeStatus=item['scopeStatus'],
                    reviewConstraints=dict(dependencyCount=len(item['dependencies']),
                                           openPrerequisites=[p['name'] for p in item['prerequisites']
                                                              if p['status'] != 'MET']))
        if portable_case is not None and item['case']['id'].casefold() == portable_case.casefold():
            require(item['environment'] == 'ISOLATED' and case['executableRef'])
            case['portable'] = dict(data=definition['data'], oracle=item['oracle'],
                                    rules=[inventories['requirements'][k] for k in definition['requirementIds']],
                                    dependencies=item['dependencies'], **mapping)
        cases.append(case)
    require(cases and (portable_case is None or sum(
        'portable' in case for case in cases) == 1))
    require_shareable_library_text(cases)
    return dict(candidate=scope['target']['commit'], scopePin=record['pin'], revision=scope['revision'],
                registeredAt=record['registeredAt'], cases=cases, omitted=len(scope['obligations'])-len(cases))


def library_definition_key(row):
    return row['id'].casefold(), row['version'], row['definitionDigest']


def library_cases(shares, retirements=()):
    """Group independently registered definitions. Conflicts have no chosen winner."""
    retired = {library_definition_key(row): row for row in retirements}
    groups = {}
    for ref, share in shares.items():
        for raw in share['cases']:
            versions = groups.setdefault(raw['id'].casefold(), {})
            key = raw['version'], raw['definitionDigest']
            entry = versions.setdefault(key, dict(raw, sources=[]))
            entry['sources'].append(dict(source=ref, candidate=share['candidate'], scopePin=share['scopePin'],
                                         registeredAt=share['registeredAt'], approvedAt=share['approvedAt'],
                                         executableRef=raw['executableRef'], historicalFindings=raw['historicalFindings'],
                                         scopeStatus=raw['scopeStatus']))
            if 'reviewConstraints' in raw:
                entry['sources'][-1]['reviewConstraints'] = raw['reviewConstraints']
    result = []
    for versions in groups.values():
        keys = sorted(versions)
        numbers = [v for v, _ in keys]
        # Do not infer a valid successor from a skipped parent, a collision, or
        # a runner-only change passed off as a new definition.
        conflict = numbers[0] != 1 or any(b != a + 1 or before == after
                                          for (a, before), (b, after) in zip(keys, keys[1:]))
        ordered = []
        for key in keys:
            row = versions[key]
            # Assets and defect history belong to their actual source revision.
            for field in ('executableRef', 'historicalFindings', 'scopeStatus', 'reviewConstraints'):
                row.pop(field, None)
            row['sources'].sort(key=lambda r: (r['registeredAt'], r['source']))
            if decision := retired.get(library_definition_key(row)):
                require(len(row['sources']) == 1 and all(
                    row['sources'][0][key] == decision[key] for key in ('source', 'scopePin', 'candidate')))
                row['retirement'] = {k: decision[k] for k in ('basis', 'reason', 'approvedAt')}
            ordered.append(row)
        latest = ordered[-1]
        status = ('NEEDS_REVIEW' if conflict else 'RETIRED' if 'retirement' in latest else
                  'UPDATED' if len(ordered) > 1 else
                  'REUSED' if len(latest['sources']) > 1 else 'NEW')
        result.append(dict(id=latest['id'], lifecycle=status, versions=ordered,
                           selectedVersion=None if status in ('NEEDS_REVIEW', 'RETIRED') else latest['version'],
                           applicability='HISTORICAL_ONLY' if status == 'RETIRED' else 'REVIEW_REQUIRED',
                           evidence='NOT_VERIFIED'))
    return sorted(result, key=lambda c: (('P00', 'P0', 'P1', 'P2').index(c['versions'][-1]['priority']),
                                         c['id'].casefold()))
