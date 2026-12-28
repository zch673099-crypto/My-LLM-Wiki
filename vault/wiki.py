"""My LLM Wiki desktop vault helper. Python >=3.10. Read-only by default."""
import argparse, hashlib, json, os, sys, shutil, subprocess, uuid, zipfile
from pathlib import Path, PurePosixPath
from importlib.util import find_spec
ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / '00_System/Scripts'
PLUGIN = '.obsidian/plugins/my-llm-wiki-literature-tracker/'
MANIFEST = 'platform.json'

def require(ok, text):
    if not ok:
        raise ValueError(text)

def safe(rel):
    p = PurePosixPath(rel)
    require(p.parts and p.as_posix()==rel and '..' not in p.parts and not p.is_absolute() and '\\' not in rel and ':' not in rel, 'Invalid path')
    t=ROOT
    for name in p.parts:
        require(not name.endswith((' ','.')) and not name.split('.')[0].upper() in {'CON','NUL','AUX','PRN'}, 'Invalid name')
        t=t/name
        require(not t.is_symlink() and t.resolve()==t and not (t.exists() and getattr(t.lstat(),'st_file_attributes',0)&1024),'Redirected path')
    return t

def managed(name):
    return name in {'wiki.py','START.md','AGENTS.md','CLAUDE.md','AI_COLLABORATION.md','PROJECT_MANUAL.md','LICENSE','THIRD-PARTY.txt','_meta/literature_record_schema.yml'} or name.startswith(('00_System/Protocols/','00_System/Templates/','00_System/Scripts/','00_System/Examples/','00_System/Environment/','.agents/skills/','.claude/skills/','.skills/')) or name in {PLUGIN+s for s in ('main.js','manifest.json','styles.css')}

def sha(b):
    return hashlib.sha256(b).hexdigest()

def git(*args):
    return subprocess.run(['git','-C',str(ROOT),*args],capture_output=True,text=True,encoding='utf8')

def doctor():
    has=shutil.which('git') is not None
    top=git('rev-parse','--show-toplevel') if has else None
    local=bool(top and not top.returncode and Path(top.stdout.strip()).resolve()==ROOT)
    features={'python':sys.version.split()[0],'local_git_root':local,'git_available':has,
        'PyYAML':bool(find_spec('yaml')),'PDF':bool(find_spec('fitz')),'charts':bool(find_spec('matplotlib')),
        'plugin':all(safe(PLUGIN+n).is_file() for n in ('main.js','styles.css','manifest.json')),
        'AI_client_cli': [c for c in ('codex','claude') if shutil.which(c)]}
    features['write_prerequisites']=local and features['PyYAML'] and sys.version_info>=(3,10)
    keys = ('codex','claude')
    routes = ('.agents','.claude')
    expected = {p.parent.name for p in safe('.agents/skills').glob('*/SKILL.md')}
    features['skill_files']={key:len(list(safe(r+'/skills').glob('*/SKILL.md'))) for key,r in zip(keys,routes)}
    features['skill_names_match']=len(expected)==9 and expected=={p.parent.name for p in safe('.claude/skills').glob('*/SKILL.md')}
    features['vs_code_recommendations']=safe('.vscode/extensions.json').is_file()
    features['VS_Code_extensions_and_login']='Check manually in VS Code. CLI detection is independent.'
    print(json.dumps(features,indent=2))
    return local

def init(enable):
    require(not (ROOT.parent/'plugins/package.json').exists(),'Use the Starter release outside the source tree.')
    if enable:
        require(shutil.which('git') and find_spec('yaml') and sys.version_info>=(3,10),'Install Git, Python 3.10+ and PyYAML first')
        r=git('rev-parse','--show-toplevel')
        if not r.returncode:
            require(Path(r.stdout.strip()).resolve()==ROOT,'Nested workspace. Move the vault first.')
        else:
            require(not any((p/'.git').exists() for p in [ROOT,*ROOT.parents]) and not any(os.getenv(x) for x in ('GIT_DIR','GIT_WORK_TREE')),'Check parent Git setup')
            require(not git('init','--quiet').returncode,'Git init failed')
    for folder in ['concepts','methods','synthesis','questions','references','01_Inbox','03_Raw_Sources/Papers','03_Raw_Sources/Converted/Papers','04_Source_Notes/Reading_Notes','07_Writing/Manuscripts','30_Projects/Registry','_meta/literature_records','_meta/reading_state']:
        safe(folder).mkdir(exist_ok=True,parents=True)
    if not list(safe('_meta/literature_records').glob('*.md')) and not safe('_meta/reading_events.jsonl').exists() and not safe('_meta/literature_index.json').exists():
        require(not list(safe('_meta/reading_state').glob('*.json')),'Existing reading state. Check records first.')
        safe('_meta/reading_events.jsonl').touch(exist_ok=False)
        safe('_meta/literature_index.json').write_text(json.dumps(dict(version=1,records=[],total=0,events=[],generated_at="2000-01-01T00:00:00Z")),encoding='utf8')
    doctor()

def check():
    require(find_spec('yaml'),'Install requirements-core.txt')
    checks=[['validate_agent_skills.py','--check'],['reading_manager.py','records','validate'],['reading_manager.py','check'],['generate_literature_index.py','--check']]
    bad=0
    for script,*args in checks:
        bad+=bool(subprocess.run([sys.executable,'-B','-X','utf8',str(SCRIPTS/script),*args],cwd=ROOT).returncode)
    require(not bad,f'{bad} checks failed')

def save(p,b):
    p.parent.mkdir(parents=True,exist_ok=True)
    q=p.with_name('.update-'+uuid.uuid4().hex)
    try:
        with q.open('xb') as f: f.write(b)
        os.replace(q,p)
    finally:
        q.unlink(missing_ok=True)

def upgrade(a):
    require(not safe('.ai-lock.json').exists(),'Active writer. Wait for release.')
    old=json.loads(safe(MANIFEST).read_bytes())
    blob=a.bundle.read_bytes()
    import io
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        require(sum(i.file_size for i in z.infolist()) < 64*1024**2,'Oversized package')
        raw=z.read(MANIFEST)
        new=json.loads(raw)
        require(old['product']==new['product']=='my-llm-wiki' and old['schema']==new['schema']==1,'Wrong product or schema')
        names=new['files']
        require(len(z.namelist())==len(names)+1 and set(z.namelist())=={MANIFEST,*names},'Unexpected entries')
        require(len(set(n.casefold() for n in names))==len(names),'Colliding paths')
        changes={}
        conflicts=[]
        for n,digest in names.items():
            require(managed(n),'Not a system file: '+n)
            p=safe(n)
            b=z.read(n)
            require(sha(b)==digest,'Broken payload: '+n)
            prev=p.read_bytes() if p.exists() else None
            if prev==b: continue
            if (prev is not None and sha(prev)!=old['files'].get(n)) or (prev is None and n in old['files']):
                conflicts.append(n)
            changes[n]=(prev,b)
    print(json.dumps(dict(target=new['version'],sha256=sha(blob),replace=list(changes),conflicts=conflicts,retained=list(set(old['files'])-set(names))),indent=2))
    if not a.apply:return
    require(a.sha256==sha(blob),'Verify archive against trusted release SHA256 first')
    require(not conflicts,'Resolve local edits before upgrading')
    if safe(MANIFEST).read_bytes()==raw and not changes:return
    changes[MANIFEST]=(safe(MANIFEST).read_bytes(),raw)
    lock=safe('.wiki-updating')
    with lock.open('x') as f:f.write(new['version'])
    done=[]
    try:
        backup=safe('.wiki-backup/'+uuid.uuid4().hex)
        for n,(prev,_) in changes.items():
            if prev is not None:save(backup/n,prev)
        save(backup/'created.json',json.dumps([n for n,(b,_) in changes.items() if b is None]).encode())
        print('Backup',backup)
        for n,(prev,b) in changes.items():
            t=safe(n)
            require(not safe('.ai-lock.json').exists() and (t.read_bytes() if t.exists() else None)==prev,'Concurrent edit')
            save(t,b)
            done.append(n)
            require(t.read_bytes()==b,'Verification failed')
    except BaseException:
        for n in reversed(done):
            oldb=changes[n][0]
            if oldb is None:safe(n).unlink()
            else:save(safe(n),oldb)
        raise
    finally:
        lock.unlink()

def preview_import(a):
    """Adopt a reviewed local manuscript in a NEW workspace without editing the original."""
    import re
    sys.path.insert(0,str(SCRIPTS))
    from manuscript_workspace import ManuscriptWorkspace, validate_project_id
    require(not safe('.ai-lock.json').exists(),'Active writer')
    key=validate_project_id(a.project)
    original=safe(a.file)
    require(original.suffix.lower()=='.md' and original.is_file() and original.stat().st_size<4_000_000,'Use a local Markdown manuscript under 4 MB')
    raw=original.read_bytes()
    body=raw.decode('utf-8-sig').replace('\r\n','\n').strip()+'\n'
    require(body.startswith('# ') and 'accepted-copy:' not in body and '![' not in body and not re.search(r'(?i)<(?:script|iframe|img|object)|\]\(\s*(?:javascript|file):',body),'Use a text manuscript starting with # Title. Check images and embedded content separately.')
    require(not safe('07_Writing/Manuscripts/'+key).exists(),'Use a new project ID')
    print('Project',key,'SHA256',sha(raw))
    print('\n'.join(l for l in body.splitlines() if l.startswith(('# ','## ')))[:1400])
    if not a.confirm:return
    require(sha(raw)==a.confirm,'The reviewed file changed')
    from tempfile import TemporaryDirectory
    folder=safe('07_Writing/Manuscripts')
    folder.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=folder) as tmp:
        manager=ManuscriptWorkspace(Path(tmp))
        manager.init(key,body.splitlines()[0][2:].strip())
        ws=manager.workspace(key)
        save(ws/'draft/01_introduction.md',body.encode())
        copy='---\naccepted_through: "import"\n---\n\n'+body
        save(ws/'reading/已确认稿.md',(copy+'<!-- accepted-copy:'+sha(copy.encode())+' -->\n').encode())
        require(not safe('.ai-lock.json').exists() and not (folder/key).exists() and original.read_bytes()==raw,'Concurrent change')
        ws.rename(folder/key)
    print('Open Writing → Versions. The approved import is a review baseline only.')

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    sub=cli.add_subparsers(dest='cmd',required=True)
    sub.add_parser('init').add_argument('--enable-local-git',action='store_true')
    sub.add_parser('doctor')
    sub.add_parser('check')
    imp=sub.add_parser('import')
    imp.add_argument('file')
    imp.add_argument('--project',required=True)
    imp.add_argument('--confirm')
    up=sub.add_parser('upgrade')
    up.add_argument('bundle',type=Path)
    g=up.add_mutually_exclusive_group(required=True)
    g.add_argument('--plan',action='store_true')
    g.add_argument('--apply',action='store_true')
    up.add_argument('--sha256')
    a=cli.parse_args()
    try:
        if a.cmd=='init':init(a.enable_local_git)
        elif a.cmd=='check':check()
        elif a.cmd=='import':preview_import(a)
        elif a.cmd=='doctor':doctor()
        else:upgrade(a)
    except (ValueError,KeyError,OSError,zipfile.BadZipFile) as error:
        sys.exit('Stopped: '+str(error))
