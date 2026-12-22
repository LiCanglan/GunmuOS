"""Optional Cedar migration bridge, for an a2.1 source tree only.
No binaries, root FS, layout or UI taken from another build.
"""
import sys,os,shutil,subprocess,tempfile,time,json,hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'tools'))
from port import copy,replace
def stage(src,out):
    copy(src,out)
    p=out/'display.c'
    t=p.read_text('utf8')
    if not all(s in t for s in ['play_checked','init_decoder','prime_video','close_display']):raise RuntimeError('need Eco RebootFix or Precision hooks')
    t+='''
/* Back off for sustained input pressure. Keep the full-queue idle path
 * and save-power profile. No spin, no decoder reference frame dropped. */
SEC(0) void f1_feed_wait(U misses){
    U pause=50000;
    if(!ECO && misses<5)pause=2000U<<misses;
    CALL(0x12ed0,pause);
}
'''
    p.write_text(t,'utf8')
    p=out/'build_prts.py'
    t=p.read_text('utf8')
    t=replace(t,"    card=ELFFile(",'''    # This call is reached only when available space < the pending AU.
    # Keep the original parser's r7 retry count, locks and request checks.
    assert u32(app,0x70c8)==50000
    op(0x16ec0,'ldr r0,[pc,#0x200]','mov r0,r7')
    op(0x16ec4,'bl 0x12ed0','bl %d'%sym['f1_feed_wait'])
    card=ELFFile(''')
    p.write_text(t,'utf8')
    print('Staged Eco copy',out)
def build(d,z):
    d=d.resolve();z=Path(z).resolve(strict=True)
    t=time.perf_counter()
    names='type tune ui meter panel display ticks'.split()
    flags=['cc','-target','arm-freestanding-eabi','-mcpu=arm926ej_s','-marm','-Oz','-fno-stack-protector','-fno-sanitize=all','-ffreestanding','-fno-unwind-tables','-fno-asynchronous-unwind-tables','-fno-pic']
    def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
    def key(x):return hashlib.sha256(json.dumps(x).encode()).hexdigest()
    cc=[str(z),z.stat().st_size,z.stat().st_mtime_ns,flags]
    hdr=[(a.name,h(a)) for a in sorted(d.glob('*.h'))]
    cfg=d/'.f1cache.json'
    prev=json.loads(cfg.read_text()) if cfg.exists() else {}
    with tempfile.TemporaryDirectory(dir=d) as td:
        def unit(n):
            p=d/(n+'.c');o=d/(n+'.o')
            k=key([cc,hdr,h(p)])
            if o.exists() and prev.get(n)==[k,h(o)]:return [k,h(o)],0
            new=Path(td)/o.name
            subprocess.run([z,*flags,'-c',p.name,'-o',new],cwd=d,check=True)
            new.replace(o)
            return [k,h(o)],1
        with ThreadPoolExecutor(max_workers=3) as pool:res=list(pool.map(unit,names))
        inputs={n:u[0] for n,u in zip(names,res)}
        elf=d/'core.elf';k=key([inputs,h(d/'link.ld')])
        if not elf.exists() or prev.get('elf')!=[k,h(elf)]:
            new=Path(td)/'core.elf'
            subprocess.run([z,'ld.lld','-T','link.ld','-o',new,*[n+'.o' for n in names]],cwd=d,check=True)
            new.replace(elf)
        inputs['elf']=[k,h(elf)]
        if inputs!=prev:
            new=Path(td)/'inputs';new.write_text(json.dumps(inputs));new.replace(cfg)
    print('Eco core rebuilt',sum(x[1] for x in res),'of 7, %.3fs'%(time.perf_counter()-t))
if __name__=='__main__':
    import argparse
    a=argparse.ArgumentParser()
    a.add_argument('source',type=Path);a.add_argument('out',type=Path);a.add_argument('--zig',required=True);a.add_argument('--reuse',action='store_true')
    arg=a.parse_args()
    if not arg.reuse:stage(arg.source,arg.out)
    elif not (arg.out/'.f1cache.json').is_file():raise RuntimeError('not a previously built directory')
    build(arg.out,arg.zig)