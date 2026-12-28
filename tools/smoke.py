"""Disposable installation, deployment and update tests."""
import sys,tempfile,zipfile,json,subprocess,hashlib,io,os,runpy
from pathlib import Path
base=Path(__file__).resolve().parents[1]
def sha(b):return hashlib.sha256(b).hexdigest()
def pack(tag):return base/'build'/('My-LLM-Wiki-'+tag+'.zip')
def run(script,*args,ok=True):
    r=subprocess.run([sys.executable,'-B','-X','utf8',script,*args],cwd=v,capture_output=True)
    if ok!=(r.returncode==0):raise RuntimeError(str(args)+' '+(r.stdout+r.stderr).decode(errors='replace')[-600:])
    return r.stdout
def snapshot():
    return {p.relative_to(v).as_posix():sha(p.read_bytes()) for p in v.rglob('*') if p.is_file()}
with tempfile.TemporaryDirectory(dir=base/'build') as d:
 for tag in ['Starter','AI-Demo']:
    v=Path(d)/('新用户 demo '+tag)
    with zipfile.ZipFile(pack(tag)) as z:z.extractall(v)
    before=snapshot()
    run('wiki.py','doctor')
    run('wiki.py','init')
    run('wiki.py','init')
    run('wiki.py','check')
    assert before==snapshot()
    if tag=='AI-Demo':
        args=['00_System/Scripts/manuscript_workspace.py']
        for op in ['check','reading-check','confirmed-copy']:
            info=json.loads(run(*args,op,'--project-id','agent-lab','--json'))
            assert info['status']=='PASS'
        assert not json.loads(run('00_System/Scripts/research_projects.py','list'))['errors']
        assert json.loads(run('00_System/Scripts/deep_read_guard.py','status','--source-id','demo_lesson1','--json'))['current_chapter']=='§2'
        assert len(json.loads((v/'07_Writing/Manuscripts/agent-lab/reviews/改稿/current.json').read_bytes())['versions'])==3
    else:
        original=v/'01_Inbox/draft.md'
        original.write_bytes(b'# Trial\n\n## Question\n\nA single paragraph.')
        cmd=['wiki.py','import','01_Inbox/draft.md','--project','test-lab']
        run(*cmd)
        run(*cmd,'--confirm','wrong',ok=False)
        run(*cmd,'--confirm',sha(original.read_bytes()))
        run(*cmd,ok=False)
        assert (v/'07_Writing/Manuscripts/test-lab/reading/已确认稿.md').exists()
    target='00_System/Protocols/user_manual.md'
    update=pack('Update')
    before=snapshot()
    run('wiki.py','upgrade',update,'--plan')
    run('wiki.py','upgrade',update,'--apply','--sha256',sha(update.read_bytes()))
    assert before==snapshot()
    with zipfile.ZipFile(update) as f:data={n:f.read(n) for n in f.namelist()}
    def testpkg(k):
        raw=data.copy()
        obj=json.loads(raw['platform.json'])
        obj['files'][k]=sha(b'test')
        raw[k]=b'test'
        raw['platform.json']=json.dumps(obj).encode()
        pkg=Path(d)/'trial.zip'
        with zipfile.ZipFile(pkg,'w') as f:
            for n,b in raw.items():f.writestr(n,b)
        return ['wiki.py','upgrade',pkg,'--apply','--sha256',sha(pkg.read_bytes())]
    for n in ['../escape','concepts/new.md','00_System/Scripts/../../attack']:
        run(*testpkg(n),ok=False)
    path=v/target
    original=path.read_bytes()
    path.write_bytes(b'local')
    run(*testpkg(target),ok=False)
    assert path.read_bytes()==b'local'
    path.write_bytes(original)
    run(*testpkg(target))
    assert path.read_bytes()==b'test'
    assert next((v/'.wiki-backup').glob('*/'+target)).read_bytes()==original
    assert all((k==target or k=='platform.json' or snapshot_after[k]==b) for snapshot_after in [snapshot()] for k,b in before.items())
    print(tag,'PASS • UTF-8, initialization, records, review, update, conflict, isolation')
