"""Parse the actual boot patch, execute its function with mocked FDT calls."""
import sys,subprocess,tempfile
from pathlib import Path
from unicorn import *
from unicorn.arm_const import *
from elftools.elf.elffile import ELFFile
z,r=sys.argv[1:]
b=Path(r)/'board/rhodesisland/epass'
for name in ('uboot/0021-*','linux/0015-*','linux/0028-*'):
    p=next((b/'patch').glob(name))
    s=subprocess.check_output(['git','apply','--numstat',str(p.resolve())],text=True)
    if not s: raise ValueError(name)
print('PASS patch syntax, 3 modified patch files')
t=(b/'uboot.env').read_text('utf8')
assert t.count('run rundfu;')==1 and 'run rundfu;' not in t.split('checkdtbsfit=',1)[1]
assert t.count('mw.l $fitaddr 0 1;')==2 and 'f1_left' in t
print('PASS DFU is non-erasing on ordinary NAND boot errors; explicit mailbox remains separate')
text=next((b/'patch/uboot').glob('0021-*')).read_text('utf8')
code='\n'.join(l[1:] for l in text.splitlines() if l.startswith('+') and not l.startswith('+++'))
code=code[:code.index('\n\tsrgn_fixup_cma_size(blob);')]
h=r"""
typedef unsigned u32;
struct ram {unsigned ram_size;} dram;
#define gd (&dram)
struct dt {int chosen,off,ram,cma;};
static int fdt_path_offset(struct dt *p,const char*s){ return s[1]=='c'?p->chosen:p->off; }
static int fdt_setprop_u32(struct dt *p,int n,const char*s,unsigned v){
    if(s[0]=='e'){p->ram=v;p->off+=3;}
    else if(n==p->off+1)p->cma=v>>20;
    return 0;
}
static int fdt_getprop(struct dt *p,int n,const char*s,int*x){return n==p->off+1;}
#define fdt_for_each_subnode(n,b,r) for(n=r;n<r+2;n++)
#define printf(...) ((void)0)
#define NULL ((void*)0)
"""
with tempfile.TemporaryDirectory() as d:
    p=Path(d)
    (p/'board.c').write_text(h+code+'''
int hand(unsigned mb,int chosen){
    struct dt t={chosen,8,0,0};
    gd->ram_size=mb<<20;
    srgn_fixup_cma_size(&t);
    return t.cma+256*t.ram;
}''')
    subprocess.run([z,'cc','-target','arm-freestanding-eabi','-mcpu=arm926ej_s','-marm','-O1','-fno-sanitize=all','-c',p/'board.c','-o',p/'board.o'],check=True)
    subprocess.run([z,'ld.lld','-e','hand','-Ttext=0x10000','-o',p/'b',p/'board.o'],check=True)
    u=Uc(UC_ARCH_ARM,UC_MODE_ARM);u.mem_map(0,0x100000)
    with (p/'b').open('rb') as file:
        elf=ELFFile(file)
        for s in elf.iter_sections():
            if s['sh_flags']&2:u.mem_write(s['sh_addr'],s.data())
        for n in (0,16,32,48,64,128):
            for chosen in (-1,1):
                u.reg_write(UC_ARM_REG_SP,0xf0000);u.reg_write(UC_ARM_REG_LR,0x50000)
                u.reg_write(UC_ARM_REG_R0,n);u.reg_write(UC_ARM_REG_R1,chosen&0xffffffff)
                u.emu_start(elf.header.e_entry,0x50000,count=5000)
                assert u.reg_read(UC_ARM_REG_R0)==(n*256 if n in (32,64) and chosen==1 else 0)+(32 if n==64 else 16)
print('PASS ARM U-Boot handoff 12 combinations: 32/64 MiB, missing chosen, offset changed, conservative fallback')
