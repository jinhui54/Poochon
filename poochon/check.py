"""A project-local comparison for a declared integer rule. No network, credentials or test plugins."""
import base64
from datetime import datetime,timezone
import fcntl
import hashlib
from html import escape
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from room import decode, unique
from session import digest, host_session, wire, save, read, revision_at
from display import _HEAD


class Stop(Exception):
    pass


def need(ok,reason="The scope or evidence changed. Check the original files before trying again."):
    if not ok:
        raise Stop(reason)


def integer(x):
    need(type(x) is int and abs(x)<2**53,'Use integer units. No float, text or boolean conversion.')
    return x


def name(x):
    need(isinstance(x,str) and re.fullmatch('[a-zA-Z][a-zA-Z0-9_]{0,63}',x))
    return x


def quote(rule,n,again):
    op=rule['op']
    if op=='threshold':
        if again:
            return rule['below'] if n-rule['at']<0 else rule['from']
        return rule['from'] if n>=rule['at'] else rule['below']
    if op=='difference':
        return n-rule['subtract'] if not again else sum([n,-rule['subtract']])
    if op=='fixed':
        return rule['value']
    a,b=rule['numerator'],rule['denominator']
    need(op=='ratio' and n>=0 and a>0 and b>0 and rule['rounding'] in ('floor','ceil','half-up'),
         'State the positive ratio and explicit rounding policy.')
    if again:
        q,r=divmod(n*a,b)
        return q+int((rule['rounding']=='ceil' and r>0) or (rule['rounding']=='half-up' and 2*r>=b))
    return (2*n*a+{'floor':0,'ceil':2*b-2,'half-up':b}[rule['rounding']])//(2*b)


def plan(doc,again=False):
    keys={'v','requirement','unit','excludes','file','function','result','input','fixed','rule'}
    need(set(doc)==keys,'Keep only the original requirement, scope, selected entry and business rule.')
    for k in ('requirement','unit','excludes'):
        need(isinstance(doc[k],str) and 0<len(doc[k].strip())<=2048 and 'sk-proj-' not in doc[k])
    if doc['function'] is not None:
        name(doc['function'])
        need(doc['result'] is None)
    else:
        name(doc['result'])
    name(doc['input'])
    fixed=doc['fixed']
    need(type(fixed) is dict and len(fixed)<=8 and doc['input'] not in fixed)
    for k,v in fixed.items():
        name(k)
        integer(v)
    rule=doc['rule']
    spec={'threshold':{'at','below','from'},'fixed':{'at','value'},'difference':{'at','subtract'},
          'ratio':{'at','numerator','denominator','rounding'}}
    op=rule['op']
    need(op in spec and set(rule)==spec[op]|{'op'},'Clarify one supported business rule before running.')
    for key in spec[op]-{'rounding'}:
        integer(rule[key])
    if op=='threshold':
        need(rule['below']!=rule['from'],'Use distinct outcomes or confirm a fixed result.')
    rows=[]
    for offset in (0,-1,1):
        n=integer(rule['at']+offset)
        rows.append(dict(input={**fixed,doc['input']:n},expected=integer(quote(rule,n,again))))
    return rows


def source(root,doc):
    rel=Path(doc['file'])
    need(not rel.is_absolute() and rel.suffix=='.py' and all(re.fullmatch('[a-zA-Z0-9_-]+(?:[.]py)?',p)
         for p in rel.parts),'Select one local Python source file inside this Git root. No links, services or other stacks.')
    path=root/rel
    need(path.resolve()==path and path.is_file() and path.stat().st_nlink==1,
         'Select an existing, regular project file without symlinks or hard links.')
    raw=read(path,512000)
    need(b'sk-proj-' not in raw and b'PRIVATE KEY-----' not in raw,'Remove secrets from the selected file first.')
    target=revision_at(root,root)
    args=['/usr/bin/git','--no-replace-objects','-c','core.hooksPath=/dev/null','-c','core.fsmonitor=false']
    staged=subprocess.check_output([*args,'ls-files','--stage','--',str(rel)],cwd=root,timeout=6,stderr=subprocess.DEVNULL,
           env=dict(PATH='/usr/bin:/bin',GIT_ALLOW_PROTOCOL='',GIT_NO_LAZY_FETCH='1',
                    GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null')).decode()
    return dict(**target,file=str(rel),sha256=hashlib.sha256(raw).hexdigest(),index=digest(staged),
                runtime=digest([sys.version,str(Path(sys.executable).resolve()),
                             hashlib.sha256(read(Path(__file__).resolve(),262144)).hexdigest()])),raw


# Keep project code outside the parent interpreter. The only project file readable
# by either child is a separate copy of the selected working-file bytes.
PROFILE='''(version 1)
(deny default)
(import "dyld-support.sb")
(allow file-map-executable (subpath "/opt/homebrew/Cellar") (subpath "/usr/local/Cellar") (subpath "/Library/Frameworks/Python.framework") (subpath "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework"))
(allow process-exec (literal (param "BIN")))
(allow file-read* (subpath "/System/Library") (subpath "/usr/lib") (subpath "/usr/share")
 (subpath "/opt/homebrew/Cellar") (subpath "/opt/homebrew/opt")
 (subpath "/usr/local/Cellar") (subpath "/usr/local/opt")
 (subpath "/Library/Frameworks/Python.framework")
 (subpath "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework")
 (literal "/dev/null") (literal "/dev/urandom") (literal "/dev/random")
 (literal "/private/etc/localtime") (literal "/private/etc/hosts")
 (literal (param "FILE")))
(allow file-read-metadata)
(allow sysctl-read)
(allow mach-lookup (global-name "com.apple.system.logger"))
(deny network* process-fork appleevent-send)
'''
INIT='''import sys,json,os,resource,hashlib
for k,n in [(resource.RLIMIT_CPU,2),(resource.RLIMIT_FSIZE,32768),(resource.RLIMIT_NOFILE,48),(resource.RLIMIT_CORE,0)]:
 resource.setrlimit(k,(n,n))
src,fn,sha,probe=sys.argv[1:]
sys.argv=[src]
if hashlib.sha256(open(src,"rb").read()).hexdigest()!=sha: raise ValueError()
'''
# The two loaders are fixed by the client. Neither gets the contract or the expected value.
LOAD='''import importlib.util
spec=importlib.util.spec_from_file_location("checked_entry",src)
m=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=m
spec.loader.exec_module(m)
if os.path.realpath(m.__file__)!=src: raise ValueError()
f=vars(m)[fn]
'''
REPLAY='''import runpy
scope=runpy.run_path(src,run_name="reviewed_entry")
if os.path.realpath(scope["__file__"])!=src: raise ValueError()
f=scope[fn]
'''
CALL='''import types
if type(f) is not types.FunctionType or f.__code__.co_filename!=src: raise ValueError()
v=f(**json.load(sys.stdin))
if type(v) is not int: raise ValueError()
print(json.dumps(dict(value=v,probe=probe,entry=fn,file=sha)))
'''
CLI='''import runpy
runpy.run_path(src,run_name="__main__")
'''
SECOND='''import types
main=types.ModuleType("__main__")
main.__file__=src
sys.modules["__main__"]=main
exec(compile(open(src,"rb").read(),src,"exec"),vars(main))
'''


def execute(folder,doc,target,blob,row,again):
    binary=Path(sys.executable).resolve()
    app=binary.parent.parent/"Resources/Python.app/Contents/MacOS/Python"
    if app.is_file():
        binary=app.resolve()
    need(sys.platform=='darwin' and sys.version_info>=(3,10) and Path('/usr/bin/sandbox-exec').exists()
         and str(binary).startswith(('/opt/homebrew/Cellar/python','/usr/local/Cellar/python',
                                       '/Library/Frameworks/Python.framework/','/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/')),
         'Use macOS with a local Python 3.10+ runtime and working sandbox-exec. No unprotected fallback.')
    loader=(REPLAY if again else LOAD)+CALL if doc['function'] else (SECOND if again else CLI)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        p=Path(temp)/'subject.py'
        p.write_bytes(blob)
        p.chmod(0o400)
        probe=os.urandom(16).hex()
        command=['/usr/bin/sandbox-exec','-D','BIN='+str(binary),'-D','FILE='+str(p),'-p',PROFILE,
                 str(binary),'-ISB','-c',INIT+loader,str(p),doc['function'] or '',target['sha256'],probe]
        with tempfile.TemporaryFile(dir=temp) as out,tempfile.TemporaryFile(dir=temp) as err:
            start=time.monotonic()
            process=subprocess.run(command,cwd='/',env={'LC_ALL':'C'},input=wire(row['input'])+b'\n',
                                   timeout=5,stdout=out,stderr=err)
            out.seek(0)
            err.seek(0)
            raw=out.read(32769)
            diagnostic=err.read(32769)
            record=dict(probe=probe,input=row['input'],code=process.returncode,loader=digest(INIT+loader),elapsedMs=round((time.monotonic()-start)*1000),
                        stdout=base64.b64encode(raw).decode(),stderr=base64.b64encode(diagnostic).decode(),
                        subject=hashlib.sha256(read(p,512000)).hexdigest())
            return record


def observed(doc,target,item,trial,replay):
    loader=(REPLAY if replay else LOAD)+CALL if doc['function'] else (SECOND if replay else CLI)
    need(trial['loader']==digest(INIT+loader) and trial['subject']==target['sha256'] and
         wire(trial['input'])==wire(item['input']),'The executed entry, loader or inputs do not match the plan.')
    err=base64.b64decode(trial['stderr'],validate=True)
    if b'ModuleNotFoundError' in err:
        raise Stop('This entry needs an unavailable dependency. Select a self-contained offline entry or use existing project tests.')
    need(trial['code']==0 and not err,'The isolated process failed. Inspect its private output and check the interpreter, entry and dependencies.')
    raw=base64.b64decode(trial['stdout'],validate=True)
    need(0<len(raw)<=8192,'Missing or oversized observation. Check the entry output.')
    value=json.loads(raw.decode('utf-8'),object_pairs_hook=unique)
    if doc['function'] is None:
        need(type(value) is dict and doc['result'] in value and all(type(n) is int for n in value.values()),
             'The selected CLI must emit exactly one JSON object of integer results.')
        value=value[doc['result']]
    else:
        need(type(value) is dict and set(value)=={'value','probe','entry','file'}
             and value['entry']==doc['function'] and value['file']==target['sha256']
             and re.fullmatch('[0-9a-f]{32}',trial['probe']) and value['probe']==trial['probe'],
             'No matching return from the selected function. A printed number and a successful exit cannot verify the call.')
        value=value['value']
    return integer(value)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def private(d):
    need(d.resolve()==d)
    d.mkdir(mode=0o700,exist_ok=True)
    need(d.is_dir() and not d.is_symlink() and d.stat().st_uid==os.getuid() and not d.stat().st_mode&0o077)


def owner(root):
    repo=root/'.git'
    need(repo.exists() and not repo.is_symlink(),'Open the current Git root and retry.')
    revision_at(root,root)
    storage=Path.home()/'.poochon'
    need(not storage.is_relative_to(root))
    base=storage/'requests'/digest(str(root))
    for d in (storage,storage/'requests',base):
        private(d)
    s=repo.stat()
    key=digest([str(root),os.getuid(),s.st_dev,s.st_ino,root.stat().st_ino])
    marker=base/('scope-'+key)
    if not marker.exists():
        with marker.open('xb') as f:
            f.write(os.urandom(32))
    nonce=read(marker,32)
    need(len(nonce)==32)
    scope=digest([key,nonce.hex()])
    directory=base/scope
    private(directory)
    return directory,scope


def read_doc(path,limit=65536):
    return decode(read(path,limit),limit)


def pin_files(d):
    return {k:hashlib.sha256(read(d/k,1048576)).hexdigest()
            for k in ('plan.json','candidate.py','primary.json','replay.json')}


def verify(d,req,entry):
    item=read_doc(d/'plan.json')
    need(entry['proof']==digest(pin_files(d)) and item['request']==digest(req) and
         item['candidate']==entry['candidate'] and
         hashlib.sha256(read(d/'candidate.py',512000)).hexdigest()==item['candidate']['sha256'])
    frozen=item['cases']
    need(wire(frozen)==wire(plan(req['rule'],again=True)))
    runs=[]
    for name in ('primary','replay'):
        capture=read_doc(d/(name+'.json'),1048576)
        need(capture['stage']==name and capture['plan']==digest(item) and len(capture['records'])==len(frozen))
        runs.append(capture['records'])
    result=[]
    need(len({r['probe'] for group in runs for r in group})==2*len(frozen))
    for ref,first,second in zip(frozen,*runs):
        values=[observed(req['rule'],item['candidate'],ref,x,i==1) for i,x in enumerate((first,second))]
        need(values[0]==values[1],'The two isolated runs disagree. Check nondeterminism before deciding.')
        result.append(dict(ref,actual=values[0],replay=values[1],match=values[0]==ref['expected']))
    return result


def ui(req,history,rows):
    def esc(x):
        return escape(x if type(x) is str else wire(x).decode())
    doc=req['rule']
    failures=[r for r in rows if not r['match']]
    prior=any(r['status']=='FAIL' for r in history[:-1])
    title='Mismatch reproduced' if failures else ('Retest matched' if prior else 'This rule matched')
    if failures:
        r=failures[0]
        reason=f"For {wire(r['input']).decode()}, expected {r['expected']} {doc['unit']}, got {r['actual']} twice."
        action='Check how the input is derived and the rule is applied. Preserve the controls. Rerun this mission after a fix.'
    else:
        reason='The selected calculation agreed on all three inputs and on independent replay.'
        action='Keep these inputs as regression checks. Verify any wider flow separately.'
    card='<section class="summary"><h2 class="'+('fail' if failures else 'pass')+'">'+title+'</h2>'
    card+=f'<p>{esc(reason)}</p><b>Your requirement</b><p>{esc(doc["requirement"])}</p>'
    card+='<b>Inputs · expected · observed · replay</b>'
    for r in rows:
        card+='<article><strong>'+('Matched' if r['match'] else 'Mismatch')+'</strong> · '+esc(r['input'])
        card+=f' · {r["expected"]} · {r["actual"]} · {r["replay"]} {esc(doc["unit"])}</article>'
    card+=f'<p><b>Not checked</b> {esc(doc["excludes"])}</p><p>{esc(action)}</p></section>'
    flow='<section><h2>How to verify</h2><p>Rule supplied in the original session and translated by the coding assistant. The local client fixed the three inputs, calculated expectations before execution and checked them again. Each input ran in two separate offline processes using the selected single file. No independent human, remote model or release approval is implied.</p>'
    flow+=f'<p>{esc(doc["file"])} · {esc(doc["function"] or "JSON CLI")} · {esc(doc["rule"])}</p>'
    for item in history:
        flow+=f'<article><b>{esc(item["status"])}</b> · {esc(item["at"])}<p>File SHA256 {esc(item["candidate"]["sha256"])}</p>'
        if 'proof' in item:
            flow+=f'<p>Original evidence · {esc(item["id"])}/ · {esc(item["proof"])}</p><p>{esc(item["rows"])}</p>'
        else:
            flow+='<p>Incomplete attempt. No verdict.</p>'
        flow+='</article>'
    flow+='<p>Historical snapshot. Use the installed Skill to recheck the evidence and working copy. No Poochon charge. Host usage is separate.</p></section>'
    page=_HEAD.replace('zh-CN','en').replace('Poochon 质量报告','Poochon · Local check').replace('测试结果','Test results').replace('执行过程','Execution history')
    return (page+'<div id="outcome">'+card+'</div><div id="work">'+flow+'</div></main></body></html>').encode(),reason,action


def run(args):
    os.umask(0o077)
    root=Path.cwd().resolve()
    need(not args.related or args.local,'Only a new local rule can refer to a previous mission.')
    store,project=owner(root)
    try:
        actor=host_session()[1]
    except ValueError:
        actor=None
    if args.local:
        doc=decode(sys.stdin.buffer.read(16385),16384)
        plan(doc)
        mission='mission-'+digest([project,doc])[:24]
    else:
        mission=args.show or args.retest
    need(isinstance(mission,str) and re.fullmatch('mission-[0-9a-f]{24}',mission))
    folder=store/mission
    need(args.local or folder.is_dir(),'No such check in this project. Use the original checkout and mission.')
    private(folder)
    with os.fdopen(os.open(folder/'lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600),'r+b') as lock:
        fcntl.flock(lock,fcntl.LOCK_NB|fcntl.LOCK_EX)
        args.recorded=mission
        request=folder/'request.json'
        index=folder/'runs.json'
        if not request.exists():
            need(args.local and not index.exists())
            parent=args.related
            if parent:
                need(parent!=mission and re.fullmatch('mission-[0-9a-f]{24}',parent))
                need(read_doc(store/parent/'request.json')['project']==project)
            save(request,wire(dict(v=1,project=project,mission=mission,thread=digest(actor) if actor else None,
               related=parent,created=stamp(),rule=doc,contractDigest=digest(doc))))
        req=read_doc(request)
        doc=req['rule']
        need(req['project']==project and req['mission']==mission=='mission-'+digest([project,doc])[:24]
             and req['contractDigest']==digest(doc))
        history=read_doc(index,1048576)['runs'] if index.exists() else []
        for previous in history:
            need(re.fullmatch('[a-f0-9]{20}',previous['id']))
            if previous['status']=='BLOCKED':
                need('proof' not in previous)
                continue
            archived=folder/previous['id']
            need(archived.resolve(strict=True)==archived)
            past=verify(archived,req,previous)
            need(wire(past)==wire(previous['rows']) and
                 previous['status']==('PASS' if all(r['match'] for r in past) else 'FAIL'))
        target,blob=source(root,doc)
        last=history[-1] if history else None
        if last and (args.show or args.local):
            need(last['status'] in ('FAIL','PASS') and last['candidate']==target,
                 'No current result. Keep the historical records and use check --retest '+mission+' after resolving the change.')
            d=folder/last['id']
            rows=last['rows']
        else:
            need(not args.show,'No recorded execution. Use the original local check.')
            cases=plan(doc)
            d=folder/os.urandom(10).hex()
            private(d)
            last=dict(id=d.name,candidate=target,at=stamp(),status='BLOCKED')
            history.append(last)
            save(index,wire(dict(v=1,runs=history)))
            item=dict(v=1,request=digest(req),candidate=target,cases=cases,frozen=stamp(),
                      interpreter=str(Path(sys.executable).resolve()),runtime=sys.version.split()[0])
            save(d/'plan.json',wire(item))
            save(d/'candidate.py',blob)
            for mode in ('primary','replay'):
                stage=dict(v=1,stage=mode,plan=digest(item),records=[])
                for ref in cases:
                    row=execute(d,doc,target,blob,ref,mode=='replay')
                    stage['records'].append(row)
                    save(d/(mode+'.json'),wire(stage))
                    observed(doc,target,ref,row,mode=='replay')
            need(source(root,doc)==(target,blob),'The entry changed while it was running. Retry against one stable version.')
            proof=digest(pin_files(d))
            rows=verify(d,req,dict(last,proof=proof))
            last.update(proof=proof,status='PASS' if all(r['match'] for r in rows) else 'FAIL',rows=rows,at=stamp())
            save(index,wire(dict(v=1,runs=history)))
        need(source(root,doc)==(target,blob))
        report=d/'report.html'
        html,reason,action=ui(req,history,rows)
        if not report.exists() or read(report,1048576)!=html:
            save(report,html)
        return dict(status=last['status'],scope='SELECTED_CALCULATION_ONLY',summary=reason,checks=rows,
             unit=doc['unit'],unverified=doc['excludes'],next=action,mission=mission,report=str(report),
             evidence=str(d),candidate=target,history=[r['status'] for r in history],remote='NOT_CALLED',
             source='LOCAL_RULE_AND_PROCESS_REPLAY',release='NOT_ASSESSED',shownAt=None)


def main(args):
    try:
        answer=run(args)
    except (Stop,OSError,ValueError,KeyError,TypeError,RuntimeError,subprocess.SubprocessError) as exc:
        reason=str(exc) if isinstance(exc,Stop) else 'Check the selected Git root, original contract, isolation, source and intact raw evidence. No verified result.'
        status='INCONCLUSIVE' if ('disagree' in reason or args.show) else 'BLOCKED'
        answer=dict(status=status,reason=reason,remote='NOT_CALLED',shownAt=None,
                    mission=getattr(args,'recorded',None))
    print(json.dumps(answer,ensure_ascii=False))
    return {'PASS':0,'FAIL':1}.get(answer['status'],2)
