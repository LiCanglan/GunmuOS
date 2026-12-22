"""Reproducible ARM926EJ-S archive. Python 3.9+ and Zig 0.13."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import argparse,subprocess,hashlib,json,os,tempfile,shutil,time
root=Path(__file__).resolve().parents[1]
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def digest(obj):return hashlib.sha256(json.dumps(obj,sort_keys=True).encode()).hexdigest()
def run(cmd):subprocess.run(cmd,check=True,cwd=root)
def build():
    ap=argparse.ArgumentParser()
    ap.add_argument('--zig',default='zig')
    ap.add_argument('--out',type=Path,default=root/'out')
    a=ap.parse_args()
    z=Path(shutil.which(a.zig) or a.zig).resolve(strict=True)
    out=a.out.resolve()
    out.mkdir(exist_ok=True,parents=True)
    files=['bitreader','f1base']
    t=time.perf_counter()
    flags=['cc','-std=c11','-target','arm-freestanding-eabi','-mcpu=arm926ej_s','-marm','-mfloat-abi=soft','-O2','-g0','-ffreestanding','-fno-stack-protector','-fno-unwind-tables','-fno-sanitize=all','-fno-asynchronous-unwind-tables','-fno-pic','-fno-common','-Iinclude','-Wall','-Wextra','-Werror']
    ver=subprocess.check_output([z,'version'],text=True).strip()
    compiler=(str(z),ver,z.stat().st_size,z.stat().st_mtime_ns)
    meta=out/'inputs.json'
    prev=json.loads(meta.read_text()) if meta.exists() else {}
    with tempfile.TemporaryDirectory(dir=out) as d:
        def unit(k):
            src='src/'+k+'.c'
            sig=digest([compiler,flags,h(root/src),h(root/'include'/(k+'.h'))])
            dst=out/(k+'.o')
            if dst.exists() and prev.get(k)==[sig,h(dst)]:return [sig,h(dst)],False
            tmp=Path(d)/dst.name
            run([z,*flags,'-c',src,'-o',tmp])
            tmp.replace(dst)
            return [sig,h(dst)],True
        with ThreadPoolExecutor(2) as pool:parts=list(pool.map(unit,files))
        meta_new=dict(zip(files,[x[0] for x in parts]))
        lib=out/'libf1base.a'
        count=sum(x[1] for x in parts)
        if count or not lib.exists() or h(lib)!=prev.get('archive'):
            tmp=Path(d)/lib.name
            run([z,'ar','rcsD',tmp,*[out/(s+'.o') for s in files]])
            tmp.replace(lib)
        meta_new['archive']=h(lib)
        if meta_new!=prev:
            p=Path(d)/meta.name;p.write_text(json.dumps(meta_new));p.replace(meta)
    print('ARM926 soft-float | rebuilt',count,'of 2 | %.3fs'%(time.perf_counter()-t),lib.stat().st_size,'bytes',h(lib))
if __name__=='__main__':build()