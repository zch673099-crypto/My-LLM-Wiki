"""Build isolated distribution files. Never point this at a user vault."""
import sys,os,json,shutil,hashlib,zipfile,subprocess,runpy,re,tempfile
from pathlib import Path
SRC=Path(__file__).resolve().parents[1]
V=SRC/'vault'
DIST=SRC/'plugins/dist'
out=SRC/'build'
out.mkdir(exist_ok=True)
M=runpy.run_path(str(V/'wiki.py'))
ver='1.0.0-rc.3'
def sha(b):return hashlib.sha256(b).hexdigest()
def save(name,files):
    with zipfile.ZipFile(out/('My-LLM-Wiki-'+name+'.zip'),'w',zipfile.ZIP_DEFLATED,compresslevel=7) as z:
        for n,b in sorted(files.items()):
            if re.search(r'(^|/)(?:\.git|node_modules|__pycache__|\.env|\.ai-lock.json|\.dialogue|.*\.local.json)(/|$)',n):raise RuntimeError(n)
            z.writestr(n,b)
def tree(folder):
    return {p.relative_to(folder).as_posix():p.read_bytes() for p in folder.rglob('*') if p.is_file() and not p.is_symlink() and '__pycache__' not in p.parts and p.suffix!='.pyc'}
def build():
    manifest=json.loads((SRC/'tools/release-files.json').read_bytes())
    for n,h in manifest.items():
        path=SRC/n
        if path.resolve()!=path or sha(path.read_bytes())!=h:
            raise ValueError('Unreviewed source change: '+n)

    meta=json.loads((DIST/'checksums.json').read_bytes())
    for name,digest in meta['source'].items():
        if sha((DIST.parent/name).read_bytes())!=digest:raise RuntimeError('Rebuild the plugin first')
    plugin={n:(DIST/n).read_bytes() for n in ('manifest.json','main.js','styles.css')}
    for n,b in plugin.items():assert sha(b)==json.loads((DIST/'checksums.json').read_bytes())['build'][n]
    save('Plugin',dict(plugin,**{'THIRD-PARTY.txt':(SRC/'THIRD-PARTY.txt').read_bytes(),'LICENSE':(SRC/'LICENSE').read_bytes()}))
    selected={n[6:]:(SRC/n).read_bytes() for n in manifest if n.startswith('vault/')}
    base={n:b for n,b in selected.items() if M['managed'](n) or n in ('.gitignore','.vscode/extensions.json','index.md','log.md','_meta/reading_events.jsonl','_meta/source_registry.yml')}
    for n in ('LICENSE','THIRD-PARTY.txt'):base[n]=(SRC/n).read_bytes()
    for n,b in plugin.items():base[M['PLUGIN']+n]=b
    system={n:b for n,b in base.items() if M['managed'](n) and n!='START.md'}
    base['platform.json']=system['platform.json']=json.dumps(dict(product='my-llm-wiki',schema=1,version=ver,files={n:sha(b) for n,b in system.items()}),sort_keys=True,indent=2).encode()
    save('Update',system)
    for label in ('Starter','AI-Demo'):
        data=base.copy()
        if label=='AI-Demo':
            ex=tree(SRC/'examples')
            approved=json.loads((SRC/'tools/example-allow.json').read_bytes())
            if set(ex)!=set(approved) or any(sha(ex[k])!=approved[k] for k in ex):raise ValueError('Review modified demo assets')
            for k,b in ex.items():
                if M['managed'](k) and k!='START.md':raise ValueError(k)
                data[k]=b
        else:
            data['30_Projects/项目总览.md']=b'# Projects\n\nNo registered project yet.\n'
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            root=Path(tmp)
            for n,b in data.items():
                p=root/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
            def run(*a):
                subprocess.run([sys.executable,'-B','-X','utf8',*a],cwd=root,check=True)
            run('wiki.py','init')
            for action in [('reading_manager.py','write'),('reading_manager.py','records','dashboard'),('generate_literature_index.py','--write')]:
                run('00_System/Scripts/'+action[0],*action[1:])
            run('wiki.py','check')
            files=tree(root)
            for d in root.rglob('*'):
                if d.is_dir() and not list(d.iterdir()):files[d.relative_to(root).as_posix()+'/']=b''
            save(label,files)
if __name__=='__main__':build()
