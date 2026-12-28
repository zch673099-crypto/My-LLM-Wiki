"""Assemble a public source snapshot and an offline website after smoke tests."""
from pathlib import Path
import argparse, hashlib, json, re, zipfile, io, sys
sys.path.insert(0,str(Path(__file__).parent))
from build import SRC, out, save, sha
manifest=SRC/'tools/release-files.json'
def check(name,b):
    if not name or '\\' in name or ':' in name or name.startswith('/') or '..' in name.split('/'):
        raise ValueError(name)
    if re.search(r'(^|/)(?:\.git|node_modules|__pycache__|\.env.*|\.ai-lock.*|\.dialogue|\.wiki-backup|\.ai-working\.md|.*\.local\.json|.*\.(?:pyc|pem|key|pdf|docx|db))(/|$)',name,re.I):
        raise ValueError(name)
    if name.endswith(('.png','.zip')):return
    s=b.decode('utf-8-sig')
    pat=r'(?i)(?:[A-Z]:[\\/]+Users[\\/]+[^\\/ \n]{2,}|gh[pousr]_[A-Za-z0-9]{32,}|github_pat_[A-Za-z0-9_]{30,}|sk-[A-Za-z0-9_-]{28,}|-----BEGIN (?:RSA |OPENSSH )?PRIVATE KEY-----|https?://\w+:[^/ ]+@)'
    if re.search(pat,s):raise ValueError('Review potential private data in '+name)
def source():
    files={}
    for n,h in json.loads(manifest.read_bytes()).items():
        check(n,b'')
        p=SRC/n
        if p.resolve()!=p:raise ValueError(n)
        b=p.read_bytes()
        if sha(b)!=h:raise ValueError(n)
        check(n,b)
        files[n]=b
    files['tools/release-files.json']=manifest.read_bytes()
    return files
def bundle(label):
    name='My-LLM-Wiki-'+label+'.zip'
    raw=(out/name).read_bytes()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if z.testzip() or len({k.casefold() for k in z.namelist()})!=len(z.namelist()):raise ValueError(name)
        for k in z.namelist():
            check(k,z.read(k))
    return name,raw
def sums(d):
    return ''.join(sha(raw)+'  '+n+'\n' for n,raw in sorted(d.items())).encode()
def main():
    files=source()
    for doc in ['README.md','README.zh-CN.md']:
        content=files[doc].decode()
        for target in re.findall(r'\]\(([^)]+)\)',content):
            if target.startswith('https://'):continue
            if target.startswith('#'):
                if ('id="'+target[1:]+'"') not in content:raise ValueError(target)
            elif target not in files:raise ValueError(target)
    for name in ['docs/index.html','docs/zh.html']:
        if files[name].count(b'data-prefix=')!=27:raise ValueError(name)
    save('Source',files)
    packs=dict(bundle(k) for k in ['AI-Demo','Starter','Plugin','Update','Source'])
    site={k[5:]:b for k,b in files.items() if k.startswith('docs/')}
    for page in ['index.html','zh.html']:
        site[page]=site[page].replace(b'data-package="source"',b'data-package="site"')
    site.update({'downloads/'+k:b for k,b in packs.items()})
    site['downloads/SHA256SUMS']=sums(packs)
    for n in ('index.html','zh.html'):
        for path in re.findall(r'(?:src|href)="([^"]+)"',site[n].decode()):
            if path in ('https://x.com/poteto_zch','https://obsidian.md/brand','https://code.visualstudio.com/brand'):continue
            if path.startswith('#') and ('id="'+path[1:]+'"') not in site[n].decode():raise ValueError(path)
            if not path.startswith('#') and path not in site:raise ValueError('Broken link '+path)
    save('Site',site)
    packs.update([bundle('Site')])
    (out/'SHA256SUMS').write_bytes(sums(packs))
    print(len(files),'source files.',len(site),'site files.',len(packs),'verified archives.')
if __name__=='__main__': main()
