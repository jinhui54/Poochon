"""Offline synthetic checks for read-only project history discovery."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1]/'poochon/room.py'
OWNER = '11111111-1111-4111-8111-111111111111'
NEW = '22222222-2222-4222-8222-222222222222'


class ProjectDiscoveryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='poochon-discover-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root/'home'
        self.home.mkdir(mode=0o700)
        self.repo = self.root/'repo'
        self.repo.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), POOCHON_OFFLINE='1',
                        DO_NOT_TRACK='1', PATH='/usr/bin:/bin', GIT_CONFIG_NOSYSTEM='1',
                        GIT_CONFIG_GLOBAL='/dev/null', GIT_ALLOW_PROTOCOL='')
        self.git('init','--quiet')
        (self.repo/'entry.py').write_text('safe = True\n')
        self.git('add','entry.py')
        self.commit('Initial synthetic project')

    def git(self,*args):
        p=subprocess.run(['/usr/bin/git',*args],cwd=self.repo,env=self.env,
                         text=True,capture_output=True,timeout=10)
        self.assertEqual(p.returncode,0,p.stderr)
        return p.stdout.strip()

    def commit(self,message):
        self.git('-c','user.name=Fixture','-c','user.email=fixture@example.invalid',
                 '-c','commit.gpgsign=false','commit','--quiet','-m',message)

    def cli(self,actor,*args,brief=None,expected=0,cwd=None):
        p=subprocess.run([sys.executable,'-EsB',str(CLI),'project',*args],
                         cwd=cwd or self.repo,env=dict(self.env,CODEX_THREAD_ID=actor),
                         input=brief,text=True,capture_output=True,timeout=20)
        self.assertEqual(p.returncode,expected,p.stdout+p.stderr)
        if expected:
            self.assertEqual(p.stdout,'')
            self.last_error = p.stderr
            return None
        return json.loads(p.stdout)

    def open(self,text='Synthetic requirement with private content.'):
        return self.cli(OWNER,'--begin',brief=text)

    def test_new_session_sees_only_bounded_metadata_and_cannot_continue(self):
        first=self.open('Private customer sentence A')
        second=self.open('Private customer sentence B')
        snapshot={str(p):hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in self.home.rglob('*') if p.is_file()}
        view=self.cli(NEW,'--discover')
        self.assertEqual((view['status'],view['verdict'],view['remote']),
                         ('PROJECT_DISCOVERY','NOT_VERIFIED','NOT_CALLED'))
        self.assertIn('Discovery did not verify the outcome',view['verdictBoundary'])
        self.assertIn('original report',view['verdictBoundary'])
        self.assertEqual({row['mission'] for row in view['missions']},
                         {first['mission'],second['mission']})
        self.assertEqual({row['access'] for row in view['missions']},{'DISCOVERY_ONLY'})
        self.assertEqual([row['mission'] for row in view['missions']],[second['mission'],first['mission']])
        self.assertEqual([row['mostRecent'] for row in view['missions']],['YES','NO'])
        raw=json.dumps(view)
        for secret in ('Private customer',str(self.home),str(self.repo),'request.json','entry.py'):
            self.assertNotIn(secret,raw)
        self.assertFalse((self.home/'.poochon/usage').exists())
        self.assertEqual(snapshot,{str(p):hashlib.sha256(p.read_bytes()).hexdigest()
                                   for p in self.home.rglob('*') if p.is_file()})
        self.cli(NEW,'--continue','--mission',first['mission'],expected=2)
        refused=self.last_error
        self.assertIn('ORIGINAL_SESSION_REQUIRED',refused)
        self.assertIn('--discover',refused)
        self.assertNotIn('--check-release',refused)
        self.assertEqual(self.cli(OWNER,'--continue','--mission',first['mission'])['mission'],first['mission'])
        self.cli(NEW,'--discover','--mission',first['mission'],expected=2)

    def test_prior_work_in_another_checkout_never_implies_no_history_or_new_authority(self):
        started=self.open('Private requirement in a different checkout.')
        sibling=self.root/'sibling'
        self.git('worktree','add','--quiet','--detach',str(sibling),'HEAD')
        def state():
            return {str(p):(p.read_bytes(),p.stat().st_mtime_ns)
                    for p in self.home.rglob('*') if p.is_file()}
        before=state()
        empty=self.cli(NEW,'--discover',cwd=sibling)
        self.assertEqual(empty['missions'],[])
        self.assertEqual(empty['projectLibrary']['status'],'NONE_LISTED')
        self.assertIn('this checkout',empty['historyBoundary'])
        self.assertIn('original authorized session',empty['historyBoundary'])
        self.assertNotIn(started['mission'],json.dumps(empty))
        here=self.cli(NEW,'--discover')
        self.assertEqual(here['historyBoundary'],empty['historyBoundary'])
        self.assertEqual(here['missions'][0]['access'],'DISCOVERY_ONLY')
        for view in (here,empty):
            self.assertEqual((view['remote'],view['dispatch']),('NOT_CALLED','NOT_SENT'))
            for private in ('Private requirement',str(self.home),str(self.repo),str(sibling)):
                self.assertNotIn(private,json.dumps(view))
        self.assertEqual(before,state())

    def test_legacy_missing_binding_is_owner_only(self):
        opened=self.open()
        request=Path(opened['request'])
        (request.parent/'project-binding.json').unlink()
        self.assertEqual(self.cli(NEW,'--discover')['missions'],[])
        rows=self.cli(OWNER,'--discover')['missions']
        self.assertEqual(rows[0]['access'],'OWNER_CONTINUE_ONLY')

    def test_mismatched_project_binding_is_skipped_before_request_read(self):
        opened=self.open()
        request=Path(opened['request'])
        binding=request.parent/'project-binding.json'
        marker=json.loads(binding.read_text())
        marker['projectKey']='0'*64
        binding.write_text(json.dumps(marker))
        request.unlink()
        request.symlink_to(self.root/'unrelated-private-input')
        self.assertEqual(self.cli(NEW,'--discover')['missions'],[])

    def test_same_path_recreated_git_and_unrelated_same_name_do_not_match(self):
        opened=self.open()
        other=self.root/'elsewhere'/'repo'
        other.parent.mkdir()
        other.mkdir()
        p=self.cli(NEW,'--discover',cwd=other,expected=2)
        self.assertIsNone(p)
        old=self.root/'old-repo'
        self.repo.rename(old)
        self.repo.mkdir()
        self.git('init','--quiet')
        (self.repo/'entry.py').write_text('safe = True\n')
        self.git('add','entry.py')
        self.commit('Recreated synthetic project')
        self.assertEqual(self.cli(NEW,'--discover')['missions'],[])
        self.cli(OWNER,'--continue','--mission',opened['mission'],expected=2)

    def test_ancestry_and_recorded_failure_are_historical_only(self):
        opened=self.open()
        request=Path(opened['request'])
        state=request.parent/'runs.json'
        state.write_text(json.dumps({'v':1,'runs':[{'decision':'FAIL'}]}))
        view=self.cli(NEW,'--discover')['missions'][0]
        self.assertEqual(view['recordedFailure'],'RECORDED')
        self.assertEqual((view['comparisonRecord'],view['currentVerdict']),('FAIL','NOT_VERIFIED'))
        (self.repo/'entry.py').write_text('safe = False\n')
        self.git('add','entry.py')
        self.commit('Descendant revision')
        self.assertEqual(self.cli(NEW,'--discover')['missions'][0]['candidateRelation'],'DESCENDANT')
        self.git('checkout','--quiet','--orphan','unrelated')
        (self.repo/'entry.py').write_text('unrelated = True\n')
        self.git('add','entry.py')
        self.commit('Unrelated history')
        self.assertEqual(self.cli(NEW,'--discover')['missions'],[])

    def test_comparison_pass_does_not_claim_formal_scope_or_current_pass(self):
        opened=self.open()
        state=Path(opened['request']).parent/'runs.json'
        state.write_text(json.dumps({'v':1,'runs':[{'decision':'PASS'}],
            'scopeLedger':[{'scope':{'synthetic':True}}],
            'businessObligations':[{'proofs':[{'decision':'FAIL'}]}],
            'coverageExtensions':[{'synthetic':True}]}))
        row=self.cli(NEW,'--discover')['missions'][0]
        self.assertEqual(row['comparisonRecord'],'PASS')
        self.assertEqual(row['formalScope'],'RECORDED')
        self.assertEqual(row['coverageExtension'],'RECORDED')
        self.assertEqual(row['recordedFailure'],'RECORDED')
        self.assertEqual(row['currentVerdict'],'NOT_VERIFIED')

    def test_unknown_creation_time_cannot_claim_most_recent(self):
        first=self.open('First synthetic request')
        self.open('Second synthetic request')
        packet=Path(first['request'])
        doc=json.loads(packet.read_text())
        doc.pop('createdAt')
        raw=json.dumps(doc,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
        packet.write_bytes(raw)
        marker=packet.parent/'project-binding.json'
        bound=json.loads(marker.read_text())
        bound['requestSha256']=hashlib.sha256(raw).hexdigest()
        marker.write_text(json.dumps(bound))
        rows=self.cli(NEW,'--discover')['missions']
        self.assertIsNotNone(rows[0]['createdAt'])
        self.assertIsNone(rows[1]['createdAt'])
        self.assertEqual([row['mostRecent'] for row in rows],['UNKNOWN','UNKNOWN'])

    def test_discovery_counts_are_records_not_a_correction_decision(self):
        opened=self.open()
        state=Path(opened['request']).parent/'runs.json'
        scope={'target':opened['candidate'],'design':'b'*64,'obligations':[{'id':'case-a'},{'id':'case-b'}]}
        # Discovery can see record metadata but cannot authenticate correction evidence.
        correction=dict(obligation='case-a',failure='1'*64,replacement='2'*64,
                        reason='Private measurement details',evidence={'primary':'private quote'})
        rows=[]
        for case,rev,decision,pin in [('case-a',1,'FAIL','1'),('case-a',2,'PASS','2'),('case-b',1,'FAIL','3')]:
            rows.append(dict(anchor=dict(target=opened['candidate'],design='b'*64,scopePin='a'*64),
                             plan=dict(obligation=dict(id=case,revision=rev)),
                             proofs=[dict(decision=decision,pin=pin*64)]))
        state.write_text(json.dumps(dict(v=1,runs=[],businessObligations=rows,scopeLedger=[
            dict(pin='a'*64,scope=scope),dict(pin='c'*64,scope=dict(scope,measurementCorrections=[correction]))])))
        before=state.read_bytes(),state.stat().st_mtime_ns
        for actor in (NEW,OWNER):
            view=self.cli(actor,'--discover')
            row=view['missions'][0]
            self.assertEqual(row['currentVerdict'],'NOT_VERIFIED')
            self.assertEqual(row['recordedFailure'],'RECORDED')
            self.assertEqual(row['currentFormalRecords'],dict(passCount=0,failCount=1,conflictCount=1,openCount=0))
            self.assertIn('corrections',view['verdictBoundary'])
            self.assertIn('conflicting records',view['verdictBoundary'])
            for value in ('Private measurement details','private quote','case-a','1'*64):
                self.assertNotIn(value,json.dumps(view))
        self.assertEqual(before,(state.read_bytes(),state.stat().st_mtime_ns))

    def test_current_formal_records_do_not_inherit_old_failure_as_current(self):
        opened=self.open()
        original=opened['candidate']
        (self.repo/'entry.py').write_text('safe = False\n')
        self.git('add','entry.py')
        self.commit('Current repair candidate')
        current=dict(commit=self.git('rev-parse','HEAD'),tree=self.git('rev-parse','HEAD^{tree}'))
        state=Path(opened['request']).parent/'runs.json'
        state.write_text(json.dumps({'v':1,'runs':[],
            'scopeLedger':[{'pin':'0'*64,'scope':{'target':original,'obligations':[{'id':'case-a'}]}},
                           {'pin':'a'*64,'scope':{'target':current,'design':'b'*64,'obligations':[{'id':'case-a'}]}}],
            'businessObligations':[
                {'anchor':{'target':original},'plan':{'obligation':{'id':'case-a','revision':1}},
                 'proofs':[{'decision':'FAIL'}]},
                {'anchor':{'target':current,'design':'b'*64,'scopePin':'a'*64},'plan':{'obligation':{'id':'case-a','revision':1}},
                 'proofs':[{'decision':'PASS'}]}]}))
        row=self.cli(NEW,'--discover')['missions'][0]
        self.assertEqual(row['recordedFailure'],'RECORDED')
        self.assertEqual(row['currentFormalScope'],'RECORDED')
        self.assertEqual(row['currentFormalRecords'],dict(passCount=1,failCount=0,conflictCount=0,openCount=0))
        self.assertEqual(row['followUp'],'REVIEW_CURRENT_FORMAL_RECORDS')
        self.assertEqual(row['currentVerdict'],'NOT_VERIFIED')
        history=json.loads(state.read_text())
        history['businessObligations'].append({
            'anchor':{'target':current,'design':'b'*64,'scopePin':'a'*64},
            'plan':{'obligation':{'id':'case-a','revision':2}}, 'proofs':[]})
        state.write_text(json.dumps(history))
        row=self.cli(NEW,'--discover')['missions'][0]
        self.assertEqual(row['currentFormalRecords'],dict(passCount=0,failCount=0,conflictCount=0,openCount=1))
        history['businessObligations'][-1]['proofs'].extend([{'decision':'PASS'},{'decision':'FAIL'}])
        state.write_text(json.dumps(history))
        row=self.cli(NEW,'--discover')['missions'][0]
        self.assertEqual(row['currentFormalRecords']['conflictCount'],1)
        self.assertEqual(row['followUp'],'REVIEW_CURRENT_FORMAL_DIFFERENCE')
        history['scopeLedger'].append({'pin':'c'*64,'scope':{'target':current,'design':'b'*64,
            'obligations':[{'id':'case-a','steps':['Check a different workflow']}]}})
        state.write_text(json.dumps(history))
        row=self.cli(NEW,'--discover')['missions'][0]
        self.assertEqual(row['currentFormalRecords'],dict(passCount=0,failCount=0,conflictCount=0,openCount=1))
        self.assertEqual(row['recordedFailure'],'RECORDED')


if __name__=='__main__':
    unittest.main()
