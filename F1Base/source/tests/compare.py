"""Compare ARM builds on MP4 samples. Dependencies pyelftools, av, unicorn."""
from pathlib import Path
import struct,subprocess,sys,av,tempfile
from elftools.elf.elffile import ELFFile
from unicorn import *
from unicorn.arm_const import *
Z,orig,new,media=sys.argv[1:]
orig,new,media=map(lambda x:Path(x).resolve(),[orig,new,media])
tmp=tempfile.TemporaryDirectory()
prefix=Path(tmp.name)
class Board:
    def __init__(self,root,ref):
        path=root/'src/vdec'
        out=prefix/str(int(ref));out.mkdir()
        names=['h264_parser','bitreader','arm_probe']+([] if ref else ['mp4_demux','f1base'])
        if not ref:names+=['nalu','h264_dpb','vdec_v4l2','sdrot']
        for n in names:
            subprocess.run([Z,'cc','-target','arm-linux-musleabi','-mcpu=arm926ej_s','-marm','-O2','-fno-pic','-ffunction-sections','-fdata-sections','-fno-builtin','-fno-stack-protector','-fno-sanitize=all','-I',path,'-Iinclude',*(['-DREF'] if ref else []),'-c','tests/arm_probe.c' if n=='arm_probe' else path/(n+'.c'),'-o',out/(n+'.o')],check=True)
        cmd=[Z,'ld.lld','-Ttext=0x10000','--gc-sections','-e','setup','-u','slice']
        if not ref:cmd+=['-u','read_one','-u','clock_test']
        subprocess.run(cmd+['-o',out/'probe',*sorted(out.glob('*.o'))],check=True)
        self.m=m=Uc(UC_ARCH_ARM,UC_MODE_ARM)
        m.ctl_set_cpu_model(UC_CPU_ARM_926)
        m.mem_map(0,0x1400000)
        with open(out/'probe','rb') as f:
            e=ELFFile(f)
            for s in e.iter_sections():
                if s['sh_flags'] & 2 and s['sh_type']!='SHT_NOBITS':m.mem_write(s['sh_addr'],s.data())
            self.s={s.name:s['st_value'] for s in e.get_section_by_name('.symtab').iter_symbols()}
        self.count=0
        def block(m,pc,size,d):self.count+=size//4
        def fast(m,pc,size,d):
            a,b,c=[m.reg_read(x) for x in [UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2]]
            if b>=0x400000:
                if c:m.mem_write(a,bytes(m.mem_read(b,c)))
                m.reg_write(UC_ARM_REG_PC,m.reg_read(UC_ARM_REG_LR))
        if not ref:
            a=self.s['memcpy'];m.hook_add(UC_HOOK_CODE,fast,begin=a,end=a)
            assert self.call('clock_test')==0
            print('PASS ARM build of all 8 vdec modules, 300 frame rational deadline, stall and dual RAM')
        self.hook=m.hook_add(UC_HOOK_BLOCK,block)
    def call(self,name,*args):
        m=self.m
        for i,a in enumerate(args):m.reg_write(UC_ARM_REG_R0+i,a)
        m.reg_write(UC_ARM_REG_SP,0x2ff000)
        m.reg_write(UC_ARM_REG_LR,0x300000)
        m.emu_start(self.s[name],0x300000,count=6000000)
        assert m.reg_read(UC_ARM_REG_PC)==0x300000,name
        return m.reg_read(UC_ARM_REG_R0)
    def nal(self,name,b):
        self.m.mem_write(0x310000,b)
        return self.call(name,0x310000,len(b))
print('Compiling reference and port',flush=True)
a,b=Board(orig,True),Board(new,False)
old=now=frames=reads=total=videos=multi=0
files=sorted(media.rglob('*.mp4'))
for f in files:
    with av.open(str(f)) as c:
        stream=c.streams.video[0]
        if stream.codec_context.name!='h264':continue
        x=stream.codec_context.extradata
        assert not a.nal('setup',x) and not b.nal('setup',x)
        lt=(x[4]&3)+1
        pk=[(p.pos,bytes(p)) for p in c.demux(stream) if p.size]
    for _,p in pk[:30]:
        i=cnt=0
        while i<len(p):
            n=int.from_bytes(p[i:i+lt],'big');i+=lt
            d=p[i:i+n];i+=n
            if not d or d[0]&31 not in (1,5):continue
            a.count=b.count=0
            n=a.nal('slice',d)
            assert n and n==b.nal('slice',d) and a.m.mem_read(a.s['hdr'],n)==b.m.mem_read(b.s['hdr'],n),(f,i)
            old+=a.count;now+=b.count;frames+=1;cnt+=1
        if cnt>1:multi+=1
    videos+=1
    print('video',videos,len(pk),'samples',flush=True)
    assert len(pk)<=12000 and f.stat().st_size<0x1000000
    b.m.mem_write(0x400000,f.read_bytes())
    table=b''.join(struct.pack('<QII',o,len(d),0) for o,d in pk)
    b.m.mem_write(b.s['samples'],table)
    cap=max(len(d) for o,d in pk)
    assert cap<262144
    for i,(off,d) in enumerate(pk):
        addr=b.call('read_one',i,len(pk),cap,0)
        assert addr and bytes(b.m.mem_read(addr,len(d)))==d
    reads+=int.from_bytes(b.m.mem_read(b.s['calls'],4),'little')
    total+=len(pk)
    assert not b.call('read_one',0,len(pk),cap,1)
    assert not b.call('read_one',len(pk),len(pk),cap,0)
assert frames and reads and videos
print('PASS ARM slice headers',frames,'identical, multiple-slice samples in subset',multi,'ARM instructions approx',old,now,flush=True)
print('PASS ARM pread simulation all packets',total,'byte identical, old/new reads',total,reads,'error and bounds',flush=True)
tmp.cleanup()