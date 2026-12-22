from pathlib import Path
import os,sys,json
from unicorn import *
from unicorn.arm_const import *
p=Path(sys.argv[1])
elf=(p/'eco6.elf').read_bytes()
sym=json.loads((p/'symbols.json').read_text())
assert 'f1_feed_wait' in sym
u=Uc(UC_ARCH_ARM,UC_MODE_ARM)
u.ctl_set_cpu_model(UC_CPU_ARM_926)
u.mem_map(0x10000,0x300000);u.mem_write(0x10000,elf)
for eco in [False,True]:
    u.mem_write(0x250410+30,b'\x00\xec' if eco else b'\0\0')
    for i in [0,1,2,3,4,5,6,100,1999]:
        u.reg_write(UC_ARM_REG_SP,0x2ff000)
        u.reg_write(UC_ARM_REG_R7,i)
        u.ctl_flush_tb()
        u.emu_start(0x16ec0,0x12ed0,count=120)
        assert u.reg_read(UC_ARM_REG_PC)==0x12ed0
        assert u.reg_read(UC_ARM_REG_R0)==(50000 if eco or i>=5 else 2000<<i)
        u.mem_write(0x12ed0,bytes.fromhex('1eff2fe1'))
        u.ctl_flush_tb()
        u.emu_start(0x12ed0,0x16da4,count=80)
        assert u.reg_read(UC_ARM_REG_PC)==0x16da4
        assert u.reg_read(UC_ARM_REG_SP)==0x2ff000 and u.reg_read(UC_ARM_REG_R7)==i+1
print('PASS Cedar 18 cases, parser branch, sleep duration and control returned intact')