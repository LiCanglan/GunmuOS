"""Optional lower-overhead slice accounting for the desktop ARM926 core."""
import ctypes as ct
from pathlib import Path
from unicorn import UC_HOOK_BLOCK
from unicorn.arm_const import UC_ARM_REG_CPSR
from unicorn.unicorn_py3.unicorn import uc_hook_h, uclib

class Budget(ct.Structure):
    _fields_=[('remaining',ct.c_int),('stop',ct.c_void_p),('read',ct.c_void_p),('psr',ct.c_int)]

class ArmSlice:
    def __init__(self,m):
        self.m=m
        self.native=ct.CDLL(str(Path(__file__).with_suffix('.dll').resolve()))
        self.budget=Budget(0,ct.cast(uclib.uc_emu_stop,ct.c_void_p),ct.cast(uclib.uc_reg_read,ct.c_void_p),UC_ARM_REG_CPSR)
        self.handle=uc_hook_h()
        status=uclib.uc_hook_add(m._uch,ct.byref(self.handle),UC_HOOK_BLOCK,
                                 self.native.account,ct.byref(self.budget),1,0)
        if status:raise OSError('ARM block hook: %d'%status)
    def start(self,pc,count):
        self.budget.remaining=count
        self.m.emu_start(pc,0xffffffff)
