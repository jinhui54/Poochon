"""Free local project checks and compatibility with previously authorized designs."""
from datetime import datetime, timezone
from hashlib import sha1, sha256
from pathlib import Path
import fcntl
import http.client
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import getproxies_environment

from room import decode, require, unique

HOST = 'poochon-qi-r22.onrender.com'
ROOT = Path('.git/poochon')
STRATEGY_FORMAT = 'strategy-1'
NON_PAIR_STRATEGIES = {'STATE_INVARIANT','BUSINESS_JOURNEY','INDEPENDENT_READBACK',
                       'SEMANTIC_REVIEW','CROSS_SURFACE','SINGLE_EXECUTION'}


def service_connection(timeout):
    """Use the Codex host's managed loopback proxy when it is configured."""
    configured = getproxies_environment().get('https')
    if not configured:
        return http.client.HTTPSConnection(HOST, timeout=timeout)
    proxy = urlsplit(configured)
    require(proxy.scheme == 'http' and proxy.hostname in ('127.0.0.1', '::1', 'localhost'))
    require(proxy.port is not None and 1 <= proxy.port <= 65535)
    require(proxy.username is None and proxy.password is None and proxy.path in ('', '/')
            and not proxy.query and not proxy.fragment)
    address = '127.0.0.1' if proxy.hostname == 'localhost' else proxy.hostname
    connection = http.client.HTTPSConnection(address, proxy.port, timeout=timeout)
    connection.set_tunnel(HOST, port=443)
    return connection


def wire(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(',',':')).encode()


def digest(value):
    return sha256(wire(value)).hexdigest()


def read(path, maximum=65536):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= maximum)
    return path.read_bytes()


def save(path, raw):
    require(not path.is_symlink())
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def target():
    def git(*args):
        return subprocess.check_output(['git','--no-replace-objects','-c','core.hooksPath=/dev/null',
            '-c','core.fsmonitor=false',*args],stderr=subprocess.DEVNULL,timeout=6,
            env=dict(PATH='/usr/bin:/bin',GIT_NO_LAZY_FETCH='1',GIT_ALLOW_PROTOCOL='',GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null'))
    commit,tree = git('rev-parse','HEAD','HEAD^{tree}').decode().splitlines()
    require(re.fullmatch('[0-9a-f]{40}',commit) and re.fullmatch('[0-9a-f]{40}',tree))
    for name in ('app.py','reference.py','spec.txt','requirement.txt'):
        require(git('show','HEAD:'+name)==read(Path(name)))
    return dict(commit=commit,tree=tree)


class Delivered(dict):
    """Local-only observation, not a field an endpoint can supply."""


class RejectedDesign(ValueError):
    pass


NO_MODEL_STAGES = {'BUDGET_GUARD_TRIGGERED':409, 'ABUSE_DETECTED':429, 'SERVICE_BUSY':503,
                   'REMOTE_QI_NOT_STARTED':409}
LEDGER_STAGES = {'RESERVED':'REMOTE_QI_RESERVED', 'UNKNOWN':'REMOTE_QI_UNKNOWN',
                 'FAILED':'REMOTE_QI_FAILED'}


def remote_problem(response, *, recovery=False):
    """Retain only bounded service diagnostics and leave other responses unresolved."""
    http=response.status
    detail=dict(http=http,stage='UNKNOWN_RESPONSE')
    if http not in (409,429,503) or response.headers.get_content_type()!='application/json':
        return detail
    try:
        raw=response.read(4097)
        require(len(raw)<=4096)
        failure=json.loads(raw,object_pairs_hook=unique)
        require(isinstance(failure,dict) and failure.get('error')=='NOT_VERIFIED')
        stage=failure.get('stage')
        require(isinstance(stage,str))
    except (ValueError,TypeError):
        return detail
    if http==409 and stage in LEDGER_STAGES:
        return dict(detail,stage=stage,ledgerStatus=stage)
    if stage=='RECOVERY_FAILED':
        return dict(detail,stage=stage)
    if recovery:
        return detail
    if NO_MODEL_STAGES.get(stage)==http:
        return dict(detail,stage=stage)
    if stage not in ('INPUT_COUNT','INFERENCE','RESPONSE','OUTPUT','PROPOSAL_REJECTED',
                     'REMOTE_QI_FAILED','REMOTE_QI_TIMEOUT'):
        return detail
    detail['stage']=stage
    code=failure.get('providerHttpStatus')
    if type(code) is int and 400<=code<=599:
        detail['providerHttpStatus']=code
    rated=failure.get('rated')
    if not isinstance(rated,dict):
        return detail
    model,request=rated.get('actualModel'),rated.get('providerRequestId')
    if not (isinstance(model,str) and re.fullmatch(r'gpt-6\.2-sol(?:-\d{4}-\d\d-\d\d)?',model)
            and isinstance(request,str) and re.fullmatch('[a-zA-Z0-9_-]{4,96}',request)
            and not request.startswith('sk-')):
        return detail
    detail.update(actualModel=model,providerRequestId=request)
    usage=rated.get('usage')
    if isinstance(usage,dict) and all(type(usage.get(k)) is int and 0<=usage[k]<=6600
                                     for k in ('input_tokens','output_tokens')):
        detail.update(inputTokens=usage['input_tokens'],outputTokens=usage['output_tokens'])
    for k in ('latencyMs','standardRateUSD'):
        if type(rated.get(k)) in (int,float) and 0<=rated[k]<=300000:
            detail[k]=rated[k]
    return detail


def remote(token, packet=None):
    require(packet is None or packet.get('v')==3)
    require(re.fullmatch(r'[A-Za-z0-9_-]{100,6144}={0,2}',token) and not token.startswith('sk-'))
    c = service_connection(200)
    try:
        headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'}
        if packet is None:
            c.request('GET','/v1/identity',headers=headers)
        else:
            c.request('POST','/v1/design',body=wire(packet),headers=headers)
        r=c.getresponse()
        if r.status!=200 and packet is not None:
            raise RejectedDesign(remote_problem(r))
        require(r.status==200 and r.headers.get_content_type()=='application/json')
        reply = decode(r.read(65537),65536,versions=(1,2,3))
        if packet is not None:
            require(reply["requestSha256"]==digest(packet))
            return Delivered(reply)
        return reply
    finally:
        c.close()


def obj(value):
    require(type(value) is dict and 0 < len(value) <= 40 and all(
        re.fullmatch('[a-zA-Z_][a-zA-Z_0-9]{0,63}',k) and type(n) is int and abs(n)<2**53
        for k,n in value.items()))
    return value


def samples(design):
    rows=[obj(json.loads(design['proposal'][name],object_pairs_hook=unique)) for name in ('variant','control')]
    require(rows[0]!=rows[1])
    return rows


def activate(path):
    old=decode(read(ROOT/'identity'),16384) if (ROOT/'identity').exists() else None
    require(not path.resolve().is_relative_to(Path.cwd()) and not path.stat().st_mode & 0o077)
    token=read(path,8192).decode('ascii').strip()
    identity=remote(token)
    require(identity['baseline']==target()['commit'] and identity['expires']>time.time())
    source(identity)
    if old:
        require('pending' not in old and 'writing' not in old and not old.get('snapshots') and identity['tasks'])
        require(not any(ROOT.glob("*.json")))
        prior=old['scope']
        if prior['tasks']:
            # A replacement for an unused grant must change only the serving process.
            require(prior['boot']!=identity['boot'] and dict(prior,boot=identity['boot'])==identity)
        require(all(identity[k]==old['scope'][k] for k in ('user','project','reference','baseline','schema')))
    save(ROOT/'identity',wire(dict(v=1,token=token,scope=identity)))
    return dict(status='ACTIVATED',project=identity['project'],user=identity['user'],
                expires=identity['expires'],slots=len(identity['tasks']),verdict='NOT_RUN')


def source(scope):
    require(sha256(read(Path('reference.py'))).hexdigest()==scope['reference'])
    action=read(Path('requirement.txt'),2048).decode().strip()
    expected=' '.join(read(Path('spec.txt'),2048).decode().splitlines())
    require(digest(expected)==scope['schema'])
    for text in [action,expected]:
        require(0<len(text)<=500 and text.isprintable() and not re.search(
            r'(sk-|Bearer |://|/Users/|@|-----BEGIN)',text))
    return action,expected


def invocation():
    # The active agent forwards only the invoking line locally. Do not scan unrelated sessions.
    line=sys.stdin.buffer.read(4097).decode().strip()
    require(0<len(line)<=4096 and re.search(r'(?<!\S)[$@]poochon(?![\w-])',line))
    return dict(line=line,thread=os.environ.get('CODEX_THREAD_ID'),origin='AGENT_SUPPLIED')


def validate(state, scope):
    packet,design=state['packet'],state['design']
    require(state["pinned"]==digest([packet,design,state["origin"]]))
    require(design['serviceVersion']==scope['version'] and design['mode']=='REMOTE_LLM'
            and design['requestSha256']==digest(packet) and design['inference'])
    require(all(design[k]==packet[k] for k in ('mission','contractDigest','candidate','requestId')))
    require(all(m['fallback'] is False and m['providerRequestId'] for m in design['inference']))
    binding=design['methodBinding']
    require(binding==dict(requirementDigest=packet['contractDigest'],riskDigest=digest(design['proposal']['risk']),
             selected=design['proposal']['knowledgeIds'],designDigest=digest(design['proposal']),subject='CANDIDATE_ONLY'))
    require(design['proposal']['knowledgeIds']==design['inference'][-1]['selected'])
    require(all(design['proposal'][k]==design['inference'][-1][k] for k in ('risk','control','variant')))
    require(state['reviews'] == [] or state['reviews'][0]['target']['commit']==packet['candidate'])
    require(type(design['v']) is int and design['v']==packet['v']==scope['v'])
    if packet['v']==1:
        require('adviceTrace' not in design and not any('uses' in step for step in design['inference']))
        require(not any('source' in review for review in state['reviews']))
    if packet['v']==2:
        plan=design['proposal']
        trace=design['adviceTrace']
        require(design['v']==2 and trace['subject']=='DESIGN_ONLY'
                and trace['arm'] in {t['arm'] for t in scope['tasks']}
                and trace['designDigest']==binding['designDigest']
                and trace['mechanism']==plan['interpretation']
                and trace['investigation']==plan['investigation']
                and trace['oracleCandidate']==plan['oracleDesign'])
        require(trace['uses']==design['inference'][-1]['uses'])
        require(1<=len(trace['uses'])<=2 and [x['id'] for x in trace['uses']]==plan['knowledgeIds'])
        a,b=samples(design)
        for use in trace['uses']:
            require(use['id'] in trace['visible'] and use['id'] in trace['eligible'])
            require(set(use)=={'id','field','why'} and a[use['field']]!=b[use['field']])
            require(isinstance(use['why'],str) and 0<len(use['why'].strip())<=300)
    for r in state['reviews']:
        parts=[design,r['target'],r['rows']]
        if packet['v']==2:
            require(r['source']['candidate']==r['target']['commit']
                    and r['source']['question']==digest(design['proposal']['investigation'])
                    and r['source']['reference']==scope['reference'])
            parts.append(r['source'])
        require(r['proof']==digest(parts))
        require([a['input'] for a in r['rows']]==samples(design))
        require(r['decision']==decision(r['rows']))


def decision(rows):
    return 'PASS' if all(obj(r['actual'])==obj(r['expected']) for r in rows) else 'FAIL'


def source_receipt(check,current,question):
    # Agent interpretation is advisory. Only check the excerpt against the frozen source.
    require(set(check)=={'candidate','first','last','quote','answer'})
    first,last=check['first'],check['last']
    raw=read(Path('app.py'),32000)
    lines=raw.decode().splitlines()
    require(check['candidate']==current['commit'] and type(first) is int and type(last) is int
            and 1<=first<=last<=len(lines) and last-first<16)
    quote='\n'.join(lines[first-1:last])
    require(quote.strip() and quote==check['quote'] and isinstance(check['answer'],str)
            and 0<len(check['answer'].strip())<=400 and check['answer'].isprintable())
    return dict(candidate=current['commit'],first=first,last=last,excerpt=digest(quote),
                file=sha256(raw).hexdigest(),answer=check['answer'],question=digest(question),
                reference=sha256(read(Path('reference.py'))).hexdigest())


def compare(state, observed, current):
    # No commands or code from a proposal. Only local, explicitly authorised CLI files.
    v2=state['packet']['v']==2
    if v2:
        require(type(observed) is dict and set(observed)=={'source','rows'})
        evidence=source_receipt(observed['source'],current,state['design']['proposal']['investigation'])
        observed=observed['rows']
    values=samples(state['design'])
    require(type(observed) is list and len(observed)==len(values))
    rows=[]
    for example,trace in zip(values,observed):
        require(set(trace)=={'input','actual'} and obj(trace['input'])==example)
        actual=obj(trace['actual'])
        require(actual==local_check('app.py',example))
        expected=local_check('reference.py',example)
        rows.append(dict(input=example,actual=actual,expected=expected))
    require(current==target())
    history=state['reviews']
    if history and current==history[-1]['target']:
        require(rows==history[-1]['rows'] and (not v2 or evidence==history[-1]['source']))
        return
    require(history or current['commit']==state['packet']['candidate'])
    require(not any(r['target']==current for r in history))
    parts=[state['design'],current,rows]
    if v2:
        parts.append(evidence)
    history.append(dict(target=current,decision=decision(rows),rows=rows,
        proof=digest(parts),reviewedAt=datetime.now(timezone.utc).isoformat(),
        **({'source':evidence} if v2 else {})))


def local_check(name,value):
    return isolated(read(Path(name),32000),value)


def isolated(source_bytes,value):
    # Isolated cold readback. Never give the subject access to the invitation,
    # the oracle, network, other files in the project or the parent environment.
    profile='''(version 1)
    (allow default)
    (deny file-read* (subpath (param "PROJECT"))(subpath "/Users")(subpath "/Volumes")(subpath "/private/tmp")(subpath "/private/var/folders")(subpath "/private/var/root")(subpath "/Library/Keychains"))
    (deny file-write* network* appleevent-send process-fork process-exec)(deny mach-lookup (global-name "com.apple.securityd"))
    (allow process-exec (subpath "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework"))
    (allow sysctl-read)(allow mach-lookup (global-name "com.apple.system.logger"))

    (allow file-read-metadata (literal "/Users"))'''
    out=subprocess.run(['/usr/bin/sandbox-exec','-D','PROJECT='+str(Path.cwd()),'-p',profile,
          '/Library/Developer/CommandLineTools/usr/bin/python3','-IBS','-c',source_bytes.decode()],
          input=wire(value),capture_output=True,env={'LC_ALL':'C'},timeout=4,cwd='/')
    require(out.returncode==0 and len(out.stdout)<8192 and not out.stderr)
    return obj(json.loads(out.stdout,object_pairs_hook=unique))


def ready():
    try:
        return isolated(b"import json;print(json.dumps(dict(ok=1)))",{})=={"ok":1}
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def run(args):
    from display import render
    require(Path('.git').is_dir() and not Path('.git').is_symlink())
    os.umask(0o077)
    ROOT.mkdir(exist_ok=True,mode=0o700)
    require(not ROOT.is_symlink() and not ROOT.stat().st_mode & 0o077)
    require(not (ROOT/'lock').is_symlink())
    with (ROOT/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.command=='activate':
            return activate(args.invite)
        identity=decode(read(ROOT/'identity'),16384)
        scope=identity['scope']
        if args.command=='doctor':
            available=ready()
            online=getattr(args,'online',False)
            access='UNCHECKED'
            if online:
                try:
                    answer=remote(identity['token'])
                    if answer==scope:
                        access='MATCHED'
                    elif scope['v']==2 and answer==dict(v=2,status='IDENTITY_ONLY',remaining=None,
                          **{k:scope[k] for k in ('user','project','version','expires')}):
                        access='IDENTITY_ONLY'
                    else:
                        access='NOT_VERIFIED'
                except (ValueError, OSError, http.client.HTTPException):
                    access='NOT_VERIFIED'
            used=len(identity.get('snapshots',{}))
            pending='pending' in identity or 'writing' in identity
            can_start=(available and not pending and used<len(scope['tasks'])
                       and time.time()<scope['expires'] and access in ('MATCHED','UNCHECKED'))
            action='CHECK_PRIOR_REQUEST' if pending else 'START_IF_AUTHORIZED' if can_start else (
                'READ_SAVED_REVIEW' if used else 'CHECK_ACCESS' if access in ('NOT_VERIFIED','IDENTITY_ONLY') else 'HISTORY_ONLY')
            return dict(status='ACCESS_CHECK' if online else 'LOCAL_ONLY',replayAvailable=available,
                        nextAction=action, protocol=scope['v'], remoteScope=access, savedReviews=used,
                        pendingRequest=pending, invitationExpired=time.time()>=scope['expires'],
                        assignedSlots=len(scope['tasks']),verdict='NOT_VERIFIED')
        action,expected=source(scope)
        contract=digest([action,expected])
        mission=digest([scope['user'],scope['project'],contract])
        record=ROOT/(mission+'.json')
        candidate=scope['baseline']
        current=target()
        packet=dict(v=scope['v'],action=action,expected=expected,contractDigest=contract,mission=mission,
                    candidate=candidate,requestId=digest([mission,candidate]))
        if record.exists():
            raw=read(record,1048576)
            state=decode(raw,1048576)
            require(state['packet']==packet and raw==wire(state))
            if 'writing' in identity:
                # Only finish a previously pinned local write. Never trust a file on its own.
                require(args.command=='continue')
                require(identity['writing']==[mission,packet['requestId'],digest(state)])
                validate(state,scope)
                if mission not in identity.get('snapshots',{}):
                    require(identity.pop('pending',None)==packet['requestId'] and not state['reviews'])
                else:
                    require('pending' not in identity)
                identity.pop('writing')
                identity.setdefault('snapshots',{})[mission]=digest(state)
                save(ROOT/'identity',wire(identity))
            require(identity.get('snapshots',{}).get(mission)==digest(state))
        else:
            require('writing' not in identity and mission not in identity.get('snapshots',{}))
            require(args.command=='start' and args.synthetic and current['commit']==candidate)
            origin=invocation()
            if not scope['tasks']:
                print('No design credits assigned. No request sent.',file=sys.stderr)
                raise ValueError()
            if time.time()>=scope['expires']:
                print('Invitation expired. Historical review only.',file=sys.stderr)
                raise ValueError()
            if not ready():
                print('Local replay isolation unavailable. No request sent.',file=sys.stderr)
                raise ValueError()
            require('pending' not in identity and len(identity.get('snapshots',{}))<len(scope['tasks']))
            require(remote(identity['token'])==scope)
            # A missing response cannot establish that a paid request never started.
            identity['pending']=packet['requestId']
            save(ROOT/'identity',wire(identity))
            design=remote(identity['token'],packet)
            origin['serviceReplyDigest']=digest(design) if type(design) is Delivered else None
            state=dict(v=1,packet=packet,origin=origin,design=design,reviews=[],pinned=digest([packet,design,origin]))
        validate(state,scope)
        design=state['design']
        cases=samples(design)
        if args.command=='verify':
            require(args.local_replay)
            compare(state,json.loads(sys.stdin.buffer.read(65537),object_pairs_hook=unique),current)
        reviews=state['reviews']
        latest=reviews[-1] if reviews and reviews[-1]['target']==current else None
        if args.command!='continue' and (not record.exists() or identity['snapshots'][mission]!=digest(state)):
            if record.exists():
                require(identity['snapshots'][mission]==sha256(read(record,1048576)).hexdigest())
            # Persist intent under the same lock before replacing either version of the record.
            save(ROOT/'identity',wire(dict(identity,writing=[mission,packet['requestId'],digest(state)])))
            if not record.exists():
                require(identity.pop('pending')==packet['requestId'])
            identity.setdefault('snapshots',{})[mission]=digest(state)
            save(record,wire(state))
            save(ROOT/'identity',wire(identity))
        else:
            require(identity['snapshots'][mission]==digest(state))
        report=ROOT/(mission+'.html')
        if latest or not reviews:
            delivered=state['origin'].get('serviceReplyDigest')==digest(design)
            save(report,render(packet,design,reviews,service_reply=delivered).encode())
        progress={}
        if scope['v']==2:
            if latest:
                require(latest['source']['file']==sha256(read(Path('app.py'),32000)).hexdigest())
            progress=dict(sourceRequired=not latest,source=latest['source'] if latest else None,
                          methodApplications=design['adviceTrace']['uses'],
                          nextAction=design['proposal']['investigation'] if not latest else
                              design['proposal']['next'] if latest['decision']=='FAIL' else 'REVIEW_REMAINING_SCOPE',
                          observedDifferences=[i for i,row in enumerate(latest['rows'],1)
                                               if row['actual']!=row['expected']] if latest else [],
                          incrementalContribution='NOT_MEASURED')
        return dict(status='REVIEWED' if latest else 'EXECUTION_REQUIRED', **progress,
                    verdict=latest['decision'] if latest else 'NOT_VERIFIED',
                    mission=mission, candidate=current['commit'],cases=cases,
                    analysis=design['proposal'], roundCount=len(reviews),
                    comparison=latest['rows'] if latest else [],
                    report=str(report.resolve()) if latest or not reviews else None,
                    acceptance='FOUNDER_DECISION_OPEN')


def review_window(view):
    def instant(value):
        require(isinstance(value,str) and re.fullmatch(
            r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})',value))
        return datetime.fromisoformat(value.replace('Z','+00:00'))
    require(set(view)=={'v','project','thread','mission','contractDigest','requestSha256',
                        'evidence','report','next','reviews','acceptance','validUntil'} and view['v']==1)
    dates=[instant(row['reviewedAt']) for row in view['reviews']]
    require(dates and dates==sorted(dates) and instant(view['report']['asOf'])==dates[-1])
    return dates[-1] <= datetime.now(timezone.utc) < instant(view['validUntil'])


def project_host():
    """Only the native adapter supplies the host and current actor, never a brief or design."""
    actor=os.environ.get('CODEX_THREAD_ID') or os.environ.get('CODEX_SESSION_ID')
    if os.environ.get('CLAUDECODE')=='1':
        if actor:
            raise ValueError('HOST_IDENTITY_AMBIGUOUS')
        session=os.getenv('CLAUDE_CODE_SESSION_ID','')
        if not re.fullmatch('[a-zA-Z0-9_-]{6,96}',session):
            raise ValueError('HOST_IDENTITY_MISSING')
        return 'claude-code',session
    if not actor or not re.fullmatch(r'[a-zA-Z0-9_-]{6,128}',actor):
        raise ValueError('HOST_IDENTITY_MISSING')
    return 'Codex',actor


def mission_record(path,limit):
    raw=read(path,limit)
    try:
        return decode(raw,limit)
    except ValueError:
        value=json.loads(raw,object_pairs_hook=unique)
        if isinstance(value,dict) and type(value.get('v')) is int and value['v']>1:
            raise ValueError('CLIENT_VERSION_UNSUPPORTED')
        raise


def project_discover(root, host, actor):
    """Read bounded, project-bound history metadata; never resume another actor's Mission."""
    current = revision_at(root, root)
    project_key = revision_at(root, root, project_key=True)
    project = digest(str(root))
    home = Path.home()/'.poochon'/'requests'
    store = home/project
    result = dict(status='PROJECT_DISCOVERY',remote='NOT_CALLED',dispatch='NOT_SENT',
                  verdict='NOT_VERIFIED',scope='HISTORICAL_METADATA_ONLY',missions=[],
                  verdictBoundary='Discovery did not verify the outcome. NOT_VERIFIED applies only to this lookup. '
                                  'The original report holds the review verdict. Counts describe recorded cases, '
                                  'including conflicting records. Discovery does not assess corrections or evidence validity.',
                  historyBoundary='History covers this checkout only. If a prior task is missing, reopen its '
                                  'original authorized session and checkout. Shared test definitions do not grant task access.',
                  projectLibrary=_library_names(root,project_key))
    if not store.exists():
        return result
    for directory in (home.parent, home, store):
        _library_private(directory)
        require(directory.is_dir() and not directory.stat().st_mode & 0o077)
    sessions = sorted(p for p in store.iterdir() if p.name != 'lock')
    require(len(sessions) <= 128)
    for session_dir in sessions:
        require(re.fullmatch('[a-f0-9]{64}', session_dir.name))
        _library_private(session_dir)
        require(session_dir.is_dir())
        owner = session_dir.name == digest(actor)
        missions = sorted(p for p in session_dir.iterdir() if re.fullmatch('mission-[a-f0-9]{24}',p.name))
        require(len(missions) <= 256)
        for folder in missions:
            _library_private(folder)
            require(folder.is_dir())
            packet = folder/'request.json'
            if not packet.exists():
                continue
            binding = folder/'project-binding.json'
            if binding.exists():
                marker = mission_record(binding, 512)
                require(set(marker)=={'v','projectKey','requestSha256'} and marker['v']==1)
                if marker['projectKey'] != project_key:
                    continue
            elif not owner:
                # An old record has no strong project binding. Its owner can still resume it.
                continue
            raw = read(packet, 1048576)
            if binding.exists():
                require(marker['requestSha256']==sha256(raw).hexdigest())
            doc = decode(raw, 1048576)
            require(doc['project']==project and
                    digest(doc['thread'])==session_dir.name and doc['mission']==folder.name)
            require(doc.get('host','Codex') in ('Codex','claude-code'))
            if binding.exists():
                require(doc.get('projectKey')==project_key)
            else:
                require(doc['thread']==actor and doc.get('host','Codex')==host)
            require(doc['contractDigest']==digest([doc['original'],doc['files']]))
            require(folder.name=='mission-'+digest([project,doc['thread'],sha256(doc['original'].encode()).hexdigest()])[:24])
            try:
                revision_at(root,root,doc['candidate'])
            except (ValueError,OSError,subprocess.SubprocessError):
                continue
            created=doc.get('createdAt')
            if created is not None:
                require(type(created) is str and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z',created))
                require(datetime.fromisoformat(created.replace('Z','+00:00')).tzinfo==timezone.utc)
            decisions=[]
            formal=False
            extension=False
            formal_failure=False
            current_scope=None
            current_counts=dict(passCount=0,failCount=0,conflictCount=0,openCount=0)
            state = folder/'runs.json'
            if state.exists():
                history = mission_record(state, 1048576)
                runs = history.get('runs',[])
                require(type(runs) is list and len(runs)<=100)
                decisions=[item.get('decision') for item in runs if type(item) is dict and
                           item.get('decision') in ('PASS','FAIL')]
                scope_rows=history.get('scopeLedger',[])
                obligations=history.get('businessObligations',[])
                additions=history.get('coverageExtensions',[])
                require(all(type(rows) is list and len(rows)<=100 for rows in (scope_rows,obligations,additions)))
                formal=bool(scope_rows or obligations)
                extension=bool(additions)
                extension_failure=any(type(item) is dict and item.get('decision')=='FAIL'
                                      for item in additions)
                formal_failure=any(type(row) is dict and type(row.get('proofs')) is list and
                    any(type(proof) is dict and proof.get('decision')=='FAIL' for proof in row['proofs'])
                    for row in obligations)
                if scope_rows:
                    last=scope_rows[-1]
                    scope=last.get('scope') if type(last) is dict else None
                    target=scope.get('target') if type(scope) is dict else None
                    if target == current:
                        from obligations import _live_scope_row, _current_receipts
                        current_scope=scope
                        selected={}
                        for row in obligations:
                            if type(row) is not dict:
                                continue
                            anchor,plan=row.get('anchor'),row.get('plan')
                            item=plan.get('obligation') if type(plan) is dict else None
                            if (type(anchor) is dict and anchor.get('target')==current
                                    and type(item) is dict and type(item.get('id')) is str):
                                # A plan revision can change without a new commit. Only the
                                # shared scope binding determines which receipts still map.
                                try:
                                    bound=_live_scope_row(row,scope_rows,True)
                                except (KeyError,TypeError,ValueError,StopIteration):
                                    bound=False
                                if bound:
                                    selected.setdefault(item['id'],[]).append(row)
                        cases=scope.get('obligations',[])
                        require(type(cases) is list and len(cases)<=64)
                        for case in cases:
                            require(type(case) is dict and type(case.get('id')) is str)
                            versions=selected.get(case['id'],[])
                            receipts=[dict(revision=version['plan']['obligation']['revision'],
                                           decision=proof.get('decision')) for version in versions
                                      for proof in version.get('proofs',[]) if type(proof) is dict]
                            eligible=_current_receipts(receipts,versions[-1]['plan']['obligation']) if versions else []
                            recorded={proof['decision'] for proof in eligible}
                            if any(proof['decision']=='FAIL' for proof in receipts):
                                recorded.add('FAIL')
                            if 'FAIL' in recorded and 'PASS' in recorded:
                                current_counts['conflictCount']+=1
                            elif 'FAIL' in recorded:
                                current_counts['failCount']+=1
                            elif 'PASS' in recorded:
                                current_counts['passCount']+=1
                            else:
                                current_counts['openCount']+=1
            failure = 'FAIL' in decisions or formal_failure or (extension and extension_failure)
            result['missions'].append(dict(mission=folder.name,
                access='OWNER_CONTINUE_ONLY' if owner and doc.get('host','Codex')==host else 'DISCOVERY_ONLY',
                candidateRelation='SAME_COMMIT' if doc['candidate']==current['commit'] else 'DESCENDANT',
                recordedFailure='RECORDED' if failure else 'NOT_ESTABLISHED',
                formalScope='RECORDED' if formal else 'NOT_ESTABLISHED',
                currentFormalScope='RECORDED' if current_scope else 'HISTORICAL_ONLY' if formal else 'NOT_ESTABLISHED',
                currentFormalRecords=current_counts if current_scope else None,
                coverageExtension='RECORDED' if extension else 'NOT_ESTABLISHED',
                followUp=('REVIEW_CURRENT_FORMAL_DIFFERENCE' if current_counts['failCount'] or current_counts['conflictCount']
                         else 'REVIEW_CURRENT_FORMAL_RECORDS') if current_scope else
                         'REVIEW_RECORDED_FAILURE' if failure else 'REVIEW_FORMAL_SCOPE' if formal else
                         'REVIEW_COVERAGE_EXTENSION' if extension else 'OWNER_CONTINUE_FOR_DETAILS',
                comparisonRecord=decisions[-1] if decisions else 'NONE',
                currentVerdict='NOT_VERIFIED',createdAt=created,mostRecent='UNKNOWN',
                basis='CREATION_TIME_AND_RECORDED_OUTCOMES_ONLY'))
    known=sorted((item for item in result['missions'] if item['createdAt'] is not None),
                 key=lambda item:(item['createdAt'],item['mission']),reverse=True)
    unknown=sorted((item for item in result['missions'] if item['createdAt'] is None),
                   key=lambda item:item['mission'])
    result['missions']=[*known,*unknown]
    if result['missions'] and all(item['createdAt'] is not None for item in result['missions']):
        latest=result['missions'][0]['createdAt']
        if sum(item['createdAt']==latest for item in result['missions'])==1:
            for index,item in enumerate(result['missions']):
                item['mostRecent']='YES' if index==0 else 'NO'
    return result


class ReviewInputError(ValueError):
    """Fixed, non-sensitive form guidance. Never include input contents."""


class EvidenceRecordError(ValueError):
    """A missing or invalid observation cannot be repaired by editing a form."""


REVIEW_FILE_RULE = ('Use the existing review input file’s real absolute path. '
                    'On macOS, verify the system alias first. For /tmp/ use /private/tmp/ '
                    'and for /var/ use /private/var/ when they point to the same approved file. '
                    'Check every path component, avoid other links and confirm the file digest before submitting.')


CODEX_REVIEWER_SELECTION = (
    'Use the independent Codex reviewer’s native thread ID. If the host shows only a task path, '
    'ask that reviewer to return its own host-provided CODEX_THREAD_ID privately with its first reply '
    '(CODEX_SESSION_ID only if the former is absent). Never set an ID or ask the user for one. '
    'If unavailable, stop. Assignment alone does not verify a review.')


def project_command(*args):
    return shlex.join([sys.executable, '-EsB', str(Path(__file__).with_name('room.py').resolve()),
                       'project', *args])


def _review_instruction(host, *, continuation=False):
    if host == 'claude-code':
        actor='original owner session' if continuation else 'assigned plugin reviewer'
        return (f'Use the {actor}. Submit one literal Bash command from the project root, '
                'with absolute paths and env POOCHON_OFFLINE=1. No command chaining.')
    if host == 'Codex':
        actor='original owner session' if continuation else 'assigned native reviewer'
        return (f'Use the {actor} and a single literal exec_command in the project root. '
                'In code mode use exactly const r=await tools.exec_command({"cmd":"COMMAND","workdir":"PROJECT_ROOT"});text(r.output); '
                'with strict JSON and double-quoted keys and values, no comments, prefixes outside the call or extra statements. '
                'Keep required isolation. For macOS network denial use the exact prefix in ASSURANCE.md '
                'under Recover a missing reviewer, directly before Python. No shell script or heredoc. '
                'If those conditions conflict, stop.')
    return 'Stop and verify that the current host supports independent review.'


def _unusable_assignment(result):
    """An old label cannot match any native Codex thread. Keep its record and verdict."""
    return (result.get('host')=='Codex' and not result.get('attachmentGaps') and bool(result.get('reviewer'))
            and result.get('status') in ('AWAITING_LOCAL_DESIGN','DESIGN_RECEIVED','ADVISORY_STRATEGY_RECEIVED')
            and not result.get('businessObligations') and result.get('verdict')=='NOT_VERIFIED'
            and not re.fullmatch(_THREAD_ID,result['reviewer']))


def evidence_location(folder, challenge, *, create):
    """A local destination for host originals. No execution or decision is implied."""
    require(isinstance(challenge, str) and re.fullmatch('[0-9a-f]{64}', challenge))
    path = folder / ('originals-' + challenge)
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
        require(not path.is_symlink() and path.is_dir() and path.resolve(strict=True) == path
                and path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o077)
    return dict(directory=str(path),
                instruction='Check prior activity first. Before cleanup, retain authorized inputs, outputs and required before/after states here. Keep both actors separate. Never overwrite or infer a result from the directory.')


def _obligation_revision_choices(projection):
    """Report the existing freeze revision rule for the current scope."""
    if not (projection.get('scope') or {}).get('candidateBound'):
        return {}
    recorded = {}
    current = projection.get('obligations', [])
    for row in [*projection.get('history', []), *current]:
        if 'revision' in row:
            identity = row['id']
            recorded[identity] = max(row['revision'], recorded.get(identity, 0))
    choices = {}
    for row in current:
        if row['scopeStatus'] not in ('REQUIRED', 'OPTIONAL'):
            continue
        identity = row['id']
        last = recorded.get(identity)
        choices[identity] = (dict(recorded=last, unchangedPlan=last, revisedPlan=last+1)
                             if last else dict(recorded=None, firstPlan=1))
    return choices


def _prepare_scope(context, root, host, actor):
    """Assemble a private draft. Only the existing witnessed operation can register it."""
    from obligations import _scope_input
    try:
        data = decode(context.encode(), 16384)
        require(set(data) == {'v','host','reviewer','mission','requestFile','worktree','fixed'})
        require(data['host'] == host and re.fullmatch('mission-[a-f0-9]{24}', data['mission']))
        require(host == 'claude-code' or actor == data['reviewer'])
        request = Path(data['requestFile'])
        store = Path.home()/'.poochon'/'requests'/digest(str(root))
        require(request.is_absolute() and request.resolve(strict=True) == request
                and request.parent.parent.parent == store and request.parent.name == data['mission']
                and request.name == 'request.json' and re.fullmatch('[a-f0-9]{64}', request.parent.parent.name))
        fixed = data['fixed']
        require(set(fixed) == {'v','target','request','design','revision','previous'})
        require(sha256(read(request, 1048576)).hexdigest() == fixed['request'])
        work = Path(data['worktree']) if data['worktree'] else root
        require(revision_at(root, work, clean=True) == fixed['target'])
    except (KeyError, OSError, RuntimeError, TypeError, ValueError):
        raise ReviewInputError('The scope binding does not match this checkout or assignment. Get the current scope guide from the original owner.')
    try:
        raw = sys.stdin.buffer.read(65537)
        require(0 < len(raw) <= 65536)
        answers = json.loads(raw.decode(), object_pairs_hook=unique)
        require(type(answers) is dict)
    except (ValueError, TypeError):
        raise ReviewInputError('Supply one reviewer JSON object on stdin with unique fields, up to 65536 bytes.')
    if fixed.keys() & answers.keys():
        raise ReviewInputError('Supply business fields only. Leave the version, target, request, design, revision and previous pin to the guide.')
    scope = dict(fixed, **answers)
    content = wire(scope)
    if len(content) > 65536:
        raise ReviewInputError('The bound scope exceeds 65536 bytes. Remove redundant detail without dropping obligations.')
    _scope_input(scope)
    # This is a disposable input for the witness, never an execution receipt.
    directory = Path(tempfile.gettempdir()).resolve(strict=True)
    require(not directory.is_relative_to(root))
    with tempfile.NamedTemporaryFile(dir=directory, prefix='poochon-scope-', suffix='.json', delete=False) as draft:
        draft.write(content)
    pin = snapshot(draft.name)
    require(pin['sha256'] == sha256(content).hexdigest())
    suffix = ['--candidate-worktree', str(work)] if data['worktree'] else []
    command = project_command('--request', str(request), '--mission', data['mission'], *suffix,
                              '--register-scope', draft.name, '--host-witness', pin['sha256'], '--review-receipt')
    if host == 'claude-code':
        command = 'env POOCHON_OFFLINE=1 ' + command
    return dict(status='DRAFT_ONLY', verdict='NOT_VERIFIED', dispatch='NOT_SENT', remote='NOT_CALLED',
                mission=data['mission'], candidate=fixed['target'], draft=pin, command=command,
                next='Inspect the draft before submitting the exact command as the assigned reviewer. '
                     'Check the receipt before retrying. Remove only this temporary draft after confirmed registration.')


def project_guide(stage, result, candidate_worktree=None):
    """Describe existing inputs. A template is not a plan, authority or an execution receipt."""
    from obligations import CASE_TYPES, METHODS, PRIORITIES, PROFESSIONAL_TYPES, SCOPE_STATUSES
    target=result['candidate']
    mission=result.get('mission')
    suffix=['--mission',mission] if mission else []
    if candidate_worktree is not None:
        suffix += ['--candidate-worktree', str(candidate_worktree)]
    request=result.get('request')
    scope=(result.get('businessObligations') or {}).get('scope') or {}
    binding=dict(target=target,request=result.get('requestSha256'),design=result.get('obligationDesign'))
    info=dict(stage=stage,host=result['host'],mission=mission,status=result.get('status'),
              candidate=target,next=result.get('next'),remote='NOT_CALLED_BY_GUIDE',
              reviewer=result.get('reviewer'),templateOnly=True)
    if (result.get('reviewRecovery') or {}).get('problem')=='REVIEWER_THREAD_REQUIRED':
        info['reviewRecovery']=result['reviewRecovery']
        if stage not in ('report','recovery'):
            return info
    if stage=='start':
        info.update(begin=project_command('--begin'),resume=project_command('--discover'),
                    input='Original request on stdin. Resume a matching check first. Only a new request starts another check.')
    if stage=='recovery':
        info.update(discover=project_command('--discover'),resume=project_command('--continue',*suffix),
                    handoff=result.get('missionHandoff'),instruction='Missing evidence does not establish non-execution. Confirm prior activity before any retry.')
    if stage=='report':
        info.update(command=project_command('--current-report',*suffix),
                    returnLinks=['currentReport','obligationArtifacts.TEST_PLAN','obligationArtifacts.EXECUTION_EVIDENCE'])
    if stage in ('scope','freeze','admit'):
        info['nativeCall']=_review_instruction(result['host'])
        operation={'scope':'--register-scope','freeze':'--freeze-obligation','admit':'--verify-obligation'}[stage]
        if request and binding['design'] and result.get('reviewer') and not result.get('attachmentGaps'):
            info['commandPattern']=project_command('--request',request,*suffix,operation,'ABSOLUTE_INPUT_FILE',
                                                   '--host-witness','INPUT_SHA256','--review-receipt')
        info['instruction']='Only the assigned native reviewer may submit. Replace placeholders using original evidence. Use a fresh literal command with the exact input file hash. No authority is granted here. ' + REVIEW_FILE_RULE
    if stage in ('scope','freeze'):
        from obligations import ENVIRONMENTS, INPUT_FORMAT
        info['environments']=list(ENVIRONMENTS)
        info['fieldRules']=INPUT_FORMAT
        info['examples']={
            'prerequisites':[dict(name=None,status=None,reason=None)],
            'dependencies':[dict(id=None,kind=None)],
            'INDEPENDENT_RERUN':dict(control={'observation_id':None},variant={'observation_id':None}),
            'INDEPENDENT_READBACK':dict(values={'observation_id':None}),
            'SEMANTIC_REVIEW':dict(claims={'observation_id':None})}
    if stage=='scope':
        item=dict(id=None,title=None,sourceRefs=[])
        definition=dict(businessTitle=None,expected=None,purpose=None,data=None,priority=None,version=1,
                        primaryTestType=None,method=dict(name=None,reason=None,sourceRefs=[]),
                        requirementIds=[],coreRiskIds=[])
        case=dict(id=None,objective=None,risk=None,sourceRefs=[],scopeStatus=None,reason=None,
                  case=dict(id=None,type=None),environment=None,method=None,prerequisites=[],dependencies=[],
                  steps=[],oracle={},evidenceRequirements=[],definition=definition)
        info.update(template=dict(v=1,**binding,revision=scope.get('revision',0)+1,previous=scope.get('pin'),
                    reason=None,obligations=[case],frozenPlans={'OBLIGATION_ID':dict(failWhen=[],blockWhen=[])},
                    professional=dict(strategy=None,requirements=dict(confirmedComplete=None,sourceRefs=[],items=[item]),
                                      coreRisks=dict(confirmedComplete=None,sourceRefs=[],items=[dict(item,priority=None)]))),
                    caseTypes=sorted(CASE_TYPES),testTypes=sorted(PROFESSIONAL_TYPES),methods=METHODS,
                    priority=sorted(PRIORITIES),dispositions=sorted(SCOPE_STATUSES),
                    constraints=['Use stable snake_case ids (2–64 characters). Replace OBLIGATION_ID for each plan.',
                                 'Choose FOCUSED, CHANGE or RELEASE. Review the bounded inventories and their sources.',
                                 'Use P00 or P0 for core risks. For an empty confirmed risk list supply emptyReason.',
                                 'Reuse applicable definitions and test references only. Omit the legacy reuse field.',
                                 'Preserve prior definitions, requirements, risks, failures and scope on a successor.'])
        from obligations import SCOPE_REQUIRED, SCOPE_REASON, SCOPE_OBLIGATIONS
        info['requiredFields'] = list(SCOPE_REQUIRED)
        if mission and 'commandPattern' in info:
            fixed = {k:info['template'][k] for k in ('v','target','request','design','revision','previous')}
            context = dict(v=1, host=result['host'], reviewer=result['reviewer'], mission=mission,
                           requestFile=str(request), worktree=str(candidate_worktree) if candidate_worktree else None,
                           fixed=fixed)
            info['prepareCommand'] = project_command('--guide','scope','--prepare-scope',wire(context).decode())
            info['preparedFields'] = list(fixed)
            info['prepareInstruction'] = ('Pass your own reason, obligations and applicable plan and professional fields '
                                          'as one JSON object on stdin. Omit preparedFields. This creates a private draft '
                                          'with an exact command. Inspect it before a separate witnessed submission.')
        info['fieldRules'] = dict(INPUT_FORMAT, reason=SCOPE_REASON, obligations=SCOPE_OBLIGATIONS,
            frozenPlans='For each frozen case supply nonempty steps, evidenceRequirements, failWhen and blockWhen. Each list needs 1–16 strings of 4–500 characters.',
            executableRef='When a tracked test exists, set definition.executableRef to its project-relative file path. In definition.data describe the minimum synthetic inputs. Sharing requires separate owner approval.',
            requirementChecks=(
            'In definition, map each requirement ID to its own nonempty list of frozen checks, especially when a case covers multiple requirements. '
            'Cover the complete oracle using control.field, variant.field, values.field or claims.field. Use riskChecks for separate risk links.'))
        info['findingTemplate']=dict(id=None,obligation=None,receipt=None,title=None,cause=None)
        info['constraints'].append('For a confirmed product cause append one finding to the unchanged successor scope with the admitted FAIL pin. Keep test and environment issues separate.')
    if stage=='freeze':
        info['fieldRules'] = dict(info['fieldRules'], **{
            'obligation.scope': 'Use one plain text string of 4–1500 characters describing the business behavior and boundary examined by this case.',
            'obligation.method': 'Use the method already registered for this obligation. The policy table maps each method to its required evidence kind.',
            'obligation.evidencePolicy': 'Supply environment, evidence and maxAgeSeconds. Match the registered environment and the evidence kind for the chosen method. Choose an integer from 1 to 86400 seconds for this case.'
        })
        info['examples']['obligation.scope'] = 'Saved preferences in the isolated project after restarting the application.'
        info['examples']['methodAndEvidenceKind'] = {
            'method': 'SINGLE_EXECUTION', 'evidence': METHODS['SINGLE_EXECUTION']}
        info.update(template=dict(v=1,**binding,script=None,source=dict(file=None,sha256=None,answer=None),
                    steps=[],oracle={},obligation=dict(id=None,revision=None,sourceRefs=[],objective=None,risk=None,
                    scope=None,applicability=dict(status=None,reason=None),prerequisites=[],dependencies=[],required=None,
                    method=None,evidencePolicy=dict(environment=None,evidence=None,maxAgeSeconds=None))),
                    policy=METHODS,scopePin=scope.get('pin'),
                    obligationRevisions=_obligation_revision_choices(result.get('businessObligations') or {}),
                    evidenceForms={name:_evidence_form(name,target) for name in ('run','admit')},
                    constraints=['Match the independently registered case exactly. Copy its approved criteria, not the observed results.',
                                 'For the selected obligation, keep its recorded revision when the entire frozen plan stays unchanged. Use the next revision for a changed plan. A new obligation starts at 1. Case definition versions are separate.',
                                 'Use a tracked relative source.file, its sha256 and a source.answer rationale of 12–2000 characters.',
                                 'Before freezing, put the script and any required untracked inputs at approved durable private paths outside disposable fixtures. Submit the absolute script path.',
                                 'Use ISOLATED for local tests. Production evidence requires a trusted adapter.',
                                 'For readback, freeze one script with separate primary and read-only modes. Both receipts must name that exact script path and digest, with the active challenge in both commands.',
                                 'For readback, verify that the test preserves authorized raw evidence for each observation before cleanup, including any required before and after states. An exit code cannot supply these values. If the reviewer cannot inspect them later, stop before execution.',
                                 'Applicability APPLICABLE, UNKNOWN or NOT_APPLICABLE. Lifetime 1–86400 seconds.',
                                 'Rerun oracle uses control and variant maps of booleans. Readback uses values. Semantic review uses claims and a sourceArtifact path.'])
    if stage in ('run','admit'):
        info['frozen']=[{k:r.get(k) for k in ('id','challenge','status','method','evidencePolicy')}
                        for r in (result.get('businessObligations') or {}).get('obligations',[]) if r.get('challenge')]
        if request:
            for item in info['frozen']:
                item['evidenceLocation'] = evidence_location(Path(request).parent, item['challenge'], create=False)
        info['constraints']=['Use the actual active challenge. Never repeat a write for evidence. Check the existing next action first.',
           'Record separate native primary and reviewer runs in chronological order. Sign no result for another actor.',
           'For readback use the frozen script and challenge for both commands. The independent reviewer must inspect originals in read-only mode.',
           'Two invocations of the same script are a rerun, not independent measurements. Keep raw private files distinct.',
           'Write the raw evidence and receipts to their final private paths. Verify that admission names those exact paths. Copies do not replace the admitted paths.']
    if stage in ('run','admit'):
        info.update(_evidence_form(stage,target))
    if stage=='admit':
        from obligations import FAILURE_KINDS
        info['optionalFailureKind']=list(FAILURE_KINDS)
        info['constraints'].append('Only for a failed observation, explain proof.failureKind in review. A suspicion does not confirm a defect. For a proven product cause follow the scope guide after admission.')
    return info


def _evidence_form(stage,target):
    # One shape for the on-demand guide and the blank handoff, without execution state.
    if stage=='run':
        return dict(receipt=dict(v=1,actor=None,context=None,kind=None,environment=None,objectRef=None,
                    candidate=target['commit'],tree=target['tree'],challenge=None,command=None,scriptSha256=None,
                    startedAt=None,finishedAt=None,exitCode=None,outputSha256=None),
                    timing='Capture actual UTC times with microseconds for each run. Require startedAt < finishedAt. Start independent work after the primary finishes. Never round or invent times.',
                    primary='EXECUTE',independent='Use the frozen evidence kind. Match objectRef. Both commands contain the absolute script and challenge.',
                    negativeExit='Only completed business failures with exit 1 may use the final POOCHON_COMPLETION record on both outputs. See Freeze and verify an independent business obligation. Preserve all real codes. Do not edit logs.',
                    format='Keep original output and append POOCHON_OBSERVATION or POOCHON_READBACK followed by a space and JSON with v=1, challenge, values and branch (control/variant) or objectRef (readback). For semantic review follow the semantic evidence rules.')
    if stage=='admit':
        return dict(template=dict(v=1,challenge=None,proof=dict(raw=None,review=None,gaps=None,
                    runs=dict(primary=None,readback=None),readback=None,
                    execution=dict(command=None,startedAt=None,finishedAt=None,exitCode=None))),
                    paired='For a rerun replace proof.readback with observations (file with v=1, challenge and observations by branch). Add count=2, replay (reviewer output path) and extracts (control and variant, each a pair of distinct matching raw excerpts) to execution.',
                    text='proof.review and proof.gaps each need 10–1500 characters. State what was verified and any limits.',
                    paths='Use the final durable private absolute paths for raw outputs, observations and both receipt files. Use the real primary receipt for execution.')
    raise ValueError('UNKNOWN_EVIDENCE_FORM')


def project_entry(args):
    """Local transport of one explicit request. A review is pinned by the independent recipient."""
    from room import resume
    from display import render_project
    os.umask(0o077)
    root=Path.cwd().resolve()
    host,session=project_host()
    if getattr(args, 'prepare_scope', None) is not None and args.guide != 'scope':
        raise ReviewInputError('Use the exact scope preparation command from the assignment.')
    if args.guide:
        require(not any((args.share_usage,args.report_material,args.export_report,args.report_project,
            args.report_task,args.allow_remote,args.design_strategy,args.extension,args.local_review,
            args.brief,args.request,args.review_sha256,args.attachment,args.host_witness)))
        if getattr(args, 'prepare_scope', None) is not None:
            require(not args.mission and not args.candidate_worktree and not args.review_receipt)
            return _prepare_scope(args.prepare_scope, root, host, session)
        if not args.mission:
            require(not args.candidate_worktree)
            return project_guide(args.guide,dict(host=host,candidate=revision_at(root,root)))
        args.reopen=True
    if args.discover:
        require(not any((args.share_usage,args.report_material,args.export_report,args.report_project,
            args.report_task,args.allow_remote,args.design_strategy,args.extension,args.local_review,
            args.brief,args.request,args.candidate_worktree,args.review_sha256,args.mission,
            args.attachment,args.host_witness)))
        return project_discover(root,host,session)
    if args.assign==session:
        raise ValueError('REVIEWER_IS_OWNER')
    # Validate a new destination before either assignment path can pin it.
    # Cold reads keep the original record. Each submission still needs a live witness.
    if host=='Codex' and args.assign is not None and not re.fullmatch(_THREAD_ID,args.assign):
        raise ValueError('REVIEWER_THREAD_REQUIRED')
    if host=='claude-code' and args.assign and not args.assign.startswith(session+'_'):
        # Claude exposes its child ID to the parent. No user-supplied session ID.
        # Selection requires an actual child. Each review still needs its own live call.
        try:
            assigned=claude_actor(session,args.assign,'poochon-reviewer')
            claude_child(session,assigned)
        except (OSError,ValueError,KeyError,TypeError) as error:
            raise ValueError('REVIEWER_HOST_UNVERIFIED') from error
        args.assign=assigned
    require((root/'.git').exists() and not (root/'.git').is_symlink())
    require(not args.brief or args.begin)
    require(not args.local_review or args.assign)
    require(not args.report_material or args.current_report)
    require(not args.export_report or args.current_report)
    require((args.report_project is None and args.report_task is None) or args.export_report)
    if args.current_report:
        require(args.mission and not args.request)
        args.reopen=True
    if args.export_report:
        try:
            export_directory=private_export_directory(args.export_report)
        except (OSError,ValueError,RuntimeError) as error:
            raise ValueError('REPORT_EXPORT_DIRECTORY') from error
        labels=tuple(report_label(label) for label in (args.report_project,args.report_task))
    if args.brief:
        args.design=True
    require(not args.design_strategy or args.design)
    require(bool(args.allow_remote)==bool(args.design or args.recover))
    if args.design or args.recover:
        require(not os.getenv('POOCHON_OFFLINE'))
    actor=session
    require(not args.extension or (args.verify and re.fullmatch('[a-f0-9]{64}',args.extension)))
    require(not args.continue_reviewer or (args.mission and args.host_witness))
    require(not args.host_witness or ((args.request or args.continue_reviewer) and
                                     re.fullmatch('[a-f0-9]{64}',args.host_witness)))
    obligation_input=args.freeze_obligation or args.verify_obligation or args.register_scope
    require(bool(args.request)==bool(args.freeze or args.verify or args.retry_execution or args.extend or obligation_input))
    if args.request:
        if args.request.name!='request.json' or not args.request.is_absolute():
            raise ReviewInputError('Use the absolute request.json file returned by the owner, not its directory.')
        require(args.request.is_absolute() and args.request.resolve(strict=True)==args.request and
                args.request.name=='request.json' and args.request.is_relative_to(Path.home()/'.poochon/requests'))
        origin=mission_record(args.request,1048576)
        session=origin['thread']
        if host!=origin.get('host','Codex'):
            raise ValueError('MISSION_HOST_MISMATCH')
        if obligation_input:
            # Explain file selection before either host attributes it to a missing witness.
            # The witness and snapshot must still check the actual file at submission.
            try:
                canonical = obligation_input.is_absolute() and obligation_input.resolve(strict=True) == obligation_input
            except (OSError, RuntimeError):
                canonical = False
            if not canonical or not obligation_input.is_file():
                raise ReviewInputError(REVIEW_FILE_RULE)
        if host=='claude-code':
            # The parent and reviewer share the same session environment.
            # Resolve the child only from a live, command-bound tool record.
            if actor!=session:
                raise ValueError('MISSION_HOST_MISMATCH')
            value=obligation_input or args.freeze or args.retry_execution or args.verify or args.extend
            actor,_=claude_review_call(value,args.host_witness)
        if actor==session:
            raise ValueError('REVIEWER_IS_OWNER')
        require(args.mission==origin['mission'])
    work=args.candidate_worktree or root
    def current(ancestor=None,source=None,clean=False):
        return revision_at(root,work,ancestor,source,clean=clean)
    revision=current()
    project=digest(str(root))
    project_key=revision_at(root,root,project_key=True) if args.begin else None
    store=Path.home()/'.poochon'/'requests'/project/digest(session)
    require(store.resolve()==store and not store.is_relative_to(root))
    if not (args.begin or args.scope or args.request) and args.mission and not store.exists():
        raise ValueError('ORIGINAL_SESSION_REQUIRED')
    def directory(d):
        if args.begin or args.scope:
            d.mkdir(mode=0o700,exist_ok=True)
        require(d.is_dir() and not d.is_symlink() and d.stat().st_uid==os.getuid() and not d.stat().st_mode&0o077)
    for d in (store.parents[2],store.parents[1],store.parent,store):
        directory(d)
    if args.scope:
        require(not args.request and not args.attachment and not args.mission)
        return dict(status='FREE_ALPHA',remote='NOT_CALLED',context='AUTHORIZED_BRIEF_ONLY')
    require(not args.recover or args.mission)
    def evidence(p):
        require(p.is_absolute() and p.resolve(strict=True)==p)
        return sha256(read(p,16*1024*1024)).hexdigest()
    def selected(p):
        p=p.absolute()
        try:
            require(p.suffix.lower() in ['.png','.jpg','.jpeg','.webp','.md','.txt','.pdf','.csv','.json','.html'])
            return dict(path=str(p),sha256=evidence(p))
        except (ValueError,RuntimeError,OSError):
            return dict(path=str(p),sha256=None)
    require(bool(args.review)==bool(args.review_sha256))
    if args.review:
        require(args.review.is_absolute() and args.review.resolve(strict=True)==args.review)
    require(not args.attachment or args.begin)
    if args.begin:
        require(not args.mission and len(args.attachment)<=20)
        raw=sys.stdin.buffer.read(131073)
        require(0<len(raw)<=131072)
        msg=raw.decode()
        require(msg.strip() and not re.search(r'sk-(?:proj-)?[a-zA-Z0-9_-]{18,}|-----BEGIN .*PRIVATE KEY', msg))
        mission='mission-'+digest([project,session,sha256(raw).hexdigest()])[:24]
        files=[selected(p) for p in args.attachment]
    else:
        choices=[p.name for p in store.glob('mission-*') if (p/'request.json').is_file()]
        if args.mission is None:
            require(len(choices)==1)
        mission=args.mission or choices[0]
        if mission not in choices:
            raise ValueError('ORIGINAL_SESSION_REQUIRED')
    require(re.fullmatch('mission-[0-9a-f]{24}',mission))
    folder=store/mission
    directory(folder)
    packet=folder/'request.json'
    require(not args.request or args.request==packet)
    with os.fdopen(os.open(folder/'lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600),'r+b') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.begin and not packet.exists():
            packet_raw=wire(dict(v=1,mission=mission,project=project,projectKey=project_key,
                createdAt=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%fZ'),thread=session,host=host,
                candidate=revision['commit'],tree=revision['tree'],original=msg,files=files,
                origin='AGENT_SUPPLIED_LOCAL',contractDigest=digest([msg,files])))
            save(packet,packet_raw)
            save(folder/'project-binding.json',wire(dict(v=1,projectKey=project_key,
                requestSha256=sha256(packet_raw).hexdigest())))
        doc=mission_record(packet,1048576)
        if doc.get('host','Codex')!=host:
            raise ValueError('MISSION_HOST_MISMATCH')
        if 'projectKey' in doc:
            require(doc['projectKey']==revision_at(root,root,project_key=True))
            binding=folder/'project-binding.json'
            if binding.exists():
                require(mission_record(binding,512)==dict(v=1,projectKey=doc['projectKey'],
                    requestSha256=sha256(read(packet,1048576)).hexdigest()))
        require(doc['mission']==mission and doc['project']==project and doc['thread']==session)
        require(mission=='mission-'+digest([project,session,sha256(doc['original'].encode()).hexdigest()])[:24])
        require(doc['contractDigest']==digest([doc['original'],doc['files']]))
        if args.begin:
            require(files==doc['files'] and msg==doc['original'])
        locator=folder/'active-worktree'
        if not args.candidate_worktree and locator.exists():
            work=Path(read(locator,4096).decode())
            revision=current(doc['candidate'])
        elif args.guide and args.candidate_worktree:
            revision=current(doc['candidate'])
        gaps=[i for i,f in enumerate(doc['files']) if selected(Path(f['path']))!=f or not f['sha256']]
        result=dict(status='LOCAL_HANDOFF',host=host,mission=mission,candidate=revision,initial=doc['candidate'],
                    request=str(packet),requestSha256=evidence(packet),attachmentGaps=gaps,
                    dispatch='NOT_SENT',remote='NOT_CALLED',workingCopy='NOT_VERIFIED',verdict='NOT_VERIFIED')
        has_dispatch=(folder/'dispatch.json').exists()
        has_pre_dispatch=(folder/'pre-dispatch-current').exists()
        if has_dispatch:
            result.update(dispatch='CLAIMED',remote='UNKNOWN')
        def finish(readback):
            from display import evidence_recovery
            if host=='claude-code' and not args.request and not readback.get('reviewer'):
                readback['reviewerSelection']='Start the plugin reviewer and pass only its returned child ID to --assign. Keep the same reviewer for a retest.'
            elif (host=='Codex' and not args.request and not gaps and not readback.get('reviewer')
                    and readback.get('status') in ('LOCAL_HANDOFF','DESIGN_RECEIVED','ADVISORY_STRATEGY_RECEIVED')):
                readback['reviewerSelection']=CODEX_REVIEWER_SELECTION
            if not args.request and _unusable_assignment(readback):
                readback['reviewRecovery']=dict(problem='REVIEWER_THREAD_REQUIRED',owner='ORIGINAL_SESSION',
                    operation='--continue-reviewer',nativeCall=_review_instruction(host,continuation=True))
            elif (readback.get('status') in ('LOCAL_HANDOFF','AWAITING_LOCAL_DESIGN','DESIGN_RECEIVED',
                                          'ADVISORY_STRATEGY_RECEIVED','INDEPENDENT_COMPARISON') and
                    not (readback.get('businessObligations') or {}).get('scope')):
                readback['scopeGuidance']=('For feature, fix or release acceptance, have the reviewer register the requested '
                    'scope and freeze the plan before executing its checks. Return the test plan, evidence and current report. '
                    'A comparison alone answers only its measured question. Never backdate the plan or repeat a real write.')
            handoff=readback.get('missionHandoff')
            recovery=evidence_recovery(readback)
            if recovery:
                readback['next']=recovery
                if handoff:
                    handoff['nextAction']=recovery
            elif readback.get('pendingExtensions'):
                # The registered and comparison-only paths consume the same
                # progress projection, independently of the accepted verdict.
                progress=handoff or extension_progress(readback,{})
                readback.update(executionStatus=progress['state'],next=progress['nextAction'])
            elif handoff and readback['status'] in ('INDEPENDENT_COMPARISON','AWAITING_EVIDENCE','REVIEW_OUTDATED'):
                readback['next']=handoff['nextAction']
            if args.current_report:
                require(current()==revision)
                readback['currentReport']=current_quality(folder,doc,readback,args.report_material)
                if args.export_report:
                    try:
                        readback['currentReport']['export']=export_current_report(
                            folder,doc,readback['currentReport'],export_directory,labels)
                    except OSError as error:
                        raise ValueError('REPORT_EXPORT_IO') from error
            # Keep the original comparison fields intact for evidence validation.
            # A scoped Mission can finish independently of that optional comparison.
            projection=readback.get('businessObligations') or {}
            handoff=readback.get('missionHandoff')
            if (projection.get('scope') and handoff and not readback.get('attachmentGaps')
                    and readback['status'] in ('AWAITING_LOCAL_DESIGN','DESIGN_RECEIVED','ADVISORY_STRATEGY_RECEIVED')):
                # A stand-alone scope needs no second control/variant design.
                # Keep actual design responses and unresolved comparisons visible.
                absent = (readback['status'] == 'AWAITING_LOCAL_DESIGN'
                          and (readback.get('legacyComparison') or {}).get('reason') == 'NO_ORIGINAL_COMPARISON')
                readback.update(comparisonStatus='NONE' if absent else readback['status'],
                                comparisonVerdict=readback['verdict'], status='SCOPE_'+handoff['state'],
                                verdict=readback['missionVerdict'], next=handoff['nextAction'])
            guide_worktree = work if work != root else None
            if args.guide:
                return project_guide(args.guide,readback,guide_worktree)
            if not args.request and not readback.get('reviewer') and readback.get('status')=='LOCAL_HANDOFF' and not gaps:
                readback['localAssignmentPattern']=project_command('--local-review','--assign',
                        'CHILD_ID' if host=='claude-code' else 'NATIVE_THREAD_ID','--mission',mission)
            if readback.get('obligationDesign') and not projection.get('scope') and not gaps and not recovery:
                scope_args=['--guide','scope','--mission',mission]
                if guide_worktree is not None:
                    scope_args += ['--candidate-worktree', str(guide_worktree)]
                readback['scopeTemplate']=project_command(*scope_args)
                # Use the same blank form after assignment or recovery. Pass it to the
                # native reviewer with that receipt, never store it as evidence.
                if (readback.get('reviewer') and not recovery
                        and readback.get('status') in ('AWAITING_LOCAL_DESIGN','DESIGN_RECEIVED','ADVISORY_STRATEGY_RECEIVED')):
                    readback['inputGuide']=project_guide('scope',readback,guide_worktree)
            if (args.register_scope and not gaps and not recovery
                    and (projection.get('action') or {}).get('status')=='REGISTERED'
                    and any(row.get('reason')=='AWAITING_FREEZE' for row in projection.get('obligations',[]))):
                readback['inputGuide']=project_guide('freeze',readback,guide_worktree)
            if args.begin and work == root:
                readback['projectLibrary'] = _library_names(root, project_key)
            return readback
        pinfile=folder/'review-pin'
        if (args.design or args.recover or args.request or args.assign or args.continue_reviewer
                or has_dispatch or (folder/'local-assignment').exists()
                or (has_pre_dispatch and not (pinfile.exists() or args.review))):
            if args.local_review:
                require(not gaps and args.assign!=session
                        and re.fullmatch('[a-zA-Z0-9_-]{6,128}',args.assign))
                record=folder/'local-assignment'
                if not record.exists():
                    require(local_review_available(folder))
                    assignment=dict(v=1,reviewer=args.assign,target=revision,request=result['requestSha256'])
                    if has_dispatch or has_pre_dispatch:
                        require(current(doc['candidate'])==revision)
                        attempt=read_unfinished_remote_attempt(folder,result)
                        require(attempt is not None)
                        assignment['remoteAttempt']=digest(attempt)
                    save(record,wire(assignment))
                require(decode(read(record),4096)['reviewer']==args.assign)
            if not (folder/'local-assignment').exists():
                require(has_dispatch or has_pre_dispatch or args.design)
            try:
                reviewed=project_checks(folder,doc,revision,result.copy(),args,actor,current)
            except (OSError,ValueError,KeyError,TypeError,RuntimeError):
                if not args.current_report:
                    raise
                reviewed=dict(result,status='EVIDENCE_UNAVAILABLE',acceptance='OPEN',
                    next='The existing evidence or design could not be verified. Preserve the historical records and inspect the missing or changed source.')
            if (not args.current_report and not args.guide and not obligation_input and args.candidate_worktree
                    and reviewed['status'] in ('RETEST_REQUIRED','DESIGN_RECEIVED','ADVISORY_STRATEGY_RECEIVED',
                                               'AWAITING_EVIDENCE','INDEPENDENT_COMPARISON','REVIEWER_CONTINUED')):
                save(locator,str(work).encode())
            return finish(reviewed)
        result.update(next='Start a separate host reviewer and assign it with --local-review. Register the requested scope and freeze the plan before running acceptance checks.')
        if args.review:
            require(not gaps and re.fullmatch('[a-f0-9]{64}',args.review_sha256))
            pin=args.review_sha256
        elif pinfile.exists():
            pin=read(pinfile).decode('ascii')
            require(re.fullmatch('[a-f0-9]{64}',pin))
        else:
            return finish(result)
        snapshot=folder/(pin+'.json')
        path=args.review or snapshot
        blob=read(path)
        require(sha256(blob).hexdigest()==pin)
        review=decode(blob,65536)
        if not args.review and (gaps or review['reviews'][-1]['target']!=revision):
            result.update(status='REVIEW_OUTDATED')
            return finish(result)
        if not review_window(review):
            require(not args.review)
            result.update(status='REVIEW_OUTDATED')
            return finish(result)
        detail=resume(packet,path,pin,project=True)
        latest=detail['reviews'][-1]
        require(detail['reviews'][0]['target']['tree']==doc['tree'])
        require(latest['target']==revision and review['acceptance']=='OPEN')
        require(review['project']==project and review['thread']==session)
        payload=review['report']
        expected='NOT_VERIFIED' if payload['verdict']=='PARTIAL' else payload['verdict']
        require(latest['decision']==expected and review['evidence'])
        require(latest['proof']==digest(review['evidence']))
        for item in review['evidence']:
            if evidence(Path(item['path']))!=item['sha256']:
                raise ValueError()
        if pinfile.exists() and args.review:
            prev=read(pinfile).decode('ascii')
            old=read(folder/(prev+'.json'))
            require(sha256(old).hexdigest()==prev)
            prior=decode(old,65536)['reviews']
            require(pin==prev or (len(detail['reviews'])>len(prior) and detail['reviews'][:len(prior)]==prior))
        require(current()==revision)
        html=render_project(payload).encode()
        require(review_window(review))
        output=folder/(pin+'.html')
        if args.review:
            save(snapshot,blob)
            save(output,html)
            save(pinfile,pin.encode('ascii'))
        require(read(output,1048576)==html)
        result.update(status='HISTORICAL_ONLY',recordedDecision=latest['decision'],report=str(output),
                      acceptance='OPEN',next=detail['next'],reviewCount=len(detail['reviews']))
        return finish(result)


def report_material(path, result):
    """Check optional presentation sources, without importing them into the evidence ledger."""
    if path is None:
        return {}, [], None
    kinds={'environment','observed','originalReview','independentReadback','notExecuted',
           'businessBlockers','productBlockers','risks','contributions','timing','defects',
           'engineering','coverageMetrics','qiCapabilities'}
    require(path.is_absolute() and path.resolve(strict=True)==path)
    data=decode(read(path,65536),65536)
    require(set(data)=={'v','mission','requestSha256','candidate','asOf','context','sources'} and data['v']==1)
    require(all(data[k]==result[k] for k in ('mission','requestSha256','candidate')))
    as_of=datetime.fromisoformat(data['asOf'].replace('Z','+00:00'))
    require(as_of.tzinfo is not None and as_of<=datetime.now(timezone.utc))
    context=data['context']
    require(type(context) is dict and set(context)<=kinds)
    for values in context.values():
        require(type(values) is list and len(values)<=20 and all(type(v) is str and 1<=len(v)<=1000 for v in values))
    require(type(data['sources']) is list and 1<=len(data['sources'])<=20)
    links=[]
    paths=set()
    for ref in data['sources']:
        require(set(ref)=={'label','path','sha256','kind'} and ref['kind'] in ('TEST_PLAN','EXECUTION_EVIDENCE','REFERENCE'))
        require(type(ref['label']) is str and 1<=len(ref['label'])<=120 and re.fullmatch('[a-f0-9]{64}',ref['sha256']))
        source=Path(ref['path'])
        require(source.is_absolute() and source not in paths and source.suffix.lower() in
                {'.md','.txt','.json','.csv','.pdf','.png','.jpg','.jpeg','.webp'})
        paths.add(source)
        try:
            available=snapshot(source)['sha256']==ref['sha256']
        except (OSError,ValueError,RuntimeError):
            available=False
        links.append(dict(label=ref['label'],kind=ref['kind'],sha256=ref['sha256'],
                          available=available,href=source.as_uri() if available else None))
    if not all(link['available'] for link in links):
        context={'productBlockers':['One or more presentation originals are missing or changed. Unadmitted statements supported by that material are withheld.']}
    return context,links,as_of.isoformat()


def current_quality(folder, doc, result, material):
    """Archive a content-addressed projection, not an admission or verdict update."""
    from display import render_current_quality

    context,links,as_of=report_material(material,result)
    artifact_links=[
        dict(label={'TEST_PLAN':'Independent Test Plan','EXECUTION_EVIDENCE':'Execution Evidence'}[kind],
             kind=kind,sha256=artifact['sha256'],available=True,href=Path(artifact['path']).as_uri())
        for kind,artifact in result.get('obligationArtifacts',{}).items()
    ]
    current=result['status']=='INDEPENDENT_COMPARISON' and result['verdict'] in ('PASS','FAIL')
    # Aged base observations stay hidden. Checked additions have their own
    # applicability and can retain an adverse result on the same revision.
    coverage=result.get('coverage')
    obligations=result.get('businessObligations')
    historical_context={}
    if obligations and obligations.get('scope') and context:
        historical_context=dict(context,asOf=as_of,candidate=result['candidate'])
        context={}
    process_facts,process_timing,recorded_until=quality_process(result)
    execution=result.get('qualityExecution') if current else None
    legacy=result.get('report')
    if legacy:
        history=Path(legacy)
        require(history.parent==folder and re.fullmatch(r'[a-f0-9]{64}\.html', history.name))
    view=dict(mission=result['mission'],host=doc.get('host','Codex'),candidate=result['candidate'],request=doc['original'],projectRef=doc.get('project'),
              status=result['status'],verdict=result.get('missionVerdict',result['verdict']) if current or obligations or coverage or result['status']=='REVIEW_OUTDATED' else 'NOT_VERIFIED',
              scopedVerdict=result['verdict'],acceptance=result.get('acceptance','OPEN'),
              reviewer=result.get('reviewer'),cutoff=recorded_until,
              checks=result.get('checks',[]) if current else [],coverage=coverage,
              previous=result.get('previous',[]),attempts=result.get('attempts',[]),
              attachmentGaps=result['attachmentGaps'],assignment=result.get('assignment'),legacy=Path(legacy).as_uri() if legacy else None,
              links=links,artifactLinks=artifact_links,context=context,businessObligations=obligations,
              historicalContext=historical_context,processFacts=process_facts,processTiming=process_timing,
              designReceipt=result.get('qualityDesign'),execution=execution,
              comparisonDesign=result.get('comparisonDesign'),
              missionHandoff=result.get('missionHandoff'),executionStatus=result.get('executionStatus'),
              legacyComparison=result.get('legacyComparison'),assuranceSnapshot=result.get('assuranceSnapshot'),
              planSnapshot=result.get('planSnapshot'),reviewerHistory=result.get('reviewerHistory',[]))
    if (result.get('reviewRecovery') or {}).get('problem')=='REVIEWER_THREAD_REQUIRED':
        view['reviewRecovery']={'problem':'REVIEWER_THREAD_REQUIRED'}
    if result.get('comparisonIntegrity'):
        view['comparisonIntegrity']=result['comparisonIntegrity']
    if result.get('pendingExtensions'):
        view['pendingExtensions']=result['pendingExtensions']
    if as_of and not historical_context:
        view['materialAsOf']=as_of
    if result.get('remoteAttempt'):
        view.update(remoteAttempt=result['remoteAttempt'],reviewMode=result.get('reviewMode'),
                    localFallbackAvailable=result['localFallbackAvailable'])
    view['snapshot']=digest(view)
    return dict(archive_project_html(folder,'current-quality-v1',render_current_quality(view)),snapshot=view['snapshot'])


def archive_project_html(folder, name, html):
    html=html.encode()
    require(len(html)<=4*1024*1024)
    pin=sha256(html).hexdigest()
    output=folder/(name+'-'+pin+'.html')
    if output.exists():
        require(read(output,4*1024*1024)==html)
    else:
        save(output,html)
    return dict(version=1,path=str(output),sha256=pin)


def report_label(value):
    if value is None:
        return None
    label=re.sub(r' +','-',value.strip())
    if (not re.fullmatch(r'[A-Za-z][A-Za-z0-9-]{0,39}',label)
            or label.lower().startswith(('sk-','ghp-','github-pat-'))):
        raise ValueError('REPORT_EXPORT_LABEL')
    return label


def private_export_directory(path):
    directory = path.absolute()
    require(directory.resolve(strict=True) == directory and directory.is_dir())
    info = directory.stat()
    require(info.st_uid == os.getuid() and not info.st_mode & 0o077)
    require(not directory.is_relative_to(Path.home()/'.poochon'))
    require(not any((parent/'.git').exists() or (parent/'.git').is_symlink()
                    for parent in (directory, *directory.parents)))
    return directory


def export_current_report(folder, doc, report, directory, labels):
    """Name a private copy under the existing Mission lock. The archive remains canonical."""
    pin=report['sha256']
    original=Path(report['path'])
    require(original==folder/f'current-quality-v1-{pin}.html')
    raw=read(original,4*1024*1024)
    require(sha256(raw).hexdigest()==pin)
    index=folder/'report-export-index.json'
    state=decode(read(index,1048576),1048576) if index.exists() else dict(v=1,entries=[])
    entries=state['entries']
    require(type(entries) is list)
    assigned={}
    pattern=r'Poochon_\d{8}_\d{6}_(\d{3,})_[A-Za-z][A-Za-z0-9-]{0,39}_[A-Za-z][A-Za-z0-9-]{0,39}\.html'
    for sequence,item in enumerate(entries,1):
        require(type(item) is dict and set(item)=={'sha256','filename','assignedAtUtc','sequence'})
        require(re.fullmatch(r'[a-f0-9]{64}',item['sha256']) and item['sha256'] not in assigned)
        match=re.fullmatch(pattern,item['filename'])
        moment=datetime.fromisoformat(item['assignedAtUtc'])
        require(match and int(match[1])==sequence==item['sequence'] and moment.utcoffset().total_seconds()==0)
        require(item['filename'].startswith(f'Poochon_{moment:%Y%m%d_%H%M%S}_{sequence:03d}_'))
        assigned[item['sha256']]=item
    entry=assigned.get(pin)
    if entry is None:
        moment=datetime.now(timezone.utc)
        sequence=len(entries)+1
        project=labels[0] or f"Project-{doc['project'][:8]}"
        task=labels[1] or f"Acceptance-{doc['mission'].removeprefix('mission-')[:8]}"
        name=f'Poochon_{moment:%Y%m%d_%H%M%S}_{sequence:03d}_{project}_{task}.html'
        entry=dict(sha256=pin,filename=name,assignedAtUtc=moment.isoformat(timespec='seconds'),sequence=sequence)
    output=directory/entry['filename']

    def matches_export():
        if output.is_symlink() or not output.is_file():
            return False
        info=output.stat()
        return (info.st_uid==os.getuid() and not info.st_mode&0o077
                and info.st_size==len(raw) and read(output,4*1024*1024)==raw)

    existing=output.exists() or output.is_symlink()
    if existing and not matches_export():
        raise ValueError('REPORT_EXPORT_CONFLICT')
    if pin not in assigned:
        # Reserve the version's name before copying so interruption cannot create another name.
        entries.append(entry)
        payload=wire(state)
        require(len(payload)<=1048576)
        save(index,payload)
    if not existing:
        with tempfile.NamedTemporaryFile(dir=directory) as copy:
            copy.write(raw)
            copy.flush()
            os.fsync(copy.fileno())
            try:
                os.link(copy.name,output)
            except FileExistsError:
                if not matches_export():
                    raise ValueError('REPORT_EXPORT_CONFLICT')
    return dict(entry,path=str(output))


def quality_process(result):
    """Read observed work and timings from admitted native and retained design receipts."""
    projection=result.get('businessObligations') or {}
    design=result.get('qualityDesign') or {}
    invocation=result.get('qiInvocation') or {}
    rows=projection.get('obligations',[])
    receipts={item['pin']: item for row in rows for item in row.get('receipts',[])
              if item['pin'] in row.get('admittedPins',[]) and item.get('executionTimeline')}
    scope=projection.get('scope') or {}
    facts,timing=[],[]

    def fact(index,role,state,detail):
        facts.append(dict(id=f'QI{index:02d}',role=role,state=state,detail=detail))

    def point(value):
        return datetime.fromisoformat(value.replace('Z','+00:00'))

    remote_design=design.get('source')=='REMOTE_QI'
    if remote_design:
        origin={'LOCAL_HISTORY':'HISTORY_REUSED','STORED_SERVICE_RESULT':'SERVICE_READBACK'}.get(
            invocation.get('designSource'),'RECORDED')
        fact(1,'PRIVATE_QI',origin,'The retained design receipt interprets the original requirement.')
        fact(3,'PRIVATE_QI',origin,'The retained design suggested risks. See the evidence for who confirmed each finding.')
        fact(4,'PRIVATE_QI',origin,' · '.join(item['id'] for item in design.get('uses',[])) or 'The retained receipt records strategy advice.')
        for field,label,unit in (('latencyMs','Recorded Private QI response time','ms'),
                                 ('standardRateUSD','Recorded Private QI rate estimate','USD')):
            if type(design.get(field)) in (int,float):
                timing.append(dict(label=label,value=design[field],unit=unit))
    professional=projection.get('professional') or {}
    if scope.get('candidateBound') and scope.get('reviewer'):
        requirements=(professional.get('requirements') or {}).get('registered')
        risks=(professional.get('coreRisks') or {}).get('registered')
        if type(requirements) is int and requirements > 0:
            fact(1,'REVIEWER','CURRENT',f'The independent reviewer registered {requirements} requirements for this scope.')
        if type(risks) is int and risks > 0:
            fact(3,'REVIEWER','CURRENT',f'The independent reviewer registered {risks} core risks for this scope.')
        if professional.get('strategy') in ('FOCUSED','CHANGE','RELEASE'):
            fact(4,'REVIEWER','CURRENT','The independent reviewer selected the verification strategy for this scope.')
    if receipts:
        fact(2,'HOST','RECORDED','Admitted evidence is bound to the candidate and the project’s native tools.')
        fact(6,'HOST','RECORDED',f'{len(receipts)} current receipts record host execution and independent observations.')
        for role,label in (('primary','Total native host execution'),('readback','Total independent rerun or readback')):
            elapsed=sum((point(run['finishedAt'])-point(run['startedAt'])).total_seconds()
                        for run in (row['executionTimeline'][role] for row in receipts.values()))
            timing.append(dict(label=label,value=round(elapsed,3),unit='seconds'))
        interval=sum((point(row['checkedAt'])-point(row['observedAt'])).total_seconds() for row in receipts.values())
        timing.append(dict(label='Total elapsed time from independent observation to admission',
                           value=round(interval,3),unit='seconds'))
        fact(7,'REVIEWER','RECORDED','The independent reviewer verified the actual execution artifacts.')
    plans=sum(bool(row.get('planFreeze') or row.get('challenge')) for row in rows)
    if plans:
        fact(5,'REVIEWER','CURRENT',f'{plans} current cases have a frozen plan or execution challenge.')
    if projection:
        fact(7,'PUBLIC_CLIENT','CURRENT','The client validated current receipts and applied the registered scope.')
    if result.get('missionHandoff'):
        fact(8,'PUBLIC_CLIENT','CURRENT','The client identified the next action, its owner and recovery conditions.')
    local_only=(not invocation and not remote_design and not result.get('remoteAttempt')
                and result.get('reviewMode')=='LOCAL_REVIEW'
                and result.get('remote')=='NOT_CALLED' and result.get('dispatch')=='NOT_SENT')
    if invocation.get('request')=='NONE' or local_only:
        timing.append(dict(label='Remote QI requests for this report',value=0,unit='calls'))
        if not remote_design:
            fact(4,'PRIVATE_QI','NOT_RUN','This report did not request remote design.')
    # Date the snapshot from the recorded events it contains, even after a
    # candidate change. Only *current admitted* receipts count as work above.
    # Never use an observation's own clock or supplemental notes as a ledger time.
    stamps=[s.get('registeredAt') for s in [scope, *projection.get('scopeHistory',[])]]
    for row in [*rows, *projection.get('history',[])]:
        stamps.extend((row.get('frozenAt'), (row.get('planFreeze') or {}).get('frozenAt')))
        stamps.extend(receipt.get('checkedAt') for receipt in row.get('receipts',[]))
    stamps.extend(result.get('comparisonRecordTimes', []))
    stamps.extend(row['frozenAt'] for row in result.get('pendingExtensions', []))
    stamps.append((result.get('qualityExecution') or {}).get('verifiedAt'))
    # Coverage rows have already been checked against the bound proof and its sources.
    stamps.extend(row['checkedAt'] for row in (result.get('coverage') or {}).get('extensions', []))
    return facts,timing,max(filter(None,stamps),key=point,default=None)


def obligation_artifacts(folder, doc, revision, view, result=None, *, evidence_anchors=None):
    from display import render_obligation_artifact

    links=[]
    seen=set()
    for obligation in [*view['obligations'],*view['history']]:
        for receipt in obligation['receipts']:
            anchor = (evidence_anchors or {}).get(receipt['pin'])
            locate = evidence_reader(folder, anchor, locate=True) if anchor is not None else None
            for evidence in receipt['evidence']:
                path=Path(evidence['path'])
                if path in seen or path.suffix.lower() not in (
                        '.log','.stdout','.stderr','.txt','.json','.jsonl','.ndjson','.md','.csv',
                        '.raw','.tap','.sha256','.pdf','.png','.webp','.jpg','.jpeg'):
                    continue
                seen.add(path)
                try:
                    if locate is None:
                        checked_evidence(evidence)
                        link = path
                    else:
                        link = locate(evidence)
                except (ValueError,RuntimeError,OSError):
                    link = None
                links.append(dict(label=f"{obligation['id']} · {path.name}",kind='EXECUTION_EVIDENCE',
                                  sha256=evidence['sha256'],available=link is not None,
                                  href=link.as_uri() if link is not None else None))
    fields=('id','revision','case','definition','scopeStatus','objective','risk','sourceRefs','prerequisites','dependencies',
            'scope','statusReason','applicability','required','method','evidencePolicy','challenge','planDigest',
            'target','frozenAt','steps','oracle','script','source','evidenceRequirements','planFreeze')
    plans=[{key:row[key] for key in fields if key in row} for row in view['obligations']]
    report=result if result is not None else {}
    report['planSnapshot']=digest([report.get('requestSha256',digest(doc['original'])),revision,view.get('scope'),plans])
    model=dict(mission=doc['mission'],candidate=revision,request=doc['original'],businessObligations=view,
               planSnapshot=report['planSnapshot'],assuranceSnapshot=report.get('assuranceSnapshot'),
               verdict=report.get('missionVerdict',view['verdict']),legacyComparison=report.get('legacyComparison'))
    plan=render_obligation_artifact(model,'TEST_PLAN')
    index=render_obligation_artifact(dict(model,links=links),'EXECUTION_EVIDENCE')
    return dict(TEST_PLAN=archive_project_html(folder,'test-plan-v1',plan),
                EXECUTION_EVIDENCE=archive_project_html(folder,'execution-evidence-v1',index))


def legacy_assurance(plan, result, history, candidate):
    """An original comparison has its own exact-candidate evidence and outcome."""
    if result.get('comparisonIntegrity',{}).get('status')=='UNVERIFIED':
        adverse=result['comparisonIntegrity'].get('recordedFailure')
        return dict(status='FAILURE_UNRESOLVED' if adverse else 'OPEN',reason='REVIEWER_UNVERIFIED')
    old=result.get('missionVerdict')
    last=history[-1] if history and history[-1]['target']==candidate else None
    failed=bool(last and last.get('decision')=='FAIL' and last.get('proof') and
                last.get('pin')==digest([last['anchor'],last['proof'],'FAIL']))
    coverage=result.get('coverage')
    if coverage:
        # The aggregate may fail when the original comparison succeeded.
        old=coverage['baseVerdict']
    if old=='FAIL' or failed and result['status']=='REVIEW_OUTDATED':
        return dict(status='FAIL',reason='CURRENT_COMPARISON_FAILURE')
    if failed:
        return dict(status='FAILURE_UNRESOLVED',reason='CURRENT_FAILURE_ORIGINALS_UNAVAILABLE')
    if plan is None:
        return dict(status='NONE',reason='NO_ORIGINAL_COMPARISON')
    if result['status']=='INDEPENDENT_COMPARISON' and result['verdict']=='PASS' and (
            coverage is None or coverage['baseFresh']):
        return dict(status='PASS',reason='CURRENT_INDEPENDENT_COMPARISON')
    return dict(status='OPEN',reason=result['status'])


def comparison_complete(view, comparison):
    # Independent cases can stand alone unless the reviewed scope explicitly
    # requires the original comparison. An actual failure is complete, not a pass.
    disposition=((view.get('scope') or {}).get('legacyDisposition') or {}).get('status')
    status=comparison['status']
    return (status in ('PASS','FAIL') or
            (status=='NONE' and disposition!='REQUIRED') or
            (status=='OPEN' and disposition in ('DEFERRED','NOT_APPLICABLE')))


def assurance_verdict(view, comparison, coverage=None):
    current=view['verdict']
    original=comparison['status']
    if 'FAIL' in (current,original,(coverage or {}).get('missionVerdict')):
        return 'FAIL'
    if current=='PASS' and comparison_complete(view,comparison):
        return 'PASS'
    if current in ('PASS','PARTIAL') or original=='PASS':
        return 'PARTIAL'
    return 'NOT_VERIFIED'


def extension_progress(result, handoff):
    # The base comparison ran. Frozen additions without receipts are open
    # even when every registered case is decided. Do not infer host activity.
    if result.get('pendingExtensions'):
        from display import pending_guidance
        handoff['state']='PARTIALLY_EXECUTED'
        if result['status']=='INDEPENDENT_COMPARISON' and result.get('missionVerdict')!='FAIL':
            handoff['nextAction']=pending_guidance(result)
        elif 'nextAction' not in handoff:
            handoff['nextAction']=result['next']
    return handoff


def assurance_handoff(result, view, comparison):
    """Recover the next reviewable action from the current Mission, without dispatching work."""
    tasks=[]
    for row in view['obligations']:
        status,reason=row['status'],row['reason']
        policy=row.get('evidencePolicy') or {}
        if row.get('scopeStatus') in ('DEFERRED','NOT_APPLICABLE'):
            phase,role,recovery='DEFERRED','REVIEWER',reason
        elif status=='FAIL' and reason!='ADMITTED_FAILURE':
            phase,role,recovery='BLOCKED','REVIEWER','REVIEW_PRESERVED_FAILURE'
        elif status=='FAIL':
            phase,role='ADMITTED','REVIEWER'
            recovery='REPAIR_AND_RETEST' if any(
                proof.get('findingId') and proof.get('pin') in row.get('admittedPins',[])
                and proof.get('evidenceState')=='ADMITTED' and proof.get('disposition')!='MEASUREMENT_ERROR'
                and any(f.get('id')==proof['findingId'] and f.get('state')=='OPEN' for f in view.get('findings',[]))
                for proof in row.get('receipts',[])) else 'QUALIFY_FAILURE'
        elif status in ('PASS','NOT_APPLICABLE'):
            phase,role,recovery='ADMITTED','REVIEWER','RETAIN_CURRENT_RECEIPT'
        elif policy.get('environment')=='PRODUCTION' or row.get('environment')=='PRODUCTION':
            phase,role,recovery='BLOCKED','OWNER_AND_REVIEWER','READ_CURRENT_STATE_BEFORE_EXECUTION'
        elif status=='BLOCKED':
            phase,role,recovery='BLOCKED','REVIEWER','RESOLVE_DEPENDENCIES'
        elif not row.get('challenge'):
            phase,role,recovery='AWAITING_FREEZE','REVIEWER','FREEZE_CASE'
        else:
            # NOT_RUN means no attempt recorded here. The host may already
            # have executed the frozen check without submitting its receipt.
            phase,role,recovery='AWAITING_EVIDENCE','HOST_AND_REVIEWER','RECOVER_EXISTING_EVIDENCE_FIRST'
        tasks.append(dict(id=row['id'],caseId=(row.get('case') or {}).get('id'),obligationId=row['id'],
            candidate=result['candidate'],role=role,authority='INDEPENDENT_REVIEW' if phase!='BLOCKED'
            else 'VERIFY_CURRENT_AUTHORITY',dependsOn=row.get('blockedBy',[]),expected=row['objective'],
            phase=phase,reason=reason,recovery=recovery,receiptPins=row.get('admittedPins',[])))
    required=[task for row,task in zip(view['obligations'],tasks) if row.get('required')]
    pending=next((task for task in required if task['phase'] in ('AWAITING_FREEZE','AWAITING_EVIDENCE')),None)
    blocked=next((task for task in required if task['phase']=='BLOCKED'),None)
    admitted=any(task['phase']=='ADMITTED' for task in tasks) or comparison['status'] in ('PASS','FAIL')
    required_pending=any(task['phase'] not in ('ADMITTED','DEFERRED')
                         for row,task in zip(view['obligations'],tasks) if row.get('required'))
    compared=comparison_complete(view,comparison)
    complete=not view['openScope'] and not required_pending and compared
    profile=view.get('professional') or {}
    missing=[entry['id'] for name in ('requirements','coreRisks')
             for entry in profile.get(name,{}).get('items',[]) if entry['status']=='NOT_VERIFIED']
    incomplete=bool(profile) and (bool(missing) or not all(profile[k]['confirmedComplete'] for k in ('requirements','coreRisks')))
    complete=complete and not incomplete
    # Losing currency cannot erase an execution on this revision.
    recorded=admitted or bool(result.get('reportHistorical')) or any(
        row.get('reason')=='EVIDENCE_EXPIRED' for row in view['obligations'])
    state='COMPLETED' if complete else 'PARTIALLY_EXECUTED' if recorded else 'BLOCKED' if blocked else 'NOT_STARTED'
    if result.get('status')=='RESPONSE_UNKNOWN':
        action='Recover the existing design response by request ID before any new dispatch.'
    elif any(t['recovery']=='REVIEW_PRESERVED_FAILURE' for t in required):
        action='Review the retained failure and conflicting evidence before assigning a repair.'
    elif any(t['recovery']=='QUALIFY_FAILURE' for t in required):
        action='Have the independent reviewer identify the cause. Register a proven product defect once with the failed receipt. Keep test, environment and evidence issues out of code repair.'
    elif (result.get('reportHistorical') and result['missionVerdict']!='PASS'
          and not any(t['recovery']=='REPAIR_AND_RETEST' for t in required)):
        action=result['next']
    elif result['missionVerdict']=='FAIL':
        from display import coverage_failure
        problem=coverage_failure(result.get('coverage'))
        action=(problem[1] if problem else
                'Send the recorded failure to the original owner. Retest the committed repair against the same expectations.')
    elif result.get('status')=='AWAITING_EVIDENCE' and not compared:
        from display import evidence_first
        action=evidence_first()
    elif pending and pending['reason']=='READY_NOT_ATTEMPTED' and pending['phase']=='AWAITING_EVIDENCE':
        from display import evidence_first
        action=evidence_first()+' Check: '+pending['expected']
    elif pending:
        action=f"{pending['recovery']}: {pending['expected']}"
    elif blocked:
        action=f"{blocked['recovery']}: {blocked['expected']}"
    elif any(r.get('scopeStatus')=='OPTIONAL' and r.get('status')=='FAIL' for r in view['obligations']):
        action='Review optional failures separately before deciding release readiness.'
    elif view['openScope']:
        action='Have the independent reviewer register the complete acceptance scope.'
    elif incomplete:
        action='Review the bounded requirements and risks. Add missing required cases before further verification.'
    elif not compared and comparison['status']=='NONE':
        action='The required original comparison has no plan. Have the independent reviewer check the existing records and freeze the missing design.'
    elif not compared:
        action='Review the original comparison and preserve its evidence before determining its current disposition.'
    else:
        action='Review the delivery decision and remaining scope in the current report.'
    handoff=extension_progress(result,dict(state=state,nextAction=action,tasks=tasks))
    production=[row for row in view['obligations'] if row.get('environment')=='PRODUCTION'
                and row.get('required') and row['status']=='BLOCKED']
    if production:
        handoff['productionAdmission']=dict(status='BLOCKED',execute=False,
            reason='TRUSTED_PRODUCTION_SOURCE_UNAVAILABLE',
            plannedCases=[row['case']['id'] for row in production if row.get('case') and row.get('planFreeze')],
            requiredEvidence=['AUTHORIZED_SINGLE_EXECUTION','INDEPENDENT_AUTHORIZED_READER',
                              'AUTHENTICATED_CANONICAL_WORK_AND_COST'],
            recovery='READ_EXISTING_OPERATION_BEFORE_ANY_EXECUTION')
    return handoff

def revision_at(root, path, ancestor=None, source=None, *, clean=False, project_key=False):
    """Select an explicit registered checkout of the very same repository."""
    env=dict(PATH='/usr/bin:/bin',GIT_NO_LAZY_FETCH='1',GIT_ALLOW_PROTOCOL='',
             GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null')
    def git(d,*args):
        return subprocess.check_output(['/usr/bin/git','--no-replace-objects','-c','core.hooksPath=/dev/null',
            '-c','core.fsmonitor=false','-C',str(d),*args],env=env,timeout=8,stderr=subprocess.DEVNULL)
    require(path.is_absolute() and path.resolve(strict=True)==path)
    def identity(d):
        top,common,head,tree=git(d,'rev-parse','--path-format=absolute','--show-toplevel',
                                  '--git-common-dir','HEAD','HEAD^{tree}').decode().splitlines()
        require(Path(top).resolve()==d and all(re.fullmatch('[a-f0-9]{40}',x) for x in (head,tree)))
        return Path(common).resolve(),dict(commit=head,tree=tree)
    common,rev=identity(path)
    require(identity(root)[0]==common and b'worktree '+os.fsencode(path) in
            git(root,'worktree','list','--porcelain','-z').split(b'\0'))
    if ancestor:
        require(re.fullmatch('[0-9a-f]{40}',ancestor))
        git(path,'merge-base','--is-ancestor',ancestor,rev['commit'])
    if clean:
        require(not git(path,'status','--porcelain','--untracked-files=no'))
    if source is not None:
        file=path/source['file']
        require(file.is_relative_to(path) and file.resolve(strict=True)==file and file!=path)
        blob=read(file,16*1024*1024)
        require(sha256(blob).hexdigest()==source['sha256'] and
                git(path,'show',rev['commit']+':'+str(file.relative_to(path)))==blob)
    if project_key:
        info = common.stat()
        require(info.st_uid == os.getuid())
        return digest([os.getuid(), str(common), info.st_dev, info.st_ino, getattr(info, 'st_birthtime', None)])
    return rev


def installation(*, create=True):
    """Random install, never a Git identity. Keep renewal material outside every checkout."""
    home=Path.home()/'.poochon'
    require(home.resolve()==home and not home.is_relative_to(Path.cwd().resolve()))
    if create:
        home.mkdir(mode=0o700,exist_ok=True)
    require(home.stat().st_uid==os.getuid() and not home.stat().st_mode&0o077)
    path=home/'anonymous-v1'
    def load():
        require(not path.is_symlink() and path.stat().st_uid==os.getuid() and
                path.stat().st_nlink==1 and not path.stat().st_mode&0o077)
        data=decode(read(path,512),512)
        require(set(data)=={'v','install','renew'} and re.fullmatch('[0-9a-f]{32}',data['install'])
                and re.fullmatch('[0-9a-f]{64}',data['renew']))
        return data
    if not create:
        return load()
    with os.fdopen(os.open(home/'anonymous.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600),'r+b') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if not path.exists():
            save(path,wire(dict(v=1,install=os.urandom(16).hex(),renew=os.urandom(32).hex())))
        return load()


def connect(path, key, data=None, timeout=15):
    require(not os.getenv('POOCHON_OFFLINE'))
    c=service_connection(timeout)
    try:
        c.request('GET' if data is None else 'POST',path,body=None if data is None else wire(data),
                  headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
        r=c.getresponse()
        if r.status==204 and path=='/v1/usage':
            return None
        if r.status!=200 and data is None and path.startswith('/v1/requests/'):
            raise RejectedDesign(remote_problem(r,recovery=True))
        require(r.headers.get_content_type()=='application/json')
        result=decode(r.read(65537),65536,versions=(1,3)) if r.status==200 else None
        require(result is not None)
        return result
    finally:
        c.close()


def activate_anonymous(*, refresh=False, telemetry=False, cached_only=False):
    require(not (cached_only and refresh))
    data=installation(create=False) if cached_only else installation()
    path=Path.home()/'.poochon'/'anonymous-session'
    def valid(a):
        return (set(a)=={'v','install','expires','version','token'} and a['install']==data['install']
                and type(a['expires']) is int and a['expires']>time.time()+30
                and re.fullmatch('[0-9a-f]{40}',a['version'])
                and re.fullmatch('[a-zA-Z0-9_-]{100,1024}={0,2}',a['token']))
    if not refresh and path.is_file() and not path.is_symlink() and not path.stat().st_mode&0o077:
        try:
            a=decode(read(path,2048),2048)
            if valid(a):
                return a
        except (OSError,KeyError,TypeError,ValueError):
            pass
    require(not cached_only)
    a=connect('/v1/identity',data['renew'],dict(install=data['install']),1.5 if telemetry else 65)
    require(valid(a))
    save(path,wire(a))
    return a


def project_packet(doc, user, brief, version, *, design_version=None):
    """The coding host sends only the specifically authorized abstract brief."""
    require(set(brief)=={'action','expected','mechanism','observables'})
    for k in ('action','expected','mechanism'):
        require(re.fullmatch(r"[a-z ,.'?-]{8,500}",brief[k]) and
                not re.search(r'[a-z]{24}|[a-z][.][a-z]|--|sk-',brief[k]))
    fields=brief['observables']
    require(isinstance(fields,list) and 1<=len(fields)<=12 and len(set(fields))==len(fields))
    for name in fields:
        require(2<=len(name)<=64 and re.fullmatch('[a-z]+(?:_[a-z]+)*',name))
    m=digest([user,"open",doc['mission']])
    c=digest(brief)
    # No Git identifier, original request, path, or attachment leaves the machine.
    token=digest([m,version])[:40]
    negotiated={}
    if design_version is not None:
        require(re.fullmatch('[0-9a-f]{40}',design_version))
        negotiated=dict(designFormat=STRATEGY_FORMAT,designVersion=design_version)
    return dict(v=3,brief=brief,mission=m,candidate=token,contractDigest=c,
                requestId=digest([user,'open',digest(user),m,token,c,*negotiated.values()]),**negotiated)


def check_design(reply, packet, version):
    require(reply['mode']=='REMOTE_LLM' and reply['version']==version
            and all(reply[k]==packet[k] for k in ('v','mission','candidate','requestId','contractDigest'))
            and reply['requestSha256']==digest(packet))
    design_format=packet.get('designFormat')
    if design_format is None:
        require('designFormat' not in reply)
    else:
        require(design_format==reply.get('designFormat')==STRATEGY_FORMAT and packet['designVersion']==version)
        require(set(reply)=={'v','mission','candidate','requestId','contractDigest','mode','requestSha256',
                            'version','designFormat','proposal','inference','adviceTrace'})
    call,=reply['inference']
    require(call['fallback'] is False and call['jev'] is False and
            re.fullmatch(r'gpt-6\.2-sol(?:-\d{4}-\d\d-\d\d)?',call['actualModel']) and
            re.fullmatch('[a-zA-Z0-9_-]{4,160}',call['providerRequestId']))
    usage=call['usage']
    i,o=usage['input_tokens'],usage['output_tokens']
    require(type(i) is type(o) is int and 0<i<=4000 and 0<o<=2600 and usage['total_tokens']==i+o)
    plan,trace=reply['proposal'],reply['adviceTrace']
    require(trace['subject']=='DESIGN_ONLY' and trace['designDigest']==digest(plan)
            and 1<=len(plan['knowledgeIds'])<=2 and [u['id'] for u in trace['uses']]==plan['knowledgeIds']
            and all(isinstance(u['why'],str) and u['why'].strip() for u in trace['uses']))
    words={'interpretation','investigation','risk','observation','oracleDesign','next'}
    if 'strategy' in plan:
        require(design_format==STRATEGY_FORMAT and plan['strategy'] in NON_PAIR_STRATEGIES
                and set(plan)==words|{'strategy','knowledgeIds'} and all(isinstance(plan[w],str)
                and plan[w].strip() and len(plan[w])<=500 and plan[w].isprintable() for w in words))
        return plan
    words.update(('control','variant'))
    require(set(plan)==words|{'checks','knowledgeIds'} and all(isinstance(plan[w],str)
            and 0<len(plan[w])<=500 and plan[w].isprintable() for w in words)
            and plan['variant'].strip().casefold()!=plan['control'].strip().casefold())
    require(sorted(x['field'] for x in plan['checks'])==sorted(packet['brief']['observables']))
    for x in plan['checks']:
        require(set(x)=={'field','control','variant'} and type(x['control']) is type(x['variant']) is bool)
    return plan


def local_review_available(folder):
    return not any((folder/name).exists() for name in
                   ('design.json','design-pin','review-pin','reviewer','runs.json','local-design.json'))


def read_dispatch(folder, result):
    event=decode(read(folder/'dispatch.json'),65536)
    require(event['request']==result['requestSha256'])
    if event.get('anonymous'):
        result['requestId']=event['packet']['requestId']
    return event


PRE_DISPATCH_STAGES = {
    'REMOTE_IDENTITY_UNAVAILABLE':'Remote identity could not be confirmed.',
    'REMOTE_DESIGN_CAPABILITIES_UNVERIFIED':'The service did not confirm strategy-1.',
}


def retain_pre_dispatch_failure(folder, result, revision, stage):
    """Keep a bounded failure receipt without making a dispatch claim."""
    require(stage in PRE_DISPATCH_STAGES and not (folder/'dispatch.json').exists())
    receipt=dict(v=1,request=result['requestSha256'],target=revision,stage=stage)
    pin=digest(receipt)
    path=folder/('pre-dispatch-'+pin+'.json')
    if path.exists():
        require(read(path,4096)==wire(receipt))
    else:
        save(path,wire(receipt))
    save(folder/'pre-dispatch-current',pin.encode('ascii'))
    project_pre_dispatch_failure(folder,result)


def project_pre_dispatch_failure(folder, result):
    pointer=folder/'pre-dispatch-current'
    if not pointer.exists():
        return None
    pin=read(pointer,64).decode('ascii')
    require(re.fullmatch('[a-f0-9]{64}',pin))
    receipt=decode(read(folder/('pre-dispatch-'+pin+'.json'),4096),4096)
    require(digest(receipt)==pin and receipt['request']==result['requestSha256'])
    attempt=dict(status='REMOTE_UNAVAILABLE',outcome='NOT_STARTED',cost='NOT_INCURRED',
                 reason=receipt['stage'],target=receipt['target'],failureSha256=pin)
    available=local_review_available(folder) and not (folder/'local-assignment').exists()
    next_step=PRE_DISPATCH_STAGES[receipt['stage']]+' No design request was sent.'
    if available:
        next_step+=' Retry explicitly when available or choose independent local review within the current Mission scope.'
    result.update(status='REMOTE_UNAVAILABLE',remote='UNAVAILABLE',dispatch='NOT_SENT',
                  problem=dict(stage=receipt['stage']),remoteAttempt=attempt,
                  localFallbackAvailable=available,next=next_step)
    return attempt


def read_unfinished_remote_attempt(folder, result):
    if (folder/'dispatch.json').exists():
        return project_remote_attempt(folder,read_dispatch(folder,result),result)
    return project_pre_dispatch_failure(folder,result)


def retain_recovery_problem(folder, event, detail):
    receipt=dict(v=1,dispatch=digest(event),detail=detail)
    pin=digest(receipt)
    path=folder/('recovery-'+pin+'.json')
    if path.exists():
        require(read(path,8192)==wire(receipt))
    else:
        save(path,wire(receipt))
    save(folder/'recovery-current',pin.encode('ascii'))


def project_remote_attempt(folder, event, result):
    """Project the attempt separately from whichever source owns the current review."""
    attempt=dict(dispatchSha256=digest(event),status='RESPONSE_UNKNOWN',outcome='UNKNOWN',cost='UNKNOWN')
    failure=folder/'unverified.json'
    if failure.exists():
        original=decode(read(failure,8192),8192)
        require(original['dispatch']==attempt['dispatchSha256'])
        attempt['failureSha256']=digest(original)
        result['problem']=original['detail']
    recovery=folder/'recovery-current'
    if recovery.exists():
        pin=read(recovery,64).decode('ascii')
        require(re.fullmatch('[a-f0-9]{64}',pin))
        recovered=decode(read(folder/('recovery-'+pin+'.json'),8192),8192)
        require(recovered['dispatch']==attempt['dispatchSha256'] and digest(recovered)==pin)
        attempt['recoverySha256']=pin
        result['recoveryProblem']=recovered['detail']
    detail=result.get('recoveryProblem') or result.get('problem',{})
    stage,http=detail.get('stage'),detail.get('http')
    if stage in NO_MODEL_STAGES and NO_MODEL_STAGES[stage]==http and not recovery.exists():
        attempt.update(status=stage,outcome='NOT_STARTED',cost='NOT_INCURRED')
    elif http==409 and stage in LEDGER_STAGES and detail.get('ledgerStatus')==stage:
        attempt['status']=LEDGER_STAGES[stage]
        if stage=='FAILED':
            attempt['outcome']='FAILED'
    elif stage in ('REMOTE_QI_FAILED','REMOTE_QI_TIMEOUT'):
        attempt['status']=stage
    fallback=' If the current scope permits, choose independent local review with --local-review --assign in this Mission.'
    if attempt['outcome']=='NOT_STARTED':
        next_step='The service reported that no model call started. Keep the original attempt.'
    elif attempt['outcome']=='FAILED':
        next_step='The service recorded a failed design. Keep the attempt and its unresolved cost.'
    else:
        next_step='Keep the original attempt. If authorized and available, use --recover for a read-only lookup.'
    status=attempt['status']
    available=local_review_available(folder) and not (folder/'local-assignment').exists()
    result.update(status=status,dispatch='CLAIMED',remoteAttempt=attempt,
                  remote={'NOT_STARTED':'NOT_CALLED','FAILED':'FAILED','UNKNOWN':'UNKNOWN'}[attempt['outcome']],
                  localFallbackAvailable=available,next=next_step+(fallback if available else ''))
    return attempt


def get_plan(folder, request, revision, result, args, current):
    record=folder/'design.json'
    claim=folder/'dispatch.json'
    invocation=dict(request='NONE',designSource='NONE')
    result['qiInvocation']=invocation
    if args.design:
        raw=read(args.brief,4096) if args.brief else sys.stdin.buffer.read(4097)
        require(len(raw)<=4096)
        data=json.loads(raw,object_pairs_hook=unique)
        require(len(wire(data))<=4096 and not result['attachmentGaps'])
    if not claim.exists():
        if not args.design and (folder/'pre-dispatch-current').exists():
            project_pre_dispatch_failure(folder,result)
            return None
        require(args.design and not record.exists() and current(request['candidate'])==revision)
        user=installation()['install']
        packet=project_packet(request,user,data,revision)
        try:
            identity=activate_anonymous(refresh=True)
        except Exception:
            retain_pre_dispatch_failure(folder,result,revision,'REMOTE_IDENTITY_UNAVAILABLE')
            return None
        require(current()==revision and identity['install']==user)
        if args.design_strategy:
            try:
                capabilities=connect('/v1/design-capabilities',identity['token'])
                require(type(capabilities['v']) is int and capabilities['v']==1
                        and capabilities['version']==identity['version']
                        and isinstance(capabilities['formats'],list) and STRATEGY_FORMAT in capabilities['formats'])
            except (KeyError, TypeError, ValueError, OSError, http.client.HTTPException):
                retain_pre_dispatch_failure(folder,result,revision,'REMOTE_DESIGN_CAPABILITIES_UNVERIFIED')
                return None
            packet=project_packet(request,user,data,revision,design_version=identity['version'])
            require(current()==revision)
        event=dict(v=1,packet=packet,version=identity['version'],target=revision,
                   request=result['requestSha256'],anonymous=True)
        save(claim,wire(event))
        try:
            invocation['request']='DESIGN_POST_ATTEMPTED'
            reply=remote(identity['token'],packet)
            require(type(reply) is Delivered)
            check_design(reply,packet,event['version'])
        except Exception as exc:
            detail=exc.args[0] if isinstance(exc,RejectedDesign) else dict(stage='NO_VERIFIED_RESPONSE')
            save(folder/'unverified.json',wire(dict(v=1,dispatch=digest(event),detail=detail)))
        else:
            save(record,wire(dict(v=1,dispatch=digest(event),reply=reply)))
            save(folder/'design-pin',digest(reply).encode('ascii'))
    event=read_dispatch(folder,result)
    packet=event['packet']
    if args.design:
        require(data==packet['brief'] and args.design_strategy==('designFormat' in packet))
    pinfile=folder/'design-pin'
    if not pinfile.exists():
        attempt=project_remote_attempt(folder,event,result)
        if not args.recover:
            return None
        require(current()==event['target'] and not result['attachmentGaps'])
        if record.exists():
            # Resume a verified reply interrupted between the two local writes.
            saved=decode(read(record,131072),131072)
            require(saved['dispatch']==digest(event))
            reply=saved['reply']
            check_design(reply,packet,event['version'])
        else:
            if attempt['outcome']!='UNKNOWN':
                return None
            if event.get('anonymous') is not True:
                return None
            detail=dict(stage='RECOVERY_IDENTITY_UNAVAILABLE')
            try:
                identity=activate_anonymous(cached_only=True)
                require(project_packet(request,identity['install'],packet['brief'],revision,
                                       design_version=packet.get('designVersion'))==packet)
                detail=dict(stage='RECOVERY_RESPONSE_UNVERIFIED')
                invocation['request']='RESULT_GET_ATTEMPTED'
                reply=connect('/v1/requests/'+packet['requestId'],identity['token'])
                check_design(reply,packet,event['version'])
            except (OSError,ValueError,KeyError,TypeError,RuntimeError,http.client.HTTPException) as exc:
                if isinstance(exc,RejectedDesign):
                    detail=exc.args[0]
                retain_recovery_problem(folder,event,detail)
                project_remote_attempt(folder,event,result)
                return None
            save(record,wire(dict(v=1,dispatch=digest(event),reply=reply)))
        save(pinfile,digest(reply).encode('ascii'))
        for field in ('problem','recoveryProblem','remoteAttempt','localFallbackAvailable'):
            result.pop(field,None)
    receipt=decode(read(record,131072),131072)
    reply=receipt['reply']
    require(receipt['dispatch']==digest(event) and read(pinfile).decode()==digest(reply))
    plan=check_design(reply,packet,event['version'])
    require(current()==revision)
    if invocation['request']=='DESIGN_POST_ATTEMPTED':
        # A successful POST can itself replay a prior server result.
        invocation['designSource']='DESIGN_POST_RESPONSE'
    elif invocation['request']=='RESULT_GET_ATTEMPTED':
        invocation['designSource']='STORED_SERVICE_RESULT'
    else:
        invocation['designSource']='LOCAL_HISTORY'
    result.update(remote='SERVICE_RESPONSE',dispatch='DELIVERED',reviewMode='REMOTE_QI',designDigest=digest(plan),
                  version=event['version'],requestId=packet['requestId'],brief=packet['brief'],acceptance='OPEN')
    if 'strategy' in plan:
        require(not any((args.freeze,args.verify,args.retry_execution,args.extend,args.extension)))
        result.update(status='ADVISORY_STRATEGY_RECEIVED',strategyAdvice=plan,
                      next='Assign an independent native reviewer to define and freeze a separate business obligation.')
        return event,reply,None
    result.update(assignment={k:plan[k] for k in ('investigation','risk','control','variant','observation')},
                  status='DESIGN_RECEIVED',
                  next='Assign an independent reviewer, investigate and freeze the checks before running.')
    return event,reply,plan


def snapshot(path):
    p=Path(path)
    require(p.is_absolute() and p.resolve(strict=True)==p)
    return dict(path=str(p),sha256=sha256(read(p,16*1024*1024)).hexdigest())


def checked_evidence(ref, maximum=16*1024*1024):
    require(type(ref) is dict and set(ref) == {'path', 'sha256'})
    path = Path(ref['path'])
    require(path.is_absolute() and path.resolve(strict=True) == path)
    raw = read(path, maximum)
    require(sha256(raw).hexdigest() == ref['sha256'])
    return raw


def _read_retained_evidence(directory, name, expected, maximum):
    require(directory.resolve(strict=True) == directory)
    directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory_fd)
        require(info.st_uid == os.getuid() and not info.st_mode & 0o077)
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and info.st_nlink == 1
                    and not info.st_mode & 0o077 and info.st_size <= maximum)
            raw = stream.read(maximum + 1)
        require(len(raw) <= maximum and sha256(raw).hexdigest() == expected)
        return raw
    finally:
        os.close(directory_fd)


def _retained_evidence_name(ref):
    require(valid_witness(ref['sha256']))
    suffix = Path(ref['path']).suffix.lower()
    return 'evidence-' + ref['sha256'] + (suffix if re.fullmatch(r'\.[a-z0-9]{1,8}', suffix) else '')


def evidence_reader(folder, anchor, *, locate=False):
    """Resolve previously pinned bytes while keeping the logical original path."""
    directory = Path(evidence_location(folder, digest(anchor), create=False)['directory'])
    def read_ref(ref, maximum=16*1024*1024):
        path = Path(ref['path'])
        try:
            raw = checked_evidence(ref, maximum)
        except FileNotFoundError:
            # A replaced/symlinked path or modified live original remains invalid evidence.
            require(path.resolve(strict=False) == path)
            name = _retained_evidence_name(ref)
            try:
                raw = _read_retained_evidence(directory, name, ref['sha256'], maximum)
            except FileNotFoundError:
                # Existing Mission archives used the name of the original file.
                name = path.name
                raw = _read_retained_evidence(directory, name, ref['sha256'], maximum)
            path = directory/name
        return path if locate else raw
    return read_ref


def retain_evidence(folder, anchor, refs):
    """Keep checked copies after original-only admission under the Mission lock."""
    directory = Path(evidence_location(folder, digest(anchor), create=True)['directory'])
    for ref in refs:
        raw = checked_evidence(ref)
        name = _retained_evidence_name(ref)
        try:
            _read_retained_evidence(directory, name, ref['sha256'], 16*1024*1024)
        except FileNotFoundError:
            save(directory/name, raw)
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


_THREAD_ID = r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}'


def _native_records(thread):
    """Only the named actor's original and resumed Codex transcripts."""
    require(re.fullmatch(_THREAD_ID, thread))
    directory = Path.home()/'.codex'/'sessions'
    require(directory.resolve() == directory)
    seen = set()
    for path in directory.glob('*/*/*/rollout-*-' + thread + '*.jsonl'):
        match = re.fullmatch(r'rollout-.+-' + thread + r'(?:_(' + _THREAD_ID + r'))?\.jsonl', path.name)
        if not match:
            continue
        segment = match.group(1)
        require(segment not in seen)
        seen.add(segment)
        require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_uid == os.getuid()
                and not path.stat().st_mode & 0o022)
        with path.open('rb') as stream:
            head = stream.readline(65537)
        require(0 < len(head) <= 65536)
        row = json.loads(head, object_pairs_hook=unique)
        require(row['type'] == 'session_meta' and row['payload']['id'] == thread)
        yield path, row['payload'], sha256(head).hexdigest()


def native_session(thread):
    """Child ancestry still requires a single unambiguous native record."""
    record, = _native_records(thread)
    return record


def _check_review_interpreter(prefix):
    """Accept a direct Python call, optionally under the exact offline profile."""
    if prefix[:1] == ['env']:
        require(prefix[1:2] == ['POOCHON_OFFLINE=1'])
        prefix = prefix[2:]
        if prefix[:1] == ['/usr/bin/sandbox-exec']:
            require(prefix[1:3] == ['-p', '(version 1)(allow default)(deny network*)'])
            prefix = prefix[3:]
    require(prefix and Path(prefix[0]).is_absolute() and
            Path(prefix[0]).resolve(strict=True) == Path(sys.executable).resolve(strict=True) and
            all(re.fullmatch('-[IBESs]+', x) for x in prefix[1:]))


def _claude_records(session, kind):
    """Private records written by the installed Claude Code hook for this session only."""
    require(re.fullmatch('[a-zA-Z0-9_-]{1,96}',session))
    folder=Path.home()/'.poochon'/'hosts'/'claude-code'/session
    if not folder.exists():
        return
    require(folder.resolve()==folder)
    for parent in (folder,folder.parent,folder.parents[1],folder.parents[2]):
        state=parent.stat()
        require(state.st_uid==os.getuid() and not state.st_mode&0o077)
    for path in folder.glob(kind+'-*.json'):
        state=path.lstat()
        require(not path.is_symlink() and state.st_uid==os.getuid() and not state.st_mode&0o077)
        row=json.loads(read(path),object_pairs_hook=unique)
        key=row['agent' if kind=='agent' else 'call']
        require((row['v']==1 or (kind=='call' and row['v']==2)) and (kind=='done' or row['session']==session) and
                path.name==kind+'-'+key+'.json')
        yield path,row


def claude_actor(session, agent, kind):
    if agent is None:
        return session
    # A fork inherits the developer's conversation. Only the clean reviewer agent qualifies.
    require(isinstance(kind,str) and kind in ('poochon-reviewer','poochon:poochon-reviewer') and
            isinstance(agent,str) and re.fullmatch('[a-zA-Z0-9_-]{1,96}',agent))
    require(len(session)+len(agent)<128)
    return session+'_'+agent


def claude_review_call(value, witness):
    """Bind the running command to one live tool call recorded by Claude Code."""
    if not witness or witness!=snapshot(value)['sha256']:
        raise ValueError('REVIEWER_HOST_UNVERIFIED')
    session=project_host()[1]
    try:
        completed={row['call'] for _,row in _claude_records(session,'done')}
        matches=[]
        binding=digest([str(Path(sys.executable).resolve(strict=True)),str(Path.cwd().resolve()),sys.argv])
        for path,row in _claude_records(session,'call'):
            # Older hook records remain historical only. Never reuse an old
            # command as authorization for an invocation in the new Runtime.
            if row['call'] in completed or row['v']!=2 or row['binding']!=binding:
                continue
            age=(datetime.now(timezone.utc)-datetime.fromisoformat(row['at'])).total_seconds()
            if not 0<=age<=120:
                continue
            matches.append((claude_actor(session,row['agent'],row['agentType']),
                            digest([row['session'],row['agent'],row['call'],row['at'],witness])))
        match,=matches
    except (KeyError,TypeError,ValueError,OSError) as error:
        raise ValueError('REVIEWER_HOST_UNVERIFIED') from error
    return match


def claude_child(owner, reviewer):
    """The host started this clean reviewer from the owner's session."""
    pins=[digest(row) for _,row in _claude_records(owner,'agent')
          if claude_actor(owner,row['agent'],row['agentType'])==reviewer]
    pin,=pins
    return pin


def host_review_call(actor, value, witness):
    """Use the evidence of the host that is running this command."""
    if project_host()[0]=='claude-code':
        found,pin=claude_review_call(value,witness)
        require(found==actor)
        return pin
    return native_review_call(actor,value,witness)


def native_review_call(actor, value, witness):
    """Corroborate a current literal native command, not a claim in its input file."""
    require(witness==snapshot(value)['sha256'])
    # Never pick the newest transcript. Require a single live, matching
    # tool call across all segments of the current native session.
    matches = []
    for path, _, header in _native_records(actor):
        pin = _pending_review(path, header, witness)
        if pin is not None:
            matches.append(pin)
    if len(matches) != 1:
        raise ValueError('REVIEWER_HOST_UNVERIFIED')
    return matches[0]


def _pending_review(path, header, witness):
    with path.open('rb') as log:
        size=log.seek(0,os.SEEK_END)
        log.seek(max(0,size-524288))
        if size>524288:
            log.readline()
        lines=log.read(524288).splitlines()
    completed=set()
    pending=[]
    for line in reversed(lines):
        if not (b'function_call' in line or b'custom_tool_call' in line):
            continue
        event=json.loads(line)
        if event.get('type')!='response_item':
            continue
        item=event['payload']
        kind=item.get('type')
        if kind in ('function_call_output','custom_tool_call_output'):
            completed.add(item.get('call_id'))
            continue
        if item.get('call_id') in completed or witness.encode() not in line:
            continue
        if kind=='function_call' and item.get('name')=='exec_command':
            payload=json.loads(item['arguments'])
        elif kind=='custom_tool_call' and item.get('name')=='exec':
            match=re.fullmatch(r'\s*const r\s*=\s*await tools\.exec_command\((\{.*\})\);\s*text\(r\.output\);\s*',
                               item.get('input',''),re.S)
            if not match:
                continue
            try:
                payload=json.loads(match.group(1))
            except json.JSONDecodeError as error:
                raise ValueError('REVIEW_CALL_JSON_REQUIRED') from error
        else:
            continue
        require(Path(payload['workdir']).resolve(strict=True)==Path.cwd().resolve())
        argv=shlex.split(payload['cmd'])
        require(len(argv)>len(sys.argv) and argv[-len(sys.argv):]==sys.argv)
        _check_review_interpreter(argv[:-len(sys.argv)])
        at=datetime.fromisoformat(event['timestamp'].replace('Z','+00:00'))
        if 0 <= (datetime.now(timezone.utc) - at).total_seconds() <= 120:
            pending.append(digest([header, item['call_id'], event['timestamp'], witness]))
    require(len(pending) <= 1)
    return pending[0] if pending else None


def reviewer_history(original, state, doc, reply, request):
    current=original
    permitted={original}
    records=state.get('reviewerContinuations',[])
    for stored in records:
        record={k:v for k,v in stored.items() if k!='pin'}
        require(stored['pin']==digest(record) and stored['from']==current and stored['to'] not in permitted and
                stored['owner']==doc['thread'] and stored['contract']==doc['contractDigest'] and stored['request']==request and
                (stored['design'] is None or stored['design']==digest(reply)))
        current=stored['to']
        permitted.add(current)
    return current,permitted,records


def continue_reviewer(args, state_path, state, doc, result, revision, reply, history):
    active,permitted,records=history
    data=decode(read(args.continue_reviewer),65536)
    require(set(data)=={'v','previous','reviewer','target','reason'} and data['v']==1 and
            data['target']==revision and data['reason'] in ('UNAVAILABLE','HOST_RESTARTED','CAPACITY_LIMIT'))
    replacement=data['reviewer']
    require(replacement!=doc['thread'])
    try:
        call=host_review_call(doc['thread'],args.continue_reviewer,args.host_witness)
    except (KeyError,TypeError,ValueError,OSError):
        result.update(status='REVIEWER_CONTINUATION_BLOCKED',reviewer=active,
                      next='Check the existing handoff before submitting only the continuation from the original owner session.',
                      reviewRecovery=dict(owner='ORIGINAL_SESSION',operation='--continue-reviewer',
                                          nativeCall=_review_instruction(result['host'],continuation=True)))
        return result
    if records and replacement==active:
        row=records[-1]
        require(row['from']==data['previous'] and row['target']==revision and row['reason']==data['reason'])
    else:
        require(data['previous']==active and replacement not in permitted)
        try:
            if doc.get('host')=='claude-code':
                child=claude_child(doc['thread'],replacement)
            else:
                _,meta,child=native_session(replacement)
                origin=meta['source']['subagent']['thread_spawn']
                require(origin['parent_thread_id']==doc['thread'] and origin['depth']>0)
        except (KeyError,TypeError,ValueError,OSError):
            result.update(status='REVIEWER_CONTINUATION_BLOCKED',reviewer=active,
                          next='Use an actual native independent reviewer and an owner command visible in the local host. Preserve the original review.')
            return result
        row=dict(v=1,owner=doc['thread'],contract=doc['contractDigest'],request=result['requestSha256'],
                 target=revision,design=digest(reply) if reply else None,reason=data['reason'],
                 evidence=digest([state['runs'],state.get('coverageExtensions',[])]),
                 hostCall=call,nativeChild=child,**{'from':active,'to':replacement})
        row['pin']=digest(row)
        state['reviewerContinuations']=[*records,row]
        payload=wire(state)
        require(len(payload)<=1048576)
        save(state_path,payload)
    result.update(status='REVIEWER_CONTINUED',reviewer=replacement,reviewerContinuation=row['pin'],
                  next='Open the existing Mission. Retain completed reviews and freeze a fresh challenge for unfinished work.')
    return result


def failed_execution(recovery, anchor):
    """Authenticate the original attempt by its freeze and reviewed native receipt."""
    need={'kind','review','execution','stdout','stderr'}
    require(set(recovery)==need)
    kind=recovery['kind']
    require(kind in ('TEST_SCRIPT','ENVIRONMENT','INSTRUMENTATION','EVIDENCE_INSUFFICIENT',
                     'INDEPENDENCE_INSUFFICIENT'))
    note=recovery['review']
    require(isinstance(note,str) and 12<=len(note.strip())<=1500)
    paths=[snapshot(recovery[k]) for k in ('execution','stdout','stderr')]
    require(len({item['path'] for item in paths})==3 and
            all(item['path']!=anchor['script']['path'] for item in paths))
    payloads=[read(Path(item['path']),16*1024*1024) for item in paths]
    require(all(sha256(b).hexdigest()==item['sha256'] for item,b in zip(paths,payloads)))
    require(len(payloads[0])<=65536)
    run=json.loads(payloads[0],object_pairs_hook=unique)
    challenge=digest(anchor)
    require(run['candidate']==anchor['target']['commit'] and run['tree']==anchor['target']['tree'] and
            run['challenge']==challenge and run['scriptSha256']==anchor['script']['sha256'])
    parse=lambda ts:datetime.fromisoformat(ts.replace("Z","+00:00"))
    require(parse(anchor['frozenAt'])<=parse(run['startedAt'])<=parse(run['finishedAt'])<=datetime.now(timezone.utc))
    command=run['command']
    require(isinstance(command,str) and 4<=len(command.strip())<=1200 and challenge in command and
            anchor['script']['path'] in command and
            not re.search(r"(?i)bearer |sk-(?:proj-)?[A-Za-z_0-9-]{18,}|password=|api[_-]?key=",command))
    code=run['exitCode']
    require(type(code) is int and (code!=0 or kind in ('EVIDENCE_INSUFFICIENT','INDEPENDENCE_INSUFFICIENT')))
    failure=dict(kind=kind,review=note,reviewer=anchor['reviewer'],exitCode=code,challenge=challenge,
                 startedAt=run['startedAt'],finishedAt=run['finishedAt'])
    return failure,dict(zip(('receipt','stdout','stderr'),zip(paths,payloads)))


def archive_failure(folder, failure, files):
    for role,(source,raw) in files.items():
        dest=folder/('execution-'+source['sha256']+'.raw')
        if not dest.exists():
            save(dest,raw)
        require(snapshot(dest)['sha256']==source['sha256'])
        failure[role]=dict(path=str(dest),sha256=source['sha256'],original=source['path'])


def attempt_history(history):
    previous=None
    attempts=[]
    blocked=set()
    for row in history:
        anchor=row['anchor']
        challenge=digest(anchor)
        if 'retryOf' in row:
            require(previous is not None and previous.get('failure') and
                    row['retryOf']==anchor['retryOf']==digest(previous['anchor']) and
                    all(anchor[k]==previous['anchor'][k] for k in ('target','source','design','reviewer','request')))
        if 'reviewerResumes' in row:
            require(previous is not None and 'proof' not in previous and
                    row['reviewerResumes']==anchor['reviewerResumes']==digest(previous['anchor']) and
                    anchor['reviewer']!=previous['anchor']['reviewer'] and
                    all(anchor[k]==previous['anchor'][k] for k in ('target','source','script','design','request')))
            if attempts[-1]['state']=='AWAITING_EVIDENCE':
                attempts[-1]['state']='REVIEWER_SUPERSEDED'
        entry=dict(challenge=challenge,commit=anchor['target']['commit'],state=row.get('decision','AWAITING_EVIDENCE'))
        if not witnessed_comparison(row):
            entry['reviewerIntegrity']='UNVERIFIED'
        if 'failure' in row:
            failure=row['failure']
            require(failure['challenge']==challenge and 'proof' not in row)
            for role in ('receipt','stdout','stderr'):
                item=failure[role]
                require(snapshot(item['path'])==dict(path=item['path'],sha256=item['sha256']))
                blocked.update((item['path'],item['sha256'],item['original']))
            entry.update(state='EXECUTION_FAILED',failure=failure)
        if 'retryOf' in row:
            entry['retryOf']=row['retryOf']
        if 'reviewerResumes' in row:
            entry['reviewerResumes']=row['reviewerResumes']
        attempts.append(entry)
        previous=row
    return attempts,blocked


def compare_project(plan, anchor, measured):
    require(set(measured)=={'v','challenge','observations'} and measured['challenge']==digest(anchor))
    actual=measured['observations']
    require(set(actual)=={'control','variant'})
    rows=[]
    for branch in ('control','variant'):
        require(set(actual[branch])=={x['field'] for x in plan['checks']})
        for x in plan['checks']:
            value=actual[branch][x['field']]
            require(type(value) is bool)
            rows.append(dict(name=('对照' if branch=='control' else '变体')+' · '+x['field'],
                        expected=str(x[branch]),actual=str(value),status='PASS' if x[branch]==value else 'FAIL'))
    return rows


def business_failure_completion(raw, anchor, exit_code):
    """Accept a bounded terminal record, never an exit code alone, for a business FAIL."""
    marker=b'POOCHON_COMPLETION '
    lines=raw.splitlines()
    records=[line for line in lines if line.startswith(marker)]
    if len(records)!=1 or lines[-1]!=records[0]:
        raise EvidenceRecordError('Completed business failures require one final POOCHON_COMPLETION line in both originals. Preserve the outputs. Never append a missing record after execution.')
    record=decode(records[0][len(marker):],8192)
    require(set(record)=={'v','challenge','completed','businessStatus','exitCode'} and
            type(record['v']) is int and record['v']==1 and record['challenge']==digest(anchor) and
            record['completed'] is True and record['businessStatus']=='FAIL' and
            type(record['exitCode']) is int and record['exitCode'] in (0,1) and
            record['exitCode']==exit_code)


def native_evidence(run,anchor,raw,observed,now,*,coverage=False,replay_ref=None,read_ref=checked_evidence):
    """Reopen the two originals. The reviewer still has to establish execution and meaning."""
    require(set(run)=={'command','startedAt','finishedAt','count','exitCode','replay','extracts'})
    require(type(run['exitCode']) is int and (run['exitCode']==0 or coverage and run['exitCode']==1)
            and type(run['count']) is int and run['count']>0)
    require(isinstance(run['command'],str) and 4<=len(run['command'].strip())<=1200
            and not re.search(r"(?i)bearer |sk-(?:proj-)?[A-Za-z_0-9-]{18,}|password=|api[_-]?key=",run['command']))
    parse=lambda ts:datetime.fromisoformat(ts.replace("Z","+00:00"))
    require(parse(anchor['frozenAt'])<=parse(run['startedAt'])<=parse(run['finishedAt'])<=parse(now))
    replay = snapshot(run['replay']) if replay_ref is None else replay_ref
    require(replay['path'] == run['replay'])
    require(len({x['sha256'] for x in (observed,raw,replay,anchor['script'])})==4)
    refs=run['extracts']
    require(set(refs)=={'control','variant'} and all(type(v) is list and len(v)==2 for v in refs.values()))
    # Recompute both witnesses against this exact freeze, including on a cold read.
    # The independent reviewer must still check their provenance and meaning.
    payload=read_ref(observed,65536)
    measured=decode(payload,65536)
    markers=(b'POOCHON_OBSERVATION ', b'POOCHON_READBACK ')
    for i,item in enumerate((raw,replay)):
        data=read_ref(item)
        lines=data.splitlines()
        prefix=markers[i]
        records=[decode(line[len(prefix):],8192) for line in lines if line.startswith(prefix)]
        require(len(records)==2 and not any(line.startswith(markers[1-i]) for line in lines))
        for kind in ('control','variant'):
            record,=[r for r in records if r['branch']==kind]
            if coverage:
                require(set(record)=={'v','challenge','branch','values'} and record['v']==1 and
                        record['challenge']==digest(anchor) and
                        set(record['values'])==set(measured['observations'][kind]) and
                        all(type(v) is bool for v in record['values'].values()))
                if record['values']!=measured['observations'][kind]:
                    raise ValueError("COVERAGE_READBACK_CONFLICT")
            require(wire(record)==wire(dict(v=1,challenge=digest(anchor),branch=kind,
                                            values=measured['observations'][kind])))
        original=b'\n'.join(line for line in lines if not line.startswith((*markers,b'POOCHON_COMPLETION ')))
        require(refs['control'][i]!=refs['variant'][i])
        for pair in refs.values():
            part=pair[i]
            require(type(part) is str and 6<=len(part.strip())<=500 and
                    all(m.decode().strip() not in part for m in (*markers,b'POOCHON_COMPLETION '))
                    and part.encode() in original)
    return replay


def coverage_gaps(text):
    return [part.strip() for part in re.split(r'(?<=[。！？!?；;])\s*|(?<=\.)\s+|\n+',text) if part.strip()]


REVIEW_GUIDANCE=('Reviewer identity could not be confirmed. Preserve local results. Have a separate native reviewer '
                 'check the original records and bind the exact operation before admission. Do not repeat production actions.')


def valid_witness(value):
    return isinstance(value,str) and bool(re.fullmatch('[0-9a-f]{64}',value))


def retained_report(folder,base_pin,supplements):
    # The base name is the decision pin. A combined archive has its own
    # content digest and must bind both the base and all retained additions.
    if not valid_witness(base_pin):
        return None
    base=folder/(base_pin+'.html')
    if not base.is_file() or base.is_symlink():
        return None
    if not supplements:
        return str(base)
    matches=[]
    for path in folder.glob('*.html'):
        if not valid_witness(path.stem) or path.is_symlink():
            continue
        try:
            body=read(path,1048576)
        except (OSError,ValueError):
            continue
        if (sha256(body).hexdigest()==path.stem and base.name.encode() in body
                and all(item['pin'].encode() in body for item in supplements)):
            matches.append(str(path))
    return matches[0] if len(matches)==1 else None


def comparison_history(result,history,extensions,current,folder):
    # Keep the original comparison unchanged for archived HTML. Show
    # pinned additions separately, never as checks on the new revision.
    additions={}
    for extra in extensions:
        if (extra.get('proof') and extra.get('decision') in ('PASS','FAIL')
                and extra.get('pin')==digest([extra['anchor'],extra['proof'],extra['decision']])):
            additions.setdefault(extra['anchor']['base'],[]).append(
                dict(decision=extra['decision'],pin=extra['pin']))
    result['previous']=[]
    for row in history:
        if row is current:
            continue
        previous=dict(commit=row['target']['commit'],decision=row.get('decision','NOT_VERIFIED'))
        if row.get('pin') in additions:
            previous['additionalChecks']=additions[row['pin']]
        if not witnessed_comparison(row):
            previous['reviewerIntegrity']='UNVERIFIED'
        if (row.get('proof') and row.get('decision') in ('PASS','FAIL') and
                row.get('pin')==digest([row['anchor'],row['proof'],row['decision']])):
            path=retained_report(folder,row['pin'],previous.get('additionalChecks',[]))
            if path:
                previous['report']=path
        result['previous'].append(previous)


def witnessed_comparison(row):
    # Both receipts are inside the original challenge / decision digests. A
    # later live reviewer cannot retroactively witness an earlier operation.
    anchor=row['anchor']
    proof=row.get('proof')
    freeze=anchor.get('reviewWitness')
    return valid_witness(freeze) and (proof is None or (
        valid_witness(proof.get('reviewWitness')) and proof['reviewWitness']!=freeze and
        row.get('pin')==digest([anchor,proof,row.get('decision')])))


def freeze_coverage(review, revision, base, reviewer, current, witness):
    require(set(review)=={'v','target','plan','oracle','obligation','script','source'} and
            review['v']==1 and review['target']==revision)
    plan=review['plan']
    require(set(plan)=={'risk','investigation','control','variant','oracleDesign','next'} and
            all(isinstance(v,str) and 5<=len(v.strip())<=800 for v in plan.values()) and
            plan['control'].strip().casefold()!=plan['variant'].strip().casefold())
    oracle=review['oracle']
    require(set(oracle)=={'control','variant'})
    a,b=oracle['control'],oracle['variant']
    require(set(a)==set(b) and 1<=len(a)<=12 and all(re.fullmatch('[a-z][a-z0-9_]{1,63}',k) and
            type(a[k]) is type(b[k]) is bool for k in a))
    obligation=review['obligation']
    require(set(obligation)=={'id','label','gap'} and
            re.fullmatch('[a-z][a-z0-9_]{1,63}',obligation['id']) and
            isinstance(obligation['label'],str) and 6<=len(obligation['label'].strip())<=180)
    gap=obligation['gap']
    require(gap is None or coverage_gaps(base['proof']['gaps']).count(gap)==1)
    source=review['source']
    require(set(source)=={'file','sha256','answer'} and isinstance(source['answer'],str) and
            12<=len(source['answer'])<=2000 and not Path(source['file']).is_absolute())
    require(current(source=source,clean=True)==revision)
    script=snapshot(review['script'])
    design=dict(plan=plan,oracle=oracle,obligation=obligation)
    anchor=dict(v=1,request=base['anchor']['request'],base=base['pin'],target=revision,reviewer=reviewer,
                design=digest(design),source=source,script=script)
    identity=digest([anchor,design])
    anchor.update(reviewWitness=witness,nonce=os.urandom(16).hex(),frozenAt=datetime.now(timezone.utc).isoformat())
    return dict(id=identity,anchor=anchor,design=design)


def coverage_runs(paths, anchor, raw, replay, execution, now, *, pinned=None, read_ref=checked_evidence):
    """Pin the two native receipts as well as their separate raw observations."""
    require(set(paths)=={'primary','readback'} and type(execution['exitCode']) is int)
    parse=lambda ts:datetime.fromisoformat(ts.replace('Z','+00:00'))
    end=parse(anchor['frozenAt'])
    files={}
    run_codes={}
    for kind,output in (('primary',raw),('readback',replay)):
        ref=snapshot(paths[kind]) if pinned is None else pinned[kind]
        require(ref['path']==paths[kind])
        content=read_ref(ref,65536)
        run=decode(content,65536)
        required={'v','challenge','candidate','tree','scriptSha256','command','startedAt',
                  'finishedAt','exitCode','outputSha256'}
        if missing := required - run.keys():
            raise EvidenceRecordError(kind + ' receipt requires ' + ', '.join(sorted(missing)) + '.')
        if type(run['exitCode']) is not int or run['exitCode'] not in (0,1):
            raise EvidenceRecordError(kind + ' receipt has an unsupported exitCode. Keep the real code and check for an interrupted run. Do not claim a business result.')
        require(run['challenge']==digest(anchor) and run['candidate']==anchor['target']['commit'] and
                run['tree']==anchor['target']['tree'] and run['scriptSha256']==anchor['script']['sha256'] and
                run['outputSha256']==output['sha256'])
        command=run['command']
        require(isinstance(command,str) and 4<=len(command.strip())<=1200 and
                anchor['script']['path'] in command and run['challenge'] in command and
                not re.search(r"(?i)bearer |sk-(?:proj-)?[A-Za-z_0-9-]{18,}|password=|api[_-]?key=",command))
        start,finish=parse(run['startedAt']),parse(run['finishedAt'])
        if start==finish:
            raise ValueError('PRIMARY_RUN_TIMES_EQUAL' if kind=='primary' else 'READBACK_RUN_TIMES_EQUAL')
        require(end<=start<finish<=parse(now))
        end=finish
        if kind=='primary':
            require(all(run[k]==execution[k] for k in ('command','startedAt','finishedAt','exitCode')))
        files[kind]=ref
        run_codes[kind]=run['exitCode']
    for kind, output in (('primary',raw),('readback',replay)):
        data = read_ref(output)
        if 1 in run_codes.values():
            business_failure_completion(data, anchor, run_codes[kind])
        else:
            require(not any(line.startswith(b'POOCHON_COMPLETION ') for line in data.splitlines()))
    return files


def coverage_comparison(entry, proof, *, read_ref=checked_evidence):
    anchor=entry['anchor']
    raw,observed=proof['raw'],proof['observations']
    read_ref(anchor['script'])
    run=proof['execution']
    replay=native_evidence(run,anchor,raw,observed,proof['checkedAt'],coverage=True,
                           replay_ref=proof['replay'],read_ref=read_ref)
    receipts=coverage_runs({k:v['path'] for k,v in proof['runs'].items()},anchor,raw,replay,run,proof['checkedAt'],
                           pinned=proof['runs'],read_ref=read_ref)
    require(receipts==proof['runs'])
    sources=[raw,observed,replay,*receipts.values()]
    require(len({v['path'] for v in [*sources,anchor['script']]})==6 and
            len({v['sha256'] for v in [*sources,anchor['script']]})==6)
    oracle=entry['design']['oracle']
    checks=[dict(field=k,control=oracle['control'][k],variant=oracle['variant'][k])
            for k in sorted(oracle['control'])]
    rows=compare_project({'checks':checks},anchor,decode(read_ref(observed,65536),65536))
    decision='PASS' if all(row['status']=='PASS' for row in rows) else 'FAIL'
    if 1 in (run['exitCode'],decode(read_ref(receipts['readback'],65536),65536)['exitCode']):
        require(decision=='FAIL')
    return rows,decision,sources


def summarize_coverage(base, base_output, comparisons, as_of):
    groups={}
    extensions=[]
    for row in comparisons:
        fresh=0<=(as_of-datetime.fromisoformat(row['checkedAt'])).total_seconds()<=86400
        extensions.append(dict(row,fresh=fresh))
        obligation=row['obligation']
        _,decisions=groups.setdefault(obligation['id'],(obligation,set()))
        # An expired success cannot close a current gap. Preserve an observed failure on the exact candidate.
        if fresh or row['decision']=='FAIL':
            decisions.add(row['decision'])
    obligations=[dict(obligation,status='CONFLICT' if len(values)>1 else next(iter(values),'STALE'))
                 for obligation,values in groups.values()]
    matched={o['gap'] for o in obligations if o['status']=='PASS' and o['gap'] is not None}
    gaps=base['proof']['gaps']
    unresolved=' '.join(g for g in coverage_gaps(gaps) if g not in matched) if matched else gaps
    failed=base['decision']=='FAIL' or any(o['status'] in ('FAIL','CONFLICT') for o in obligations)
    age=(as_of-datetime.fromisoformat(base['proof']['checkedAt'])).total_seconds()
    base_fresh=0<=age<=86400
    applicable=base_fresh or any(row['status']=='PASS' for row in obligations)
    return dict(missionVerdict='FAIL' if failed else 'PARTIAL' if applicable else 'NOT_VERIFIED',
                baseVerdict=base['decision'],baseReport=str(base_output),baseFresh=base_fresh,unresolved=unresolved,
                obligations=obligations,extensions=extensions)


def coverage_state(entries, base, history, revision, current, result, args, base_output, failed_inputs, reviewers, supplied, witness):
    """Extend the current base proof. The original row and report are never rewritten here."""
    used=set(failed_inputs)
    for row in history:
        for role in ('raw','replay','observations'):
            item=row.get('proof',{}).get(role)
            if item:
                used.update((item['path'],item['sha256']))
    for row in entries:
        proof=row.get('proof')
        if proof and row['anchor']['base']!=base['pin']:
            originals=[proof[k] for k in ('raw','observations','replay')]
            for item in [*originals,*proof['runs'].values()]:
                used.update((item['path'],item['sha256']))
    selected=[row for row in entries if row['anchor']['base']==base['pin']]
    hold=None
    requested=args.extension
    if args.extend:
        hold=freeze_coverage(supplied,revision,base,result['reviewer'],current,witness)
        for entry in selected:
            if ('proof' not in entry and entry['anchor']['reviewer']!=result['reviewer'] and
                    entry['design']['obligation']['id']==hold['design']['obligation']['id']):
                require(entry['design']==hold['design'])
        requested=hold['id']
        if any(row['id']==requested for row in selected):
            hold=None
    if args.extension:
        require(any(row['id']==args.extension for row in selected))
    if hold:
        selected.append(hold)
    projection=[]
    groups={}
    changed=hold is not None
    for entry in selected:
        anchor,design=entry['anchor'],entry['design']
        require(anchor['target']==revision and anchor['request']==result['requestSha256'] and
                anchor['reviewer'] in reviewers and anchor['design']==digest(design))
        identity={k:v for k,v in anchor.items() if k not in ('nonce','frozenAt','reviewWitness')}
        require(entry['id']==digest([identity,design]))
        obligation=design['obligation']
        key=obligation['id']
        require(groups.setdefault(key,obligation)==obligation and not any(other!=key and g['gap']==obligation['gap']
                    for other,g in groups.items() if obligation['gap'] is not None))
        active=(requested==entry['id'])
        if active:
            result['coverageExtension']=dict(id=entry['id'],challenge=digest(anchor),target=revision)
        proof=entry.get('proof')
        if args.extension==entry['id']:
            require(anchor['reviewer']==result['reviewer'])
            receipt=supplied
            require(set(receipt)=={'v','observations','raw','review','gaps','execution','runs'} and receipt['v']==1)
            if proof:
                require(proof['receipt']==digest(receipt))
            else:
                require(current(source=anchor['source'],clean=True)==revision)
                run=receipt['execution']
                require(all(isinstance(receipt[k],str) and 10<=len(receipt[k])<=1500 for k in ('review','gaps')))
                proof=dict(reviewWitness=witness,raw=snapshot(receipt['raw']),observations=snapshot(receipt['observations']),
                    replay=snapshot(run['replay']),execution=run,runs={k:snapshot(v) for k,v in receipt['runs'].items()},
                    checkedAt=datetime.now(timezone.utc).isoformat(),review=receipt['review'],
                    gaps=receipt['gaps'],receipt=digest(receipt))
                entry['proof']=proof
                changed=True
        if not proof:
            # Keep a frozen check visible without counting it as an observation.
            # A retired reviewer cannot use the current reviewer's challenge.
            if anchor['reviewer']==result['reviewer']:
                result.setdefault('pendingExtensions',[]).append(dict(
                    id=entry['id'], challenge=digest(anchor), frozenAt=anchor['frozenAt'],
                    obligation=obligation, hostExecution='UNKNOWN'))
            if active:
                result['coverageExtension']['status']='AWAITING_EVIDENCE'
                result['challenge']=digest(anchor)
            continue
        require(current(source=anchor['source'],clean=True)==revision)
        rows,decision,sources=coverage_comparison(entry,proof)
        evidence={v[k] for v in sources for k in ('path','sha256')}
        require(not used.intersection(evidence))
        used.update(evidence)
        pin=digest([anchor,proof,decision])
        if 'pin' not in entry:
            require(args.extension==entry['id'])
            entry.update(pin=pin,decision=decision)
        require(entry['pin']==pin and entry['decision']==decision)
        if active:
            result['coverageExtension'].update(status='ADMITTED',decision=decision)
        projection.append(dict(id=entry['id'],pin=pin,target=revision,decision=decision,obligation=obligation,
            checks=rows,checkedAt=proof['checkedAt'],reviewer=anchor['reviewer'],raw=proof['raw']['sha256'],
            readback=proof['replay']['sha256'],review=proof['review'],restrictions=proof['gaps'],plan=design['plan']))
    if hold:
        entries.append(hold)
    if not projection:
        return None,changed
    projection.sort(key=lambda row:(datetime.fromisoformat(row['checkedAt']),row['id']))
    return projection,changed


def project_checks(folder, doc, revision, result, args, actor, current):
    from display import render_project
    require(not args.review)
    extending=bool(args.extend or args.extension)
    base_verify=bool(args.verify and not args.extension)
    obligation_input=args.freeze_obligation or args.verify_obligation or args.register_scope
    local=(folder/'local-assignment').exists()
    if local:
        require(not args.design and all(not (folder/name).exists()
                                       for name in ('design.json','design-pin','review-pin')))
        assignment=decode(read(folder/'local-assignment'),4096)
        owner=assignment['reviewer']
        require(assignment['request']==result['requestSha256'] and owner!=doc['thread'])
        attempt=read_unfinished_remote_attempt(folder,result)
        if attempt:
            require(assignment.get('remoteAttempt')==digest(attempt))
            result['qiInvocation']=dict(request='NONE',designSource='LOCAL_REVIEW')
        else:
            require('remoteAttempt' not in assignment)
        result.update(status='AWAITING_LOCAL_DESIGN',reviewer=owner,acceptance='OPEN',
                      reviewMode='LOCAL_REVIEW',
                      next='Have the assigned reviewer register the requested scope and freeze the plan before testing. Use a paired comparison alone only for a specific measurement.')
        selected=folder/'local-design.json'
        if not selected.exists() and not args.freeze:
            require(not args.verify and not args.retry_execution and not extending)
            reply,plan=None,None
        elif not selected.exists():
            require(not result['attachmentGaps'] and assignment['target']==revision)
            initial_input=read(args.freeze)
            data=decode(initial_input,65536)
            plan=data['plan']
            keys={'risk','investigation','control','variant','oracleDesign','next'}
            require(set(plan)==keys and all(isinstance(plan[k],str) and 5<=len(plan[k].strip())<=800 for k in keys)
                    and plan['control'].strip().casefold()!=plan['variant'].strip().casefold())
            a,b=data['oracle']['control'],data['oracle']['variant']
            require(set(a)==set(b) and 1<=len(a)<=12 and all(re.fullmatch('[a-z][a-z0-9_]{1,63}',k)
                    and type(a[k]) is type(b[k]) is bool for k in a))
            plan=dict(plan,checks=[dict(field=k,control=a[k],variant=b[k]) for k in sorted(a)])
            reply=dict(v=1,mode='LOCAL_REVIEW',assignment=digest(assignment),proposal=plan)
        else:
            reply=decode(read(selected),65536)
            require(reply['assignment']==digest(assignment))
            plan=reply['proposal']
        if plan:
            result.update(designDigest=digest(plan),assignment=plan)
        payload=assignment,reply,plan
    else:
        payload=get_plan(folder,doc,revision,result,args,current)
    if payload is None:
        require(not obligation_input)
        return result
    event,reply,plan=payload
    if result['attachmentGaps']:
        require(args.reopen or args.begin)
        result.update(status='INPUT_CHANGED',next='Restore original inputs or review the changed scope.')
        return result
    require(current(event['target']['commit'])==revision)
    report_design=plan if plan is not None else result.get('strategyAdvice')
    if args.current_report and report_design is not None:
        if plan is not None:
            result['comparisonDesign']={key:plan[key] for key in ('control','variant')}
        if local:
            result['qualityDesign']=dict(source='LOCAL_REVIEW',risk=plan['risk'],oracle=plan['oracleDesign'])
        else:
            call,=reply['inference']
            result['qualityDesign']=dict(source='REMOTE_QI',risk=report_design['risk'],oracle=report_design['oracleDesign'],
                                         method=report_design.get('strategy'),uses=reply['adviceTrace']['uses'],
                                         latencyMs=call.get('latencyMs'),standardRateUSD=call.get('standardRateUSD'))
    reviewer=folder/'reviewer'
    if local and not reviewer.exists():
        if args.current_report or args.recover:
            return result
        save(reviewer,owner.encode('ascii'))
    if args.assign and not reviewer.exists():
        require(re.fullmatch('[a-zA-Z0-9_-]{6,128}',args.assign) and args.assign!=doc['thread'])
        save(reviewer,args.assign.encode('ascii'))
    if not reviewer.exists():
        require(not args.request and not args.continue_reviewer)
        return result
    original_reviewer=read(reviewer).decode('ascii')
    require(original_reviewer!=doc['thread'] and (not local or original_reviewer==owner))
    state=folder/'runs.json'
    state_doc=mission_record(state,1048576) if state.exists() else dict(v=1,runs=[])
    history=state_doc['runs']
    extensions=state_doc.get('coverageExtensions',[])
    if args.current_report:
        # Historical comparisons may be displayed after a revision change.
        # Only their pinned decision times carry over, never a current result.
        times=[item['proof']['checkedAt'] for item in (*history,*extensions)
               if item.get('decision') in ('PASS','FAIL') and item.get('proof')
               and item.get('pin')==digest([item['anchor'],item['proof'],item['decision']])]
        # A frozen challenge is a recorded event even before any proof.
        # The timestamp carries no execution or verdict authority.
        times.extend(item['anchor']['frozenAt'] for item in history
                     if item.get('anchor',{}).get('request')==result['requestSha256']
                     and item['anchor'].get('target')==item['target']
                     and item['anchor'].get('frozenAt'))
        if times:
            result['comparisonRecordTimes']=times
    roles=reviewer_history(original_reviewer,state_doc,doc,reply,result['requestSha256'])
    active,reviewers,continuations=roles
    result['reviewer']=active
    require(not args.assign or args.assign==active)
    if args.request and active!=actor:
        raise ValueError('REVIEWER_NOT_ASSIGNED')
    tracked_attempts=any('failure' in item or 'retryOf' in item or 'reviewerResumes' in item for item in history)
    has_assurance=bool(state_doc.get('businessObligations') or state_doc.get('scopeLedger'))
    separate_read=bool(obligation_input or args.reopen and has_assurance)
    history_available=True
    if tracked_attempts:
        try:
            # An old comparison or retry still requires its predecessor's original evidence.
            attempt_history(history)
        except (OSError,ValueError,RuntimeError):
            if not separate_read:
                raise
            history_available=False
    if args.continue_reviewer:
        require(actor==doc['thread'] and current(clean=True)==revision)
        return continue_reviewer(args,state,state_doc,doc,result,revision,reply,roles)
    if continuations:
        result['reviewerHistory']=continuations
    review_witness=supplied_review=None
    if args.request:
        # Assignment selects a recipient. Only a live host call authenticates a review.
        value=obligation_input or args.freeze or args.retry_execution or args.verify or args.extend
        try:
            review_witness=host_review_call(actor,value,args.host_witness)
            require(valid_witness(review_witness))
            raw=read(value)
            require(sha256(raw).hexdigest()==args.host_witness)
        except (KeyError,TypeError,ValueError,OSError,RuntimeError) as error:
            result.update(status='REVIEWER_CONTINUATION_BLOCKED' if continuations or obligation_input else 'REVIEWER_UNVERIFIED',
                          reason='REVIEWER_UNVERIFIED',
                          next='The host could not confirm this submission. Keep the same assigned reviewer and original evidence. '
                               'Check the exact file digest and active host call before resubmitting only the blocked review. '
                               'If unavailable, leave it unverified. Do not repeat the test or production action.',
                          reviewRecovery=dict(owner='ASSIGNED_REVIEWER',nativeCall=_review_instruction(result['host'])))
            if result['host']=='Codex' and isinstance(error,ValueError) and str(error)=='REVIEW_CALL_JSON_REQUIRED':
                result['reviewRecovery']['problem']='REVIEW_CALL_JSON_REQUIRED'
                result['next']=('Check the original Mission for prior admission. The reviewer must use strict JSON '
                                'with double-quoted keys and values in the native call. ' + result['next'])
            return result
        supplied_review=decode(raw,65536)

    def finish_obligations():
        from obligations import project

        design=digest(event if local else reply)
        result['obligationDesign']=design
        if not obligation_input and not has_assurance:
            return result
        supplied=None
        if obligation_input:
            supplied=supplied_review
        comparison=legacy_assurance(plan,result,history,revision)
        view,changed=project(state_doc,revision,result['requestSha256'],design,active,current,
                             operator=doc['thread'],freeze=supplied if args.freeze_obligation else None,
                             verify=supplied if args.verify_obligation else None,
                             register_scope=supplied if args.register_scope else None,
                             legacy_failed=(comparison['status'] in ('FAIL','FAILURE_UNRESOLVED') or
                                            (result.get('coverage') or {}).get('missionVerdict')=='FAIL'),
                             review_witness=review_witness if args.register_scope else None,
                             evidence_folder=folder)
        if args.freeze_obligation and view.get('action', {}).get('challenge'):
            result['evidenceLocation'] = evidence_location(folder, view['action']['challenge'], create=changed)
        if changed:
            body=wire(state_doc)
            require(len(body)<=1048576 and current(clean=True)==revision)
            save(state,body)
        result['businessObligations']=view
        result['legacyComparison']=comparison
        result['missionVerdict']=assurance_verdict(view,comparison,result.get('coverage'))
        result['missionHandoff']=assurance_handoff(result,view,comparison)
        result['executionStatus']=result['missionHandoff']['state']
        result['assuranceSnapshot']=digest(dict(mission=result['mission'],request=result['requestSha256'],
            candidate=revision,obligations={key: value for key,value in view.items() if key not in ('action','scopeCaseChanges')},
            comparison=comparison,verdict=result['missionVerdict']))
        if view['obligations'] and (obligation_input or args.current_report):
            try:
                anchors = {receipt['pin']: row['anchor'] for row in state_doc.get('businessObligations', [])
                           for receipt in row['proofs']}
                result['obligationArtifacts']=obligation_artifacts(folder,doc,revision,view,result,
                                                                   evidence_anchors=anchors)
            except (OSError,ValueError,RuntimeError):
                result['obligationArtifactStatus']='UNAVAILABLE'
        return result

    def unavailable_legacy():
        if not separate_read:
            raise
        result.update(status='EVIDENCE_UNAVAILABLE',verdict='NOT_VERIFIED',
                      next='The original comparison is unverified. Review it separately from the current business obligations.')
        return finish_obligations()

    if not history_available:
        result.update(status='EVIDENCE_UNAVAILABLE',verdict='NOT_VERIFIED',
                      next='Original execution evidence is unavailable. Existing history is retained.')
        return finish_obligations()
    if plan is None:
        return finish_obligations()
    last=history[-1] if history else None
    same=bool(last and last['target']==revision)
    # Read legacy results as records, even when the original files are no
    # longer available. Never lend them the authority of today's reviewer.
    related=[x for x in extensions if same and last.get('pin') and x['anchor']['base']==last['pin']]
    if same and not all(witnessed_comparison(x) for x in [last,*related]):
        if not args.freeze:
            comparison_history(result,history,extensions,last,folder)
            if tracked_attempts:
                result['attempts'],_=attempt_history(history)
            records=[]
            for item in [last,*related]:
                proof=item.get('proof')
                if proof and item.get('pin')==digest([item['anchor'],proof,item.get('decision')]):
                    records.append(dict(pin=item['pin'],decision=item.get('decision'),
                                        checkedAt=proof.get('checkedAt'),witnessed=witnessed_comparison(item)))
            result.update(status='REVIEWER_UNVERIFIED',reportHistorical=True,
                          missionVerdict='NOT_VERIFIED',next=REVIEW_GUIDANCE,
                          comparisonIntegrity=dict(status='UNVERIFIED',records=records,
                              recordedFailure=any(r['decision']=='FAIL' for r in records)))
            if records:
                result['recordedDecision']=records[0]['decision']
                report=retained_report(folder,records[0]['pin'],records[1:])
                if report:
                    result['report']=report
            return finish_obligations()
        # An explicit witnessed freeze may start a fresh local review without
        # changing the original expectations or inheriting any previous result.
        same=False
    if extending and not (same and last.get('proof',{}).get('readbackBound') is True and
                          'missionVerdict' in last):
        raise ValueError('COVERAGE_EXTENSION_BLOCKED')
    if last and not same:
        require(current(last['target']['commit'])==revision)
        result.update(status='RETEST_REQUIRED',next='Check the changed revision against the original design.')
    if args.freeze or args.retry_execution:
        if args.freeze and same and 'proof' in last:
            require(not any(x['anchor']['base']==last['pin'] for x in extensions))
            previous=datetime.fromisoformat(last['proof']['checkedAt'])
            same=last['proof'].get('readbackBound') is True and (datetime.now(timezone.utc)-previous).total_seconds()<=86400
        require(args.request)
        recovery=None
        inherited=bool(args.freeze and same and 'proof' not in last and last['anchor']['reviewer']!=active)
        if args.retry_execution:
            require(same and last and 'proof' not in last and 'failure' not in last and
                    last['anchor']['reviewer']==active and
                    current(source=last['anchor']['source'],clean=True)==revision)
        else:
            require(not same or inherited)
        review=supplied_review
        if local and not selected.exists():
            require(raw==initial_input)
        if args.retry_execution:
            recovery=review.pop('recovery')
            require(type(recovery) is dict)
        if local and not selected.exists():
            review.pop('plan')
            require('designDigest' not in review)
            review['designDigest']=digest(plan)
        require(set(review)=={'v','target','designDigest','script','source','oracle'} and
                review['target']==revision and review['designDigest']==digest(plan))
        source=review['source']
        require(set(source)=={'file','sha256','answer'} and isinstance(source['answer'],str)
                and 12<=len(source['answer'])<=2000 and not Path(source['file']).is_absolute())
        require(current(source=source)==revision)
        expected={branch:{x['field']:x[branch] for x in plan['checks']} for branch in ('control','variant')}
        if wire(review['oracle'])!=wire(expected):
            raise ValueError('FROZEN_DESIGN_SCOPE_MISMATCH')
        anchor=dict(v=1,request=result['requestSha256'],design=digest(reply),target=revision,
                    reviewer=actor,reviewWitness=review_witness,source=source,script=snapshot(review['script']),
                    nonce=os.urandom(16).hex(),frozenAt=datetime.now(timezone.utc).isoformat())
        if inherited:
            prior=last['anchor']
            require(all(anchor[k]==prior[k] for k in ('target','source','script','design','request')) and
                    current(source=source,clean=True)==revision)
            anchor['reviewerResumes']=digest(prior)
        if recovery is not None:
            original=last['anchor']
            require(source==original['source'] and original['design']==digest(reply))
            require(snapshot(original['script']['path'])==original['script'])
            failure,originals=failed_execution(recovery,original)
            require(current(source=source,clean=True)==revision)
            archive_failure(folder,failure,originals)
            last['failure']=failure
            anchor['retryOf']=failure['challenge']
        if local and not selected.exists():
            save(selected,wire(reply))
        last=dict(target=revision,anchor=anchor)
        if recovery is not None:
            last['retryOf']=anchor['retryOf']
        if inherited:
            last['reviewerResumes']=anchor['reviewerResumes']
            tracked_attempts=True
        history.append(last)
        save(state,wire(state_doc))
        same=True
    comparison_history(result,history,extensions,last if same else None,folder)
    failed_inputs=set()
    if tracked_attempts or args.retry_execution:
        result['attempts'],failed_inputs=attempt_history(history)
    if not same:
        require(not args.verify)
        return finish_obligations()
    anchor=last['anchor']
    require(anchor['request']==result['requestSha256'] and anchor['design']==digest(reply)
            and anchor['reviewer'] in reviewers and anchor['target']==revision)
    try:
        require(current(source=anchor['source'],clean=bool(last.get('retryOf') or last.get('reviewerResumes')))==revision)
        require(snapshot(anchor['script']['path'])==anchor['script'])
    except (OSError,ValueError,RuntimeError):
        return unavailable_legacy()
    from display import evidence_first
    result.update(challenge=digest(anchor),script=anchor['script'],status='AWAITING_EVIDENCE',
                  next=evidence_first()+' Preserve the pinned script, challenge and original logs for any reviewed recovery.')
    if base_verify:
        require('proof' not in last and args.request and anchor['reviewer']==active)
        receipt=supplied_review
        require(set(receipt)=={'v','observations','raw','review','gaps','execution'})
        require(all(isinstance(receipt[k],str) and 10<=len(receipt[k])<=1500 for k in ('review','gaps')))
        raw,observed=snapshot(receipt['raw']),snapshot(receipt['observations'])
        require(len({raw['path'],observed['path'],anchor['script']['path']})==3)
        require(len(read(Path(raw['path']),16*1024*1024).strip())>=16)
        now=datetime.now(timezone.utc).isoformat()
        run=receipt['execution']
        replay=native_evidence(run,anchor,raw,observed,now)
        require(not failed_inputs.intersection(item[k] for item in (raw,observed,replay) for k in ('path','sha256')))
        proof=dict(readbackBound=True,reviewWitness=review_witness,raw=raw,observations=observed,review=receipt['review'],gaps=receipt['gaps'],
                   checkedAt=now,execution=run,replay=replay)
    elif 'proof' in last:
        proof=last['proof']
    else:
        return finish_obligations()
    try:
        for file in (proof['raw'],proof['observations']):
            require(snapshot(file['path'])==file)
    except (OSError,ValueError,RuntimeError):
        return unavailable_legacy()
    if 'execution' not in proof or proof.get('readbackBound') is not True:
        require(not extending)
        result.update(status='HISTORICAL_ONLY',next='Keep the prior report as history. Freeze again for a bound independent readback.')
        return finish_obligations()
    run=proof['execution']
    try:
        require(proof['replay']==native_evidence(run,anchor,proof['raw'],proof['observations'],proof['checkedAt']))
    except (OSError,ValueError,RuntimeError):
        return unavailable_legacy()
    require(not failed_inputs.intersection(item[k] for item in (proof['raw'],proof['observations'],proof['replay'])
                                           for k in ('path','sha256')))
    payload=read(Path(proof['observations']['path']))
    require(sha256(payload).hexdigest()==proof['observations']['sha256'])
    measured=decode(payload,65536)
    rows=compare_project(plan,anchor,measured)
    decision='PASS' if all(row['status']=='PASS' for row in rows) else 'FAIL'
    mission_verdict='FAIL' if decision=='FAIL' else 'PARTIAL'
    if base_verify:
        last.update(proof=proof,decision=decision,missionVerdict=mission_verdict,
                    pin=digest([anchor,proof,decision]))
    require(last['decision']==decision and last['pin']==digest([anchor,proof,decision]))
    legacy='missionVerdict' not in last
    if not legacy:
        require(last['missionVerdict']==mission_verdict)
    age=(datetime.now(timezone.utc)-datetime.fromisoformat(proof['checkedAt'])).total_seconds()
    if legacy and not 0<=age<=86400 and not (extending or extensions):
        result.update(status='REVIEW_OUTDATED',next='Review the evidence again. No current verdict.')
        return finish_obligations()
    prior=any(row['decision']=='FAIL' for row in result['previous'])
    ok=decision=='PASS'
    if local:
        attempt=result.get('remoteAttempt')
        work='本地独立会话依据原需求冻结预期。编码助手运行项目测试。'
        work+=('此前远程尝试保留在原任务记录中。' if attempt else '未请求远程设计。')
        events=[('本次分工',work),
                ('调查',plan['investigation']+' '+anchor['source']['answer']),
                ('对照',plan['control']),('变体',plan['variant']),('判据',plan['oracleDesign']),
                ('本地代码与结果',revision['commit']+' · '+proof['raw']['sha256'])]
        if attempt and attempt.get('reason') in PRE_DISPATCH_STAGES:
            events.insert(1,('远程检查停点',attempt['reason']+' · 未提交远程设计请求'))
    else:
        call,=reply['inference']
        events=[('质量工作如何分工','远程服务提出风险与两组检查。编码助手执行，独立会话核对业务依据、测试及原始记录，本地客户端逐项比较。'),
            ('远程设计',reply['version']+' · '+call['actualModel']+' · '+call['providerRequestId']),
            ('方法选择',' / '.join(u['id']+' '+u['why'] for u in reply['adviceTrace']['uses'])),
            ('调查',plan['investigation']+' '+anchor['source']['answer']),
            ('对照',plan['control']),('变体',plan['variant']),('判据',plan['oracleDesign']),
            ('本地代码与结果',revision['commit']+' · '+proof['raw']['sha256']),
            ('服务申报用量',str(call['usage']['total_tokens'])+' tokens · '+str(call['latencyMs'])+' ms · USD '+str(call['standardRateUSD'])+' 费率估算，实际账单未核实')]
    events.extend([('项目实测',run['command']+' · '+str(run['count'])+' · '+run['startedAt']+' → '+run['finishedAt']),
                   ('独立读回或复跑',proof['replay']['sha256'])])
    for kind in ('control','variant'):
        events.append(('对照原件与复核' if kind=='control' else '变体原件与复核',' / '.join(run['extracts'][kind])))
    events.extend((x['commit'],x['decision']) for x in result['previous'])
    for entry in result.get('attempts',[]):
        if 'failure' in entry:
            fail=entry['failure']
            events.append(('原执行异常',fail['kind']+' · 退出 '+str(fail['exitCode'])+' · '+
                           fail['startedAt']+' → '+fail['finishedAt']+' · '+fail['review']))
            events.append(('保留的原件摘要',' / '.join(fail[k]['sha256'] for k in ('receipt','stdout','stderr'))))
    if last.get('retryOf'):
        events.append(('执行恢复','独立复核保持同一候选及业务判据。新执行与独立读回各自绑定本轮挑战。'))
    report_fields=dict(title='本次项目检查',promise=doc['original'] if local else packet_goal(event),verdict=decision,
        problem='两组实测均符合本次判据。' if ok else '实测与独立判据有差异，见下方明细。',
        impact=plan['risk'],discovery=proof['review'],correction='此前失败项已复验通过' if ok and prior
        else ('本次未见差异' if ok else '尚未确认修复'),retest='已核对新版本' if prior else '首次核对',
        gaps=proof['gaps'],next='保留未验证范围，不据此发布。' if ok else plan['next'],
        asOf=proof['checkedAt'],checks=rows,history=[dict(label=k,detail=v) for k,v in events])
    if not legacy:
        report_fields['missionVerdict']=mission_verdict
    report=render_project(report_fields).encode()
    output=folder/(last['pin']+'.html')
    require(current(source=anchor['source'],clean=bool(last.get('retryOf') or last.get('reviewerResumes')))==revision)
    if base_verify:
        save(output,report)
        save(state,wire(state_doc))
        if 'attempts' in result:
            result['attempts'],_=attempt_history(history)
    require(read(output,1048576)==report)
    if legacy:
        result.update(status='HISTORICAL_ONLY',verdict='NOT_VERIFIED',recordedDecision=decision,
                      missionVerdict=mission_verdict,report=str(output),checks=rows,
                      scope='REVIEWED_OBSERVATIONS_ONLY',acceptance='OPEN',
                      next='Archived report is unchanged. Its selected-check result does not establish complete mission coverage; obtain a new bound review.')
        return finish_obligations()
    result.update(comparisonIntegrity=dict(status='VERIFIED',freeze=anchor['reviewWitness'],admission=proof['reviewWitness']))
    result.update(status='INDEPENDENT_COMPARISON',verdict=decision,missionVerdict=mission_verdict,
                  report=str(output),checks=rows,scope='REVIEWED_OBSERVATIONS_ONLY',
                  next='Keep scope limits; do not publish on this comparison.' if ok else plan['next'])
    if args.current_report:
        result['qualityExecution']=dict(startedAt=run['startedAt'],finishedAt=run['finishedAt'],
            command=run['command'],count=run['count'],verifiedAt=proof['checkedAt'],
            rawSha256=proof['raw']['sha256'],readbackSha256=proof['replay']['sha256'],
            review=proof['review'],restrictions=proof['gaps'])
    if extending or extensions or not 0<=age<=86400:
        comparisons,changed=coverage_state(extensions,last,history,revision,current,result,args,output,failed_inputs,reviewers,supplied_review,review_witness)
        # A pending design is not an admitted comparison. Apply the same
        # freshness and adverse-result rules with zero or many additions.
        current_coverage=summarize_coverage(last,output,comparisons or (),datetime.now(timezone.utc))
        if comparisons:
            as_of=datetime.fromisoformat(comparisons[-1]['checkedAt'])
            coverage=summarize_coverage(last,output,comparisons,as_of)
            report_path=coverage_report(folder,result,report_fields,output,coverage,write=changed)
            result.update(coverage=current_coverage,report=str(report_path),missionVerdict=current_coverage['missionVerdict'])
            from display import coverage_failure
            problem=coverage_failure(current_coverage)
            if coverage!=current_coverage:
                result.update(status='REVIEW_OUTDATED',verdict='NOT_VERIFIED',reportHistorical=True)
            elif not coverage['baseFresh']:
                result.update(verdict='NOT_VERIFIED',next='The base comparison is historical. Use only the current independently reviewed coverage.')
            if problem:
                result['next']=problem[1]
        elif not current_coverage['baseFresh']:
            result.update(status='REVIEW_OUTDATED',verdict='NOT_VERIFIED',reportHistorical=True,
                          missionVerdict=current_coverage['missionVerdict'])
        if result.get('reportHistorical'):
            from display import historical_guidance
            result.pop('checks',None)
            result['next']=historical_guidance(result)
        if changed:
            state_doc['coverageExtensions']=extensions
            payload=wire(state_doc)
            require(len(payload)<=1048576)
            save(state,payload)
    return finish_obligations()


def packet_goal(event):
    return event['packet']['brief']['expected']


def coverage_report(folder, result, report_fields, base_output, coverage, *, write=False):
    """Keep the original report and read or archive a separate immutable coverage view."""
    from display import render_project_coverage

    require(base_output.parent==folder and re.fullmatch(r'[a-f0-9]{64}\.html',base_output.name)
            and coverage['baseReport']==str(base_output) and coverage['extensions'])
    base_sha256=sha256(read(base_output,1048576)).hexdigest()
    rendered=render_project_coverage(report_fields,coverage,mission=result['mission'],target=result['candidate'],
                                     base_name=base_output.name,base_sha256=base_sha256).encode()
    output=folder/(sha256(rendered).hexdigest()+'.html')
    if write and not output.exists():
        save(output,rendered)
    require(read(output,1048576)==rendered)
    return output


_LIBRARY_LIMIT = 4 * 1024 * 1024


def _library_private(path):
    require(path.resolve(strict=True) == path)
    info = path.stat()
    require(info.st_uid == os.getuid() and not info.st_mode & 0o077)


def _library_source(folder, mission, actor, project, portable_case=None):
    """Called only by the original owner under the original Mission lock."""
    from obligations import library_projection

    raw = read(folder/'request.json', 1048576)
    request = sha256(raw).hexdigest()
    doc = decode(raw, 1048576)
    require(doc['mission'] == mission and doc['thread'] == actor and doc['project'] == project
            and mission == 'mission-'+digest([project, actor, sha256(doc['original'].encode()).hexdigest()])[:24]
            and doc['contractDigest'] == digest([doc['original'], doc['files']]))
    state = decode(read(folder/'runs.json', 1048576), 1048576)
    reviewer = read(folder/'reviewer').decode('ascii')
    if (folder/'local-assignment').exists():
        assignment = decode(read(folder/'local-assignment'), 4096)
        require(assignment['request'] == request and assignment['reviewer'] == reviewer)
        design = digest(assignment)
        reply = decode(read(folder/'local-design.json'), 65536) if (folder/'local-design.json').exists() else None
        require(reply is None or reply['assignment'] == design)
    else:
        receipt = decode(read(folder/'design.json', 131072), 131072)
        dispatch = decode(read(folder/'dispatch.json', 131072), 131072)
        reply = receipt['reply']
        design = digest(reply)
        require(dispatch['request'] == request and receipt['dispatch'] == digest(dispatch)
                and read(folder/'design-pin').decode() == design)
    _, reviewers, _ = reviewer_history(reviewer, state, doc, reply, request)
    require(actor not in reviewers)
    return library_projection(state, request, design, reviewers, portable_case)


def _library_export(directory, binding, rows):
    directory = private_export_directory(directory)
    summary = dict(v=1, kind='DEFINITION_REFERENCE_ONLY', binding=binding, cases=rows)
    raw = wire(dict(summary, sha256=digest(summary)))
    require(len(raw) <= _LIBRARY_LIMIT)
    pin = sha256(raw).hexdigest()
    output = directory / f'Poochon_cases_{pin[:16]}.json'
    with tempfile.NamedTemporaryFile(dir=directory) as copy:
        copy.write(raw)
        copy.flush()
        os.fsync(copy.fileno())
        try:
            os.link(copy.name, output)
        except FileExistsError:
            _library_private(output)
            require(read(output, _LIBRARY_LIMIT) == raw)
    return dict(path=str(output), sha256=pin, scope='DEFINITIONS_ONLY', originalsIncluded=False)


def _library_restore_preview(path, binding, rows):
    """Compare a portable snapshot without importing content, consent, or any result."""
    path = path.absolute()
    private_export_directory(path.parent)
    _library_private(path)
    snapshot = decode(read(path, _LIBRARY_LIMIT), _LIBRARY_LIMIT)
    require(type(snapshot) is dict)
    checksum = snapshot.pop('sha256')
    require(checksum == digest(snapshot) and snapshot['kind'] == 'DEFINITION_REFERENCE_ONLY'
            and set(snapshot) == {'v', 'kind', 'binding', 'cases'} and snapshot['binding'] == binding
            and type(snapshot['cases']) is list)
    # The library has case-insensitive IDs. One version number can refer to
    # competing definitions. Snapshot equality never resolves such a conflict.
    def definition(row):
        return {k: v for k, v in row.items() if k != 'retirement'}

    current = {}
    unresolved = set()
    for case in rows:
        identity = case['id'].casefold()
        if case['lifecycle'] == 'NEEDS_REVIEW':
            unresolved.add(identity)
        for row in case['versions']:
            current.setdefault((identity, row['version']), {})[row['definitionDigest']] = row
    changes = []
    visited = set()
    for case in snapshot['cases']:
        require(type(case) is dict and re.fullmatch(r'[A-Za-z][A-Za-z0-9_.:-]{0,63}', case['id'])
                and type(case['versions']) is list and case['versions'])
        identity = case['id'].casefold()
        require(identity not in visited)
        visited.add(identity)
        seen = set()
        for version in case['versions']:
            require(type(version) is dict and type(version['id']) is str)
            number, pin = version['version'], version['definitionDigest']
            require(type(number) is int and number > 0 and version['id'].casefold() == identity
                    and re.fullmatch('[a-f0-9]{64}', pin) and (number, pin) not in seen)
            seen.add((number, pin))
            candidates = current.get((identity, number), {})
            match = candidates.get(pin)
            retirement_changed = match is not None and match.get('retirement') != version.get('retirement')
            status = ('REVIEW_REQUIRED' if not candidates else
                      'IDENTICAL' if match is not None and wire(definition(match)) == wire(definition(version))
                      else 'CONFLICT')
            changes.append(dict(id=case['id'], version=number, definitionDigest=pin, status=status,
                                needsReview=identity in unresolved or status != 'IDENTICAL' or retirement_changed,
                                **({'retirementChanged': True} if retirement_changed else {})))
    return changes


def _library_checkout_state(root, head, run):
    """Prove raw tracked files match the bound tree without invoking Git filters."""
    try:
        tree = run('ls-tree', '-rz', head).split(b'\0')[:-1]
        index = run('ls-files', '-vz', '--stage').split(b'\0')[:-1]
        if len(tree) != len(index):
            return 'LOCAL_CHANGES'
        # Large, sparse or unusual checkouts remain reviewable without an
        # unbounded byte scan. Working-tree filters are never invoked here.
        if len(tree) > 4000:
            return 'UNKNOWN'
        if run('ls-files', '-z', '--others', '--exclude-standard'):
            return 'LOCAL_CHANGES'
        remaining = 128 * 1024 * 1024
        for spec, staged in zip(tree, index):
            tree_info, name = spec.split(b'\t', 1)
            mode, kind, oid = tree_info.split()
            if kind != b'blob' or mode not in (b'100644', b'100755') or not staged.startswith(b'H '):
                return 'UNKNOWN'
            if staged != b'H ' + mode + b' ' + oid + b' 0\t' + name:
                return 'LOCAL_CHANGES'
            path = root / os.fsdecode(name)
            if not path.is_relative_to(root) or path.resolve(strict=True) != path:
                return 'UNKNOWN'
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            with os.fdopen(os.open(path, flags), 'rb') as handle:
                before = os.fstat(handle.fileno())
                if not stat.S_ISREG(before.st_mode) or before.st_size > min(remaining, 16 * 1024 * 1024):
                    return 'UNKNOWN'
                raw = handle.read(before.st_size + 1)
                after = os.fstat(handle.fileno())
                if (len(raw) != before.st_size or before.st_mtime_ns != after.st_mtime_ns or
                        before.st_ctime_ns != after.st_ctime_ns):
                    return 'UNKNOWN'
            remaining -= len(raw)
            blob = sha1(b'blob %d\x00' % len(raw), usedforsecurity=False)
            blob.update(raw)
            if blob.hexdigest().encode() != oid or bool(before.st_mode & stat.S_IXUSR) != (mode == b'100755'):
                return 'LOCAL_CHANGES'
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        return 'UNKNOWN'
    return 'MATCHES_COMMITTED_TREE'


def _library_asset_checks(root, cases, force_checkout=False):
    """Compare tracked test references on request. No scripts, hooks, filters or network."""
    git = ['/usr/bin/git', '--no-replace-objects', '--no-optional-locks', '-c', 'core.hooksPath=/dev/null',
           '-c', 'core.fsmonitor=false', '-C', str(root)]
    env = dict(PATH='/usr/bin:/bin', GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='',
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null', GIT_LITERAL_PATHSPECS='1')

    def run(*args, data=None):
        return subprocess.check_output([*git, *args], env=env, timeout=8, input=data, stderr=subprocess.DEVNULL)

    def blob(revision, ref):
        require(re.fullmatch('[a-f0-9]{40}', revision))
        record = run('ls-tree', '-z', revision, '--', ref)
        info, name = record.split(b'\t')
        mode, kind, oid = info.split()
        require(name == os.fsencode(ref) + b'\0' and mode in (b'100644', b'100755') and kind == b'blob')
        return mode, oid

    def compare(revision, ref):
        if not ref:
            return 'NO_REFERENCE'
        require(re.fullmatch(r'[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*', ref)
                and all(not part.startswith('.') for part in ref.split('/')))
        path = root / ref
        require(path.resolve(strict=True) == path)
        mode, oid = blob(head, ref)
        if run('hash-object', '--no-filters', '--stdin', data=read(path, 16*1024*1024)).strip() != oid:
            return 'LOCAL_CHANGE'
        if bool(path.stat().st_mode & 0o100) != (mode == b'100755'):
            return 'LOCAL_CHANGE'
        return 'SAME_FILE' if blob(revision, ref) == (mode, oid) else 'CHANGED'

    head = run('rev-parse', 'HEAD').decode().strip()
    # The same test can exercise a changed dependency. Compare committed
    # trees independently of the approved file. Do not enumerate private paths.
    trees = {}
    def tree(commit):
        if commit not in trees:
            require(re.fullmatch('[a-f0-9]{40}', commit))
            value = run('rev-parse', '--verify', commit+'^{tree}').decode().strip()
            require(re.fullmatch('[a-f0-9]{40}', value))
            trees[commit] = value
        return trees[commit]

    def revision_change(original):
        if original == head:
            return 'SAME_COMMIT'
        return 'SAME_TREE' if tree(original) == tree(head) else 'TREE_CHANGED'

    checks, cache = [], {}
    for case in cases:
        if case['lifecycle'] == 'RETIRED':
            continue
        for version in case['versions']:
            if 'retirement' in version:
                continue
            for source in version['sources']:
                key = source['candidate'], source['executableRef']
                if key not in cache:
                    try:
                        cache[key] = compare(*key)
                    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
                        cache[key] = 'UNAVAILABLE'
                checks.append(dict(case=case['id'], version=version['version'], source=source['source'],
                                   scopePin=source['scopePin'],
                                   ref=key[1], original=key[0], current=head, status=cache[key],
                                   revisionChange=revision_change(key[0]), executed=False))
    selected = {(case['id'], case['selectedVersion']) for case in cases if case['selectedVersion'] is not None}
    needs_checkout = any(case['lifecycle'] == 'UPDATED' for case in cases) or any(
        (check['case'], check['version']) in selected and (
            check['status'] in ('CHANGED', 'LOCAL_CHANGE') or
            check['status'] == 'SAME_FILE' and check['revisionChange'] != 'TREE_CHANGED')
        for check in checks)
    checkout = _library_checkout_state(root, head, run) if needs_checkout or force_checkout else 'NOT_CHECKED'
    require(run('rev-parse', 'HEAD').decode().strip() == head)
    return checks, head, checkout


def _library_regression_plan(cases, checks, head, checkout):
    """Triage approved definitions against a tracked revision without reusing evidence."""
    assets = {(check['case'], check['version'], check['source'], check['scopePin']): check for check in checks}
    rows = []
    for case in cases:
        row = dict(case=case['id'], version=case['selectedVersion'],
                   impact='NEEDS_REVIEW', selection='REVIEW_BEFORE_SELECTION', reasons=[])
        rows.append(row)
        if case['lifecycle'] == 'RETIRED':
            row.update(impact='EXCLUDED', selection='EXCLUDED', reasons=['RETIRED_BY_CURRENT_LIBRARY'])
            row['retirement'] = case['versions'][-1]['retirement']
            continue
        if case['selectedVersion'] is None:
            row['reasons'].append('CONFLICTING_OR_INCOMPLETE_DEFINITION_HISTORY')
            continue
        version, = [entry for entry in case['versions'] if entry['version'] == case['selectedVersion']]
        comparisons = [assets[case['id'], version['version'], src['source'], src['scopePin']]
                       for src in version['sources']]
        reasons = row['reasons']
        if case['lifecycle'] == 'UPDATED':
            reasons.append('CASE_DEFINITION_UPDATED')
        if any(check['status'] in ('CHANGED', 'LOCAL_CHANGE') for check in comparisons):
            reasons.append('EXECUTABLE_REFERENCE_CHANGED')
        if reasons:
            row.update(impact='AFFECTED', selection='REGRESSION_CANDIDATE')
        if any(check['status'] in ('NO_REFERENCE', 'UNAVAILABLE') for check in comparisons):
            reasons.append('EXECUTABLE_REFERENCE_UNVERIFIED')
        if len({check['ref'] for check in comparisons}) != 1:
            reasons.append('EXECUTABLE_REFERENCES_DISAGREE')
        if any(check['revisionChange'] == 'TREE_CHANGED' for check in comparisons):
            reasons.append('TRACKED_TREE_CHANGED_REVIEW_REQUIREMENTS_RUNTIME_AND_DEPENDENCIES')
        if any(src.get('historicalFindings') for prior in case['versions'] for src in prior['sources']):
            reasons.append('HISTORICAL_FINDING_REQUIRES_REVIEW')
        constraints = [src.get('reviewConstraints') for src in version['sources']]
        if any(value is None or value['dependencyCount'] for value in constraints):
            reasons.append('CASE_DEPENDENCIES_REQUIRE_REVIEW')
        open_prerequisites = sorted({name for value in constraints if value
                                     for name in value['openPrerequisites']})
        if open_prerequisites:
            row.update(selection='PREREQUISITES_OPEN', prerequisites=open_prerequisites)
            reasons.append('PREREQUISITES_PREVIOUSLY_OPEN')
        elif version['prerequisites']:
            reasons.append('PREREQUISITES_REQUIRE_CURRENT_REVIEW')
        if version['environment'] == 'PRODUCTION':
            row['selection'] = 'PREREQUISITES_OPEN'
            reasons.append('PRODUCTION_AUTHORITY_AND_CURRENT_READBACK_REQUIRED')
        elif version['primaryTestType'] != 'UNIT' or version['method'] not in ('CONTROLLED_COMPARISON', 'STATE_INVARIANT'):
            reasons.append('DETERMINISTIC_LOCAL_INPUTS_UNVERIFIED')
        if any(check['status'] == 'LOCAL_CHANGE' for check in comparisons) or checkout == 'LOCAL_CHANGES':
            reasons.append('UNCOMMITTED_INPUTS_REQUIRE_CURRENT_REVIEW')
            if row['selection'] == 'REGRESSION_CANDIDATE':
                row['selection'] = 'REVIEW_BEFORE_SELECTION'
        if row['selection'] == 'REGRESSION_CANDIDATE' and checkout != 'MATCHES_COMMITTED_TREE':
            row['selection'] = 'REVIEW_BEFORE_SELECTION'
            reasons.append('WORKING_COPY_INTEGRITY_UNVERIFIED')
        if not reasons:
            if checkout == 'MATCHES_COMMITTED_TREE' and all(check['status'] == 'SAME_FILE' for check in comparisons):
                row.update(impact='UNAFFECTED', selection='NO_TRACKED_REVISION_TRIGGER')
                reasons.append('MATCHING_TRACKED_TREE_AND_APPROVED_EXECUTABLE')
            else:
                reasons.append('WORKING_COPY_INTEGRITY_UNVERIFIED')
    return dict(candidate=head, checkout=checkout, basis='TRACKED_REVISION_ONLY',
                currentEnvironment='NOT_VERIFIED', currentEvidence='NOT_VERIFIED', cases=rows)


_LIBRARY_LISTING = ('On approval, other sessions in this local Git project can find the collection by name '
                    'and consult its approved definitions. No result, execution right or private evidence is shared.')
_LIBRARY_RETIREMENT = ('On approval, this exact definition becomes historical in the collection. Its approved '
                       'definition and rationale remain visible. The original Mission and its results stay unchanged.')


def _library_catalog(index, binding):
    _library_private(index)
    catalog = decode(read(index, _LIBRARY_LIMIT), _LIBRARY_LIMIT, versions=(1, 2))
    pin = catalog.pop('sha256')
    fields = {'v', 'binding', 'shares', 'revocations'}
    if catalog['v'] == 2:
        fields.add('retirements')
        require(type(catalog['retirements']) is list and catalog['retirements'])
    require(pin == digest(catalog) and catalog['binding'] == binding
            and set(catalog) == fields
            and isinstance(catalog['shares'], dict) and isinstance(catalog['revocations'], dict))
    return catalog


def _library_retirement(catalog, source, case_id, basis):
    from obligations import library_cases, require_shareable_library_text

    require(re.fullmatch(r'[A-Za-z][A-Za-z0-9_.:-]{0,63}', case_id))
    # Read the owner's proposed text without placing it in a command argument.
    raw = sys.stdin.buffer.read(2001)
    require(len(raw) <= 2000)
    reason = raw.decode('utf-8').strip()
    require(12 <= len(reason) <= 500 and reason.isprintable())
    require_shareable_library_text(reason)

    cases = library_cases(catalog['shares'], catalog.get('retirements', ()))
    case = next((case for case in cases if case['id'].casefold() == case_id.casefold()), None)
    if not case or case['selectedVersion'] is None:
        raise ValueError('RETIREMENT_CASE_UNAVAILABLE')
    current = case['versions'][-1]
    sources = current['sources']
    if len(sources) != 1 or sources[0]['source'] != source:
        raise ValueError('RETIREMENT_SOURCE_NOT_OWNED')
    return dict(id=current['id'], version=current['version'], definitionDigest=current['definitionDigest'],
                source=source, scopePin=sources[0]['scopePin'], candidate=sources[0]['candidate'],
                basis=basis, reason=reason)


def _library_lineage(root, project, candidate):
    require(isinstance(candidate, str) and re.fullmatch('[0-9a-f]{40}', candidate))
    try:
        require(revision_at(root, root, candidate, project_key=True) == project)
    except subprocess.SubprocessError as error:
        raise ValueError('LIBRARY_PROJECT') from error


def _library_names(root, project):
    """List names, not definitions. Locators alone never grant access or establish a result."""
    names = []
    listing = dict(status='NONE_LISTED', collections=names)
    base = Path.home()/'.poochon'/'libraries'
    directory = base/('project-'+project)
    try:
        if not directory.exists() and not directory.is_symlink():
            return listing
        require(directory.resolve(strict=True) == directory and not directory.is_relative_to(root))
        for parent in (base.parent, base, directory):
            _library_private(parent)
            require(parent.is_dir())
        seen = set()
        remaining = 4 * _LIBRARY_LIMIT
        for count, entry in enumerate(directory.iterdir(), 1):
            require(count <= 64)
            _library_private(entry)
            name = read(entry, 40).decode('ascii')
            require(re.fullmatch('[A-Za-z][A-Za-z0-9_-]{0,39}', name))
            binding = digest([project, name])
            require(entry.name == binding)
            library = base/binding
            _library_private(library)
            lock = library/'lock'
            _library_private(lock)
            require(lock.is_file())
            with os.fdopen(os.open(lock, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as handle:
                fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
                index = library/'approved.json'
                _library_private(index)
                remaining -= index.stat().st_size
                require(remaining >= 0)
                shares = _library_catalog(index, binding)['shares']
                if not any(isinstance(s, dict) and s.get('listed') is True for s in shares.values()):
                    continue
                for share in shares.values():
                    require(isinstance(share, dict))
                    candidate = share['candidate']
                    if candidate not in seen:
                        require(len(seen) < 64)
                        _library_lineage(root, project, candidate)
                        seen.add(candidate)
                names.append(name)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError):
        # Optional suggestions must not break primary Mission access. Never guess a collection.
        return dict(status='INCOMPLETE', collections=[])
    if names:
        listing.update(status='AVAILABLE', collections=sorted(names))
    return listing


def _library_access(directory, read_only):
    """Use the collection lock if present. A preview of a new collection has no catalog."""
    from contextlib import nullcontext

    for parent in (directory.parent.parent, directory.parent, directory):
        if read_only:
            try:
                parent.lstat()
            except FileNotFoundError:
                # No snapshot or authority to carry forward. Sharing always locks
                # and recomputes the digest, including any intervening approvals.
                return nullcontext()
        else:
            parent.mkdir(mode=0o700, exist_ok=True)
        _library_private(parent)
        require(parent.is_dir())
    lock = directory/'lock'
    if read_only:
        _library_private(lock)
        require(lock.is_file())
        return os.fdopen(os.open(lock, os.O_RDONLY | os.O_NOFOLLOW), 'rb')
    return os.fdopen(os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), 'r+b')


def project_library(args):
    """Project only opt-in summaries. All reviewer operations stay in project_entry."""
    from obligations import library_cases, library_definition_key, PROFESSIONAL_TYPES
    from display import render_library, library_terms

    os.umask(0o077)
    host,actor = project_host()
    root = Path.cwd().resolve()
    require(actor and re.fullmatch(r'[a-zA-Z0-9_-]{6,128}', actor)
            and (root/'.git').exists() and not (root/'.git').is_symlink())
    require(re.fullmatch('[A-Za-z][A-Za-z0-9_-]{0,39}', args.collection))
    mission = args.share or args.preview or args.revoke or args.retire or args.portable_preview or args.portable_share
    require(not mission or re.fullmatch('mission-[0-9a-f]{24}', mission))
    require(len(args.search) <= 240 and (not args.test_type or args.test_type.upper() in PROFESSIONAL_TYPES))
    require(not (mission or args.restore_preview) or not (args.search or args.priority or args.test_type or args.updated))
    require(not args.check_assets or not (mission or args.restore_preview or args.export))
    require(not (args.portable_preview or args.portable_share) or args.case)
    require(not args.select or not (mission or args.restore_preview or args.export or args.search
                                    or args.priority or args.test_type or args.updated))
    try:
        project = revision_at(root, root, project_key=True)
    except subprocess.SubprocessError as error:
        raise ValueError('LIBRARY_PROJECT') from error
    binding = digest([project, args.collection])
    home = Path.home()/'.poochon'
    directory = home/'libraries'/binding
    require(directory.resolve() == directory and not directory.is_relative_to(root))
    result = dict(remote='NOT_CALLED', verdict='NOT_VERIFIED', collection=args.collection,
                  scope='LOCAL_DEFINITION_REFERENCES_ONLY', project=project, matched=0, cases=[])
    read_only = bool(args.preview or args.portable_preview or args.restore_preview or args.select
                     or (args.retire and args.approve is None))
    with _library_access(directory, read_only) as handle:
        if handle is not None:
            mode = fcntl.LOCK_SH if read_only else fcntl.LOCK_EX
            fcntl.flock(handle, mode | fcntl.LOCK_NB)
        index = directory/'approved.json'
        html = directory/'library.html'
        require(not index.is_symlink() and not html.is_symlink())
        catalog = dict(v=1, binding=binding, shares={}, revocations={})
        if index.exists():
            require(handle is not None)
            catalog = _library_catalog(index, binding)
        listing = directory.parent/('project-'+project)
        locator = listing/binding
        shares = catalog['shares']

        def persist():
            require(not read_only and handle is not None)
            raw = wire(dict(catalog, sha256=digest(catalog)))
            require(len(raw) <= _LIBRARY_LIMIT)
            html.unlink(missing_ok=True)
            save(index, raw)

        if mission:
            owner = digest(str(root))
            # The collection spans hosts. Authority to share or revoke never does.
            source = digest([binding, owner, actor, mission] + ([] if host=='Codex' else [host]))
            if args.portable_preview or args.portable_share:
                require(re.fullmatch(r'[A-Za-z][A-Za-z0-9_.:-]{0,63}', args.case))
                if source not in shares:
                    raise ValueError('PORTABLE_SOURCE_NOT_APPROVED')
                folder = home/'requests'/owner/digest(actor)/mission
                for parent in (folder.parents[2], folder.parents[1], folder.parent, folder):
                    _library_private(parent)
                with os.fdopen(os.open(folder/'lock', os.O_RDONLY | os.O_NOFOLLOW), 'rb') as original:
                    fcntl.flock(original, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    if mission_record(folder/'request.json',1048576).get('host','Codex') != host:
                        raise ValueError('MISSION_HOST_MISMATCH')
                    projection = _library_source(folder, mission, actor, owner, args.case)
                _library_lineage(root, project, projection['candidate'])
                detailed, = [row for row in projection['cases'] if 'portable' in row]
                key = f"{detailed['id'].casefold()}:{detailed['version']}:{detailed['definitionDigest']}"
                ordinary = dict(projection, cases=[{k: v for k, v in row.items() if k != 'portable'}
                                                   for row in projection['cases']])
                approved = {k: shares[source][k] for k in ordinary}
                if wire(ordinary) != wire(approved):
                    raise ValueError('PORTABLE_APPROVED_DEFINITION_CHANGED')
                # Only this explicit approval can add the detailed local contract.
                approval = digest([catalog, source, key, detailed['portable'],
                                   detailed['executableRef'], 'LOCAL_PORTABLE_CASE_ONLY'])
                preview = dict(result, status='REVIEW_BEFORE_PORTABLE_SHARING', case=detailed['id'],
                               version=detailed['version'], definitionDigest=detailed['definitionDigest'],
                               executableRef=detailed['executableRef'], portable=detailed['portable'],
                               approvalSha256=approval, scope='LOCAL_PORTABLE_CASE_ONLY',
                               execution='NOT_AUTHORIZED', evidence='NOT_VERIFIED')
                if args.portable_preview:
                    return preview
                if approval != args.approve:
                    raise ValueError('PORTABLE_PREVIEW_CHANGED')
                shares[source].setdefault('portableCases', {})[key] = dict(
                    definitionDigest=detailed['definitionDigest'], scopePin=projection['scopePin'],
                    candidate=projection['candidate'], executableRef=detailed['executableRef'],
                    contract=detailed['portable'])
                persist()
                return dict(preview, status='PORTABLE_SHARED', portable=None)
            if args.retire:
                decision = _library_retirement(catalog, source, args.case, args.basis)
                approval = digest([catalog, decision, _LIBRARY_RETIREMENT])
                approved = dict(result, retirement=decision, projectImpact=_LIBRARY_RETIREMENT, approvalSha256=approval)
                if args.approve is None:
                    return dict(approved, status='REVIEW_BEFORE_RETIRING')
                if approval != args.approve:
                    raise ValueError('RETIREMENT_PREVIEW_CHANGED')
                # Older clients cannot safely select from a collection with a
                # retirement. They decline the versioned catalog, never reuse it.
                recorded = dict(decision, approvedAt=datetime.now(timezone.utc).isoformat())
                catalog.update(v=2, retirements=[*catalog.get('retirements', ()), recorded])
                persist()
                return dict(approved, status='RETIRED', retirement=recorded)
            if args.revoke:
                require(source in shares)
                prior = shares.pop(source)
                catalog['revocations'][source] = dict(approvedAt=prior['approvedAt'],
                                                        revokedAt=datetime.now(timezone.utc).isoformat())
                if 'retirements' in catalog:
                    catalog['retirements'] = [row for row in catalog['retirements'] if row['source'] != source]
                    if not catalog['retirements']:
                        catalog.pop('retirements')
                        catalog['v'] = 1
                persist()
                if not any(s.get('listed') is True for s in shares.values()):
                    # Removal of a stale hint can never be a precondition for revocation.
                    try:
                        _library_private(listing)
                        locator.unlink(missing_ok=True)
                    except (OSError, ValueError, RuntimeError):
                        pass
                return dict(result, status='REVOKED', source=source)
            folder = home/'requests'/owner/digest(actor)/mission
            for parent in (folder.parents[2], folder.parents[1], folder.parent, folder):
                _library_private(parent)
            with os.fdopen(os.open(folder/'lock', os.O_RDONLY | os.O_NOFOLLOW), 'rb') as original:
                fcntl.flock(original, fcntl.LOCK_SH | fcntl.LOCK_NB)
                if mission_record(folder/'request.json',1048576).get('host','Codex')!=host:
                    raise ValueError('MISSION_HOST_MISMATCH')
                projection = _library_source(folder, mission, actor, owner)
                _library_lineage(root, project, projection['candidate'])
                protected = False
                if retirements := catalog.get('retirements'):
                    definitions = {library_definition_key(row) for row in projection['cases']}
                    for row in retirements:
                        matches = library_definition_key(row) in definitions
                        if row['source'] == source:
                            protected = True
                            if (not matches or projection['scopePin'] != row['scopePin']
                                    or projection['candidate'] != row['candidate']):
                                raise ValueError('RETIREMENT_SOURCE_CHANGED')
                        elif matches:
                            raise ValueError('LIBRARY_DEFINITION_RETIRED')
                if protected:
                    original = {key: shares[source][key] for key in projection}
                    if wire(original) != wire(projection):
                        raise ValueError('RETIREMENT_SOURCE_CHANGED')
                approval = digest([catalog, source, projection, _LIBRARY_LISTING])
                if args.preview:
                    return dict(result, status='REVIEW_BEFORE_SHARING', source=source, approvalSha256=approval,
                                projectDiscovery=_LIBRARY_LISTING,
                                matched=len(projection['cases']), **projection)
                require(args.approve == approval)
                if protected:
                    return dict(result, status='SHARED', source=source, matched=len(projection['cases']))
                if source in shares:
                    prior = shares[source]
                    require(prior['revision'] <= projection['revision'] and
                            (prior['revision'] != projection['revision'] or prior['scopePin'] == projection['scopePin']))
                # A name is a lookup hint only. Publish approval last, under the existing lock.
                listing.mkdir(mode=0o700, exist_ok=True)
                _library_private(listing)
                save(locator, args.collection.encode('ascii'))
                shares[source] = dict(projection, approvedAt=datetime.now(timezone.utc).isoformat(), listed=True)
                persist()
                return dict(result, status='SHARED', source=source, matched=len(projection['cases']))

        for candidate in {share['candidate'] for share in shares.values()}:
            _library_lineage(root, project, candidate)
        cases = library_cases(shares, catalog.get('retirements', ()))
        if args.restore_preview:
            changes = _library_restore_preview(args.restore_preview, binding, cases)
            return dict(result, status='RESTORE_PREVIEW_ONLY', changes=changes, imported=False)
        case_counts = dict(
            eligible=sum(case['selectedVersion'] is not None for case in cases),
            updated=sum(case['lifecycle'] == 'UPDATED' for case in cases),
            retired=sum(case['lifecycle'] == 'RETIRED' for case in cases),
            needsReview=sum(case['lifecycle'] == 'NEEDS_REVIEW' for case in cases),
            retiredDefinitions=sum('retirement' in version for case in cases for version in case['versions']),
        )
        selected = []
        for case in cases:
            current = case['versions'][-1:] if case['selectedVersion'] else case['versions']
            if not any((not args.priority or row['priority'] == args.priority or
                        args.priority == 'critical' and row['priority'] in ('P00', 'P0'))
                       and (not args.test_type or row['primaryTestType'] == args.test_type.upper())
                       for row in current):
                continue
            if args.updated and case['lifecycle'] != 'UPDATED':
                continue
            if args.search.strip().lower() in library_terms(case):
                selected.append(case)
        result.update(status='AVAILABLE' if shares else 'EMPTY', cases=selected, matched=len(selected),
                      visibleTotal=len(cases), approvedSources=len(shares), caseCounts=case_counts)
        if args.check_assets or args.select:
            checks, head, checkout = _library_asset_checks(root, selected, force_checkout=bool(args.select))
            result['assetChecks'] = checks
            result['regressionPlan'] = _library_regression_plan(selected, checks, head, checkout)
        if args.select:
            matches = [case for case in cases if case['id'].casefold() == args.select.casefold()]
            if len(matches) != 1:
                raise ValueError('PORTABLE_CASE_UNAVAILABLE')
            case = matches[0]
            selection = dict(case=case['id'], status='BLOCKED', reasons=[], executed=False,
                             evidence='NOT_VERIFIED', executionAuthority='NOT_GRANTED')
            if case['selectedVersion'] is None:
                selection['reasons'].append('NO_SELECTED_DEFINITION')
            else:
                version, = [row for row in case['versions'] if row['version'] == case['selectedVersion']]
                key = f"{case['id'].casefold()}:{version['version']}:{version['definitionDigest']}"
                approved = [shares[src['source']].get('portableCases', {}).get(key)
                            for src in version['sources']]
                approved = [entry for entry in approved if entry is not None]
                if not approved:
                    selection['reasons'].append('PORTABLE_CONTRACT_NOT_APPROVED')
                elif len({digest([entry['contract'], entry['executableRef']]) for entry in approved}) != 1:
                    selection['reasons'].append('PORTABLE_CONTRACTS_DISAGREE')
                else:
                    contract = approved[0]
                    related = [row for row in checks if row['case'] == case['id']
                               and row['version'] == version['version']
                               and row['scopePin'] == contract['scopePin']
                               and row['original'] == contract['candidate']
                               and row['ref'] == contract['executableRef']]
                    if not related or any(row['status'] != 'SAME_FILE' for row in related) or checkout != 'MATCHES_COMMITTED_TREE':
                        selection['reasons'].append('TRACKED_ASSET_OR_DEPENDENCIES_CHANGED_OR_UNAVAILABLE')
                    else:
                        if any(row['revisionChange'] == 'TREE_CHANGED' for row in related):
                            selection['reasons'].append('REVIEW_RULES_AND_DEPENDENCIES_ON_CHANGED_TREE')
                        if contract['contract']['dependencies'] or any(
                                src.get('reviewConstraints', {}).get('openPrerequisites') for src in version['sources']):
                            selection['reasons'].append('CHECK_CURRENT_PREREQUISITES')
                        selection.update(status='IMPACT_REVIEW_REQUIRED' if selection['reasons'] else 'READY_FOR_CURRENT_REVIEW',
                                         definitionDigest=version['definitionDigest'],
                                         scopePin=contract['scopePin'], candidate=head,
                                         executableRef=contract['executableRef'],
                                         contract=contract['contract'])
            result['portableSelection'] = selection
        if args.export:
            require(selected)
            result['export'] = _library_export(args.export, binding, selected)
        if shares:
            # One canonical local view. A filter is a link, never a write to the shared content.
            revision = digest(cases)
            raw = render_library(dict(result, cases=cases, viewRevision=revision)).encode()
            require(len(raw) <= 4 * _LIBRARY_LIMIT)
            if not html.exists() or read(html, 4 * _LIBRARY_LIMIT) != raw:
                if read_only:
                    return result
                save(html, raw)
            view = html.as_uri()
            if len(selected) != len(cases):
                chosen = {case['id'] for case in selected}
                rows = ','.join(str(i) for i, case in enumerate(cases) if case['id'] in chosen)
                view += '#' + revision + '.' + rows
            result['html'] = dict(path=str(html), sha256=sha256(raw).hexdigest(), view=view)
        return result
