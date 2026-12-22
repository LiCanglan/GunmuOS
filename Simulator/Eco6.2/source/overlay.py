"""Use the player's own opinfo compositor and LVGL fonts with two virtual DRM buffers."""
import struct
from PIL import Image
from sim import UC_ARM_REG_SP
from device import Sim,RES,pack,R,UC_HOOK_CODE,BX,asset

SIZE=(360,640)
N=360*640*4
CTX=0x2500cc
RESOURCES=('ak_bar','btm_left_bar','top_left_rect','top_left_rhodes','top_right_bar','top_right_arrow')
class Overlay(Sim):
    def __init__(self):
        super().__init__((RES/'eco.elf').read_bytes())
        self.run(0x52fdc)   # lv_init
        self.handle=self.alloc(0xf0)
        self.spec=self.alloc(0x340)
        self.layer=self.alloc(16)
        self.buffers=[self.alloc(N),self.alloc(N)]
        self.assets=[self.upload(RES/'rom'/'res'/(f+'.png')) for f in RESOURCES]
        self.custom=(self.alloc(N),self.alloc(N))
        for pc in (0x15918,0x15904,0x159d8,0x15940,0x2dc88,0x2d184,0x2d024):
            self.w(pc,BX)
            self.m.hook_add(UC_HOOK_CODE,self.port,begin=pc,end=pc)
        self.m.ctl_flush_tb()
    def upload(self,path,ptr=None):
        with Image.open(path) as im:
            if im.width>360 or im.height>640:
                im=im.crop((0,0,min(360,im.width),min(640,im.height)))
            data=im.convert('RGBA').tobytes('raw','BGRA')
            if ptr is None:ptr=self.alloc(len(data))
            self.w(ptr,data)
            return im.width,im.height,ptr
    def port(self,m,pc,size,_):
        a,b,c,d=[m.reg_read(x) for x in R[:4]]
        if pc==0x2dc88:
            for addr,value in zip((b,c,d),self.assets[a]):
                if addr:self.w(addr,pack(value))
        elif pc==0x15918:
            self.w(self.layer+8,pack(self.buffers[self.index]))
            self.w(c,pack(self.layer))
        elif pc==0x15904:
            self.display=self.buffers[self.index]
            self.index=1-self.index
        elif pc==0x2d184:
            # Consume the firmware's own ease-in/out Y table. The virtual
            # display advances it on its 20 ms clock in place of timerfd.
            sp=m.reg_read(UC_ARM_REG_SP)
            if self.u(sp+16)==0x17bb4:
                record=self.u(sp+20)
                x,y,num=self.u(record+4),self.u(record+8),self.u(record+16)
                self.motion=struct.unpack('<'+'h'*num,self.read(y,2*num))
                for ptr in (x,y,record):self.release(ptr)
        m.reg_write(R[0],0)
    def begin(self,entry):
        self.index=0
        self.w(self.handle,pack(0,self.handle+12)+bytes(0xe8))
        self.w(self.spec,entry['opinfo'])
        self.kind=self.u(self.spec)
        self.step=0
        self.motion=(0,)
        self.layer_image=None
        self.composite_key=self.result=None
        # Extremely long or corrupt duration values must not cause unbounded
        # allocations in the desktop emulator.
        if self.kind==0:self.w(self.spec+8,pack(min(60_000_000,self.u(self.spec+8))))
        opts=entry['overlay']['options']
        fields=[('operator_class_icon',0x1a4),('logo',0x330)] if self.kind==1 else [('image',0x8c)]
        for ptr,(name,off) in zip(self.custom,fields):
            path=asset(entry['folder'],opts.get(name))
            if path and self.string(self.spec+off-128):
                self.w(self.spec+off,pack(*self.upload(path,ptr)))
        self.run(0x2c1f0 if self.kind==1 else 0x2c0ec,self.handle,self.spec)
    def advance(self,n):
        if self.layer_image is not None and (self.kind==0 or n==self.step):
            return self.layer_image
        if self.kind==1:
            # All fields have a bounded length. After 850 ticks the only
            # change is the 100 px arrow strip. Bound catch-up after sleep.
            while self.step<min(n,850):
                self.run(0x2b710,CTX)
                self.step+=1
            if n>self.step+1:
                count=n-self.step-1
                self.w(CTX+0x17c,pack((self.u(CTX+0x17c)-count-1)%100+1))
                self.w(CTX+8,pack(n-1))
                self.step=n-1
            if self.step<n:
                self.run(0x2b710,CTX)
                self.step+=1
        self.layer_image=Image.frombytes('RGBA',SIZE,bytes(self.read(self.display,N)),'raw','BGRA')
        return self.layer_image
    def composite(self,base,elapsed):
        tick=max(0,int(elapsed*50))
        layer=self.advance(tick+1)
        offset=self.motion[min(tick,len(self.motion)-1)]
        if offset>=640:return base
        if self.composite_key is not None:
            b,l,y=self.composite_key
            if base is b and layer is l and y==offset:return self.result
        image=base.copy()
        image.paste(layer,(0,offset),layer)
        self.composite_key=(base,layer,offset)
        self.result=image
        return image
