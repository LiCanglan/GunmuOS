from pathlib import Path
import sys,tempfile,subprocess
from elftools.elf.elffile import ELFFile
from unicorn import *
from unicorn.arm_const import *
z=sys.argv[1]
folder=Path(sys.argv[2])
def measure(name):
 s=(folder/name).read_text()
 code=s[s.index('static unsigned long uaddr_cache'):s.index('static int srgn_get_phy_addr')]
 source="""
typedef unsigned phys_addr_t;
typedef unsigned char u8;
#define EINVAL 22
#define ENOMEM 12
#define SRGN_DEBUG_PRINT(...)
"""+code+"""
int init(unsigned n) {
 unsigned i; cache_count=0;
 for(i=0;i<n;i++){
    if(srgn_add_to_cache(0x40000000+i*0x55000,0x82000000+i*0x55000)) return -1;
 }
 return 0;
}
int probe(unsigned addr) {
 phys_addr_t out;
 if(srgn_get_phy_from_cache(addr,&out)) return 0;
 return out;
}
"""
 with tempfile.TemporaryDirectory() as d:
    p=Path(d)
    (p/'t.c').write_text(source)
    subprocess.run([z,'cc','-target','arm-freestanding-eabi','-mcpu=arm926ej_s','-marm','-O2','-fno-sanitize=all','-c',p/'t.c','-o',p/'t.o'],check=True)
    subprocess.run([z,'ld.lld','-e','probe','-Ttext=0x10000','-o',p/'t',p/'t.o'],check=True)
    u=Uc(UC_ARCH_ARM,UC_MODE_ARM)
    u.ctl_set_cpu_model(UC_CPU_ARM_926);u.mem_map(0,0x100000)
    with (p/'t').open('rb') as f:
        e=ELFFile(f)
        for seg in e.iter_sections():
            if seg['sh_flags']&2:u.mem_write(seg['sh_addr'],seg.data())
        sy={x.name:x['st_value'] for x in e.get_section_by_name('.symtab').iter_symbols()}
    count=[0]
    def tick(*a):count[0]+=1
    u.hook_add(UC_HOOK_CODE,tick)
    def call(fn,n):
        u.reg_write(UC_ARM_REG_SP,0xf0000); u.reg_write(UC_ARM_REG_LR,0x80000); u.reg_write(UC_ARM_REG_R0,n)
        u.emu_start(sy[fn],0x80000,count=6000)
        assert u.reg_read(UC_ARM_REG_PC)==0x80000
        return u.reg_read(UC_ARM_REG_R0)
    result=[]
    for n in [1,4,8,12,16,32,64,128,0,8]:
        assert call('init',n)==0
        count[0]=0
        for i in range(n):
            assert call('probe',0x40000000+i*0x55000)==0x82000000+i*0x55000
        result.append((n,count[0]))
        assert call('probe',0x40000000+n*0x55000)==0
    return result
for (n,b),(_,a) in zip(measure('before.c'),measure('after.c')):
 print('ARM926 lookup sweep slots',n,'before',b,'after',a)
