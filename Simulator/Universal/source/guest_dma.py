"""Optional guest-backed frame pool for the existing Linux display adapter.

Use the player's normal checked surface allocator only when all three ABI call
sites match. Handles belong to its DRM file, never to Windows. Running this
path cannot change an ELF, a boot image or an on-disk firmware file.
"""
from hashlib import sha256
from unicorn.arm_const import (UC_ARM_REG_SP as SP,UC_ARM_REG_LR as LR,
    UC_ARM_REG_R0 as R0,UC_ARM_REG_R1 as R1,UC_ARM_REG_R2 as R2,
    UC_ARM_REG_R3 as R3,UC_ARM_REG_R12 as IP,UC_ARM_REG_PC as PC,UC_ARM_REG_CPSR as PSR)
ALLOC=0x12f3e4
ABI=((ALLOC,132,'012ae79fd4229f4afec69d3414006929d246938d79093377310142ebbeb714a6'),
     (0x15e08,200,'bc6a04e73e5a37e1c6614ff88ecede7357b42dcfd4676b2caa9b73b67388769f'),
     (0x12d408,80,'68ce26dd09ee4f5ab906d037d47b25a2fb456ee7940d733f49f63ad686620d40'))
def supported(app,observe):
    return observe==ABI[-1][0] and all(sha256(app[va-65536:va-65536+n]).hexdigest()==digest for va,n,digest in ABI)

class GuestPool:
    def __init__(self):
        self.saved=None
        self.frames=[]
    def reserve(self,v):
        c=v.cpu
        b=c.board
        m=v.m
        # A display session keeps its high-water mark. File close on
        # process exit returns every GEM, including a partial reservation.
        target=b.need_slots
        if self.saved is None:
            if target<=len(self.frames) or b.dma_error:return False
            sp=c.read(SP)
            ptr=sp-64
            if ptr&7 or ptr>>12!=(ptr+27)>>12 or not v.physical(ptr,True):
                b.dma_error='视频缓冲区地址不可用'
                return False
            self.saved={i:c.read(i) for i in (SP,LR,R0,R1,R2,R3,IP,PSR)}
            self.ptr=ptr
            self.scratch=bytes(m.mem_read(v.physical(ptr),28))
            c.write(SP,ptr)
        else:
            if c.read(SP)!=self.ptr:return False
            va=v.get32(self.ptr+20)
            pa=v.physical(va) if va else None
            if c.read(R0) or not pa or v.physical(va+0x59fff)!=pa+0x59fff or any(abs(pa-p)<0x5a000 for p in self.frames):
                b.dma_error='Linux 连续视频缓冲分配失败'
            else:
                self.frames.append(pa)
                b.live_slots=len(self.frames)
        if not b.dma_error and len(self.frames)<target:
            m.mem_write(v.physical(self.ptr),bytes(28))
            c.write(R0,0x25e700)
            c.write(R1,0)
            c.write(R2,self.ptr)
            c.write(LR,v.observe)
            c.write(PC,ALLOC)
            return True
        m.mem_write(v.physical(self.ptr),self.scratch)
        for key,val in self.saved.items():c.write(key,val)
        self.saved=None
        c.output('PCB / guest DRM NV12 slots='+str(len(self.frames))+' '+b.dma_error)
        return False
