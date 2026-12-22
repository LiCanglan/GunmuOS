"""a2.1 video-output peripheral for the verified ARM Linux player.

The guest owns PRTS, timers, LVGL, settings, input and the on-screen menu.
The host owns the external media directory, video codec and video plane.
"""
import struct
from dataclasses import replace
from device import asset
from display import Picture
from PIL import ImageOps
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_CPSR,UC_ARM_REG_LR,UC_ARM_REG_PC,UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2
from library import discover,MTP
from device import P,CFG,clipped
from media import Stream
from host import State
from PIL import Image,ImageDraw
from glyphs import label,REG

SCAN=0x154f0
MEMSET=0x12b34
SWITCH=0x13b74
SCHEDULE=0x138a4
TICK=0x13d34
LOG=0x2cc08
BATTERY=0x1cff4
VIDEO=(0x17184,0x1757c,0x175f0,0x17630,0x17710,0x17b98)
STRIDE=0x740
COUNT=P+0x3a008

def word(x):return struct.pack('<I',x)

class LinuxVideo:
    def __init__(self,cpu,home):
        self.cpu=cpu
        self.home=home
        self.m=cpu.m
        self.ram_end=0x80000000+cpu.ram_bytes
        self.entries=[]
        self.stream=None
        self.state=None
        self.return_to=None
        self.base=None
        self.chosen=0
        self.version=0
        self.pending=False
        self.last=None
        self.layer=None
        self.previous=None
        self.opaque=None
        self.notice=None
    def close(self):
        if self.stream:self.stream.close()
        self.stream=None
    def physical(self,va,write=False):
        # ARM926 short descriptors, 1 MiB sections and 4 KiB Linux pages.
        def load(p):
            if not 0x80000000<=p<=self.ram_end-4:raise ValueError('无效的页表位置')
            return int.from_bytes(self.m.mem_read(p,4),'little')
        l1=load(self.base+((va>>20)*4))
        if l1&3==2 and not write:
            p=(l1&0xfff00000)|(va&0xfffff)
            return p if 0x80000000<=p<self.ram_end else None
        if l1&3!=1:return None
        l2=load((l1&0xfffffc00)+((va>>10)&0x3fc))
        if not l2&2:return None
        if write and ((l2>>(4+2*((va>>10)&3)))&3)!=3:return None
        p=(l2&0xfffff000)|(va&0xfff)
        return p if 0x80000000<=p<self.ram_end else None
    def update(self,now,paused=False):
        if not self.state or not self.stream:return None
        self.stream.show(now,self.state,paused=paused)
        if self.stream.info and self.stream.info!=getattr(self,'last_info',''):
            self.last_info=self.stream.info
            self.cpu.output('PCB video / '+self.last_info)
        if self.stream.work:
            work=self.stream.work
            if self.stream is not getattr(self,'_charged',None):
                self._charged=self.stream
                self._work=0
            self.cpu.board.pending_work+=work-self._work
            self._work=work
        if self.stream.error:
            if self.notice is None:
                notice=Image.new('RGB',(360,640),'#081116')
                d=ImageDraw.Draw(notice)
                label(d,24,284,'素材无法播放',20,'#ff887b',REG,312)
                label(d,24,305,self.stream.error[:21],13,'#b9cbd5',REG,312)
                label(d,24,326,'按 4 打开菜单，选择其他干员',16,'#ebf3f5',REG,312)
                self.notice=notice
                self.cpu.output('video / media error: '+self.stream.error)
        else:self.notice=None
    def present(self):
        # Decoding and ARM execution publish immutable frames independently.
        # Only the window thread composites the latest pair.
        stream=self.stream
        if not self.state or not stream:return None
        picture=self.notice or stream.last
        layer=self.layer
        if layer is None:return picture
        if self.last is not picture or self.previous is not layer:
            # The UI often occupies an opaque rectangle below a moving video.
            # Check only on reuse so animated layers pay no extra scan.
            if self.previous is not layer:
                self.opaque=None
            elif self.opaque is None:
                self.opaque=False
                if layer.mode=='RGBA':
                    box=layer.getbbox()
                    if box and layer.getchannel('A').crop(box).getextrema()==(255,255):
                        self.opaque=(layer.crop(box).convert('RGB'),box[:2])
            self.last=picture
            self.previous=layer
            self.mixed=picture.copy()
            if self.opaque and picture.mode=='RGB':self.mixed.paste(*self.opaque)
            else:self.mixed.paste(layer,(0,0),layer)
        return self.mixed

class Video21(LinuxVideo):
    def __init__(self,cpu,home,app):
        super().__init__(cpu,home)
        self.signatures={}
        # A program can expose the MTP artwork / display bridge independently
        # of its name and version. No dependency on these hooks for boot or FEL.
        self.art=self.observe=self.meter=None
        if app[0x125190:0x125198]==b'MTP:ICON':
            ports=struct.unpack_from('<III',app,0x125198)
            if all(0x129000<=pc<0x13d000 and pc%4==0 for pc in ports):
                self.art,self.observe,self.meter=ports
        self.await_panel=bool(self.observe)
        self.app_bridge=app[0x1251a4:0x1251ac]==b'EP:APPS1'
        self.card=None
        self.card_data=None
        if self.app_bridge:
            port=struct.unpack_from('<I',app,0x1251ac)[0]
            if 0x20000<=port<0x80000 and port%4==0:
                self.card=port
                self.signatures[port]=bytes.fromhex('0000a0e31eff2fe145503a4341524431')
                self.m.hook_add(UC_HOOK_CODE,self.call,begin=port,end=port)
        from guest_dma import supported,GuestPool
        self.pool=GuestPool() if supported(app,self.observe) else None
        if self.pool:self.cpu.output('PCB / guest DRM allocator ABI supported')
        self.controls=Picture()
        self.graded_key=None
        self.initial_layer=self.initial_frame=None
        self.waiting_index=self.blank=None
        self.avatars={}
        for pc in (SCAN,SWITCH,SCHEDULE,TICK,BATTERY,LOG,*VIDEO,self.art,self.observe):
            if pc is None:continue
            self.signatures[pc]=app[pc-0x10000:pc-0x10000+16]
            self.m.hook_add(UC_HOOK_CODE,self.call,begin=pc,end=pc)
    def get32(self,va):
        address=self.physical(va)
        return struct.unpack('<I',self.m.mem_read(address,4))[0] if address else 0
    def sample(self):
        if not self.state:return
        cfg=self.get32(CFG+28)
        eco=cfg>>16==0xec00
        level=max(1,min(4 if eco else 9,self.get32(CFG+12) or 4))
        raw=self.get32(0x299c08)
        sharp,contrast,balance,tag=struct.unpack('<bbbB',word(raw))
        picture=(sharp,contrast,balance) if tag==0x56 and abs(sharp)<=5 and abs(contrast)<=10 and abs(balance)<=6 else (0,0,0)
        s=self.state
        if (s.eco,s.flags,s.picture,s.level)!=(eco,cfg&255,picture,level):
            self.state=replace(s,eco=eco,flags=cfg&255,picture=picture,level=level)
    def update(self,now,paused=False):
        if not self.await_panel:super().update(now,paused)
    def present(self):
        # Keep the last actual display scanout over the gap between DRM
        # dropping the boot plane and the codec publishing its first frame.
        stream=self.stream
        if self.await_panel:
            layer=self.layer
            if layer is not None and layer is not self.initial_layer:
                self.initial_frame=layer.convert('RGB')
                self.initial_layer=layer
            return self.initial_frame
        if self.initial_frame is not None:
            if self.pool and not self.notice and self.cpu.board.live_slots<self.cpu.board.need_slots:
                return self.initial_frame
            if not stream or (stream.last is self.blank and not self.notice):
                return self.initial_frame
            self.initial_layer=self.initial_frame=self.blank=None
        frame=super().present()
        s=self.state
        if frame is None or s is None or not self.observe:return frame
        if stream and not stream.calibrated:s=replace(s,picture=(0,0,0))
        key=(id(frame),s.level,s.picture)
        if key!=self.graded_key:
            self.graded=self.controls.grade(frame,s)
            self.raw_frame=frame
            self.graded_key=key
        return self.graded
    def thumbnail(self,index,va):
        if index>=len(self.entries) or va<0x29d000 or va>=0x80000000-78*74*2:return 0
        if index not in self.avatars:
            item=self.entries[index]
            file=asset(item['folder'],item.get('icon'))
            if not file:return 0
            try:
                with Image.open(file) as pic:
                    w,h=pic.size
                    if max(w,h)>1536 or w*h>1048576:return 0
                    crop=ImageOps.fit(pic.convert('RGBA'),(78,78),Image.Resampling.NEAREST).crop((0,2,78,76))
                    rgb=Image.new('RGB',crop.size,'#364454')
                    rgb.paste(crop,(0,0),crop)
                    self.avatars[index]=struct.pack('<5772H',*(((r>>3)<<11)|((g>>2)<<5)|(b>>3) for r,g,b in rgb.getdata()))
            except (ValueError,OSError,Image.DecompressionBombError):return 0
        data=self.avatars[index]
        while data:
            addr=self.physical(va,True)
            if addr is None:return 0
            chunk=min(4096-(va&4095),len(data))
            self.m.mem_write(addr,data[:chunk])
            va+=chunk
            data=data[chunk:]
        return 1
    def store(self,va,buf):
        if va<P+4 or va+len(buf)>COUNT+8:raise ValueError('干员数据越界')
        while buf:
            phys=self.physical(va,True)
            if phys is None:raise ValueError('干员目录页尚未就绪')
            n=min(len(buf),4096-(phys&4095))
            self.m.mem_write(phys,buf[:n])
            va+=n
            buf=buf[n:]
    def begin(self):
        self.close()
        self.avatars.clear()
        self.waiting_index=self.initial_layer=self.initial_frame=self.blank=None
        self.await_panel=bool(self.observe)
        self.entries=discover(self.home,(self.home/MTP/'sd').is_dir()).items[:128]
        self.state=None
        self.notice=None
        self.layer=None
        self.stream=Stream(self.entries,self.cpu.chip,self.cpu.board)
        if self.await_panel:self.blank=self.stream.last
        self.cpu.output('video / video output: host codec, %d entries'%len(self.entries))
    def fill(self):
        records=bytearray()
        for i,entry in enumerate(self.entries):
            record=bytearray(STRIDE)
            record[:4]=word(i)
            for off,b in ((4,clipped(entry['name'],40)),(60,clipped(entry['description'],256))):
                record[off:off+len(b)]=b
            if self.art:
                info=entry.get('opinfo')
                # Only bounded text fields, never pointers from the scanner.
                if info and len(info)>=0xd4 and info[:4]==word(1):
                    record[0x2d0:0x2d4]=word(1)
                    for a,size in ((0x368,20),(0x37c,40)):
                        text=info[a-0x2d0:a-0x2d0+size].split(b'\0')[0][:size-1]
                        record[a:a+len(text)]=text
                if entry.get('start'):record[0x1c0]=1
                if entry.get('overlay') and not record[0x368]:record[0x2dc]=1
            records.extend(record)
        self.store(P+8,bytes(records))
        self.store(COUNT,word(len(self.entries))+word(0))
    def play(self,i):
        if not 0<=i<len(self.entries):return
        if self.await_panel:
            # Older UI builds schedule during the asset scan. Do not start
            # either the transition clock or the decoder until UI takeover.
            self.waiting_index=i
            return
        p=self.physical(CFG+28)
        flags=self.m.mem_read(p,1)[0] if p else 0
        self.version+=1
        self.state=State(index=i,version=self.version,flags=flags,ready=True)
        self.pending=True
        self.cpu.output('video / play %d'%i)
    def call(self,m,pc,size,_):
        if m.reg_read(UC_ARM_REG_CPSR)&31!=16:return
        self.base=m.cpr_read(15,0,2,0,0,0,0)&0xffffc000
        if not 0x80000000<=self.base<=self.ram_end-0x4000:return
        phys=self.physical(pc)
        if not phys:return
        # A virtual signature may straddle non-adjacent physical pages
        # (the battery callback starts twelve bytes before a page boundary).
        left=4096-(pc&4095)
        if left<16:
            tail=self.physical(pc+left)
            if not tail or m.mem_read(phys,left)+m.mem_read(tail,16-left)!=self.signatures[pc]:return
        elif m.mem_read(phys,16)!=self.signatures[pc]:return
        r0,r1=m.reg_read(UC_ARM_REG_R0),m.reg_read(UC_ARM_REG_R1)
        lr=m.reg_read(UC_ARM_REG_LR)
        if pc==self.card:
            if self.card_data is None:
                from app_card import archive
                self.card_data=archive(self.home/MTP)
            chunk=self.card_data[r1:r1+4096]
            dest=self.physical(r0,True) if not r0&4095 and 0<r0<0x80000000 else None
            if dest and chunk:m.mem_write(dest,chunk)
            if not chunk:self.card_data=b''
            m.reg_write(UC_ARM_REG_R0,len(chunk) if dest else 0)
            m.reg_write(UC_ARM_REG_PC,lr)
            return
        if pc==self.observe:
            if self.pool and self.pool.reserve(self):return
            if self.await_panel:
                self.await_panel=False
                if self.waiting_index is not None:
                    self.play(self.waiting_index)
                    self.waiting_index=None
            self.sample()
            return
        if pc==self.art:
            m.reg_write(UC_ARM_REG_R0,self.thumbnail(r0,r1))
            m.reg_write(UC_ARM_REG_PC,lr)
            return
        if pc==BATTERY and self.cpu.board.adc:return  # let Linux IIO read the virtual RTP
        if pc==BATTERY and self.meter:
            from terminal import battery_state
            n,charging=battery_state()
            obj=self.get32(0x24b5d4)
            if obj and (self.app_bridge or n>=0 or charging):
                m.reg_write(UC_ARM_REG_R0,obj)
                raw=2550 if charging else 2099 if n==0 else 2100+((n-1)*100+2)//3
                if self.app_bridge:raw=0x4d540000|(int(charging)<<8)|(n+1)
                m.reg_write(UC_ARM_REG_R1,raw)
                m.reg_write(UC_ARM_REG_PC,self.meter)
                return
        if pc==LOG and r0>2:return
        if pc==SCAN:
            if self.return_to is not None and lr==SCAN:
                lr=self.return_to
                self.return_to=None
                self.fill()
            elif r0==P and lr==0x14118:
                self.begin()
                # Let the guest's own C runtime fault in private writable pages
                # for the operator table before transferring directory records.
                self.return_to=lr
                m.reg_write(UC_ARM_REG_R0,P+8)
                m.reg_write(UC_ARM_REG_R1,0)
                m.reg_write(UC_ARM_REG_R2,len(self.entries)*STRIDE)
                m.reg_write(UC_ARM_REG_LR,SCAN)
                m.reg_write(UC_ARM_REG_PC,MEMSET)
                return
            elif r0!=P:return
        elif pc==SWITCH:
            if r0==P:self.chosen=r1
            return
        elif pc==SCHEDULE:
            if r0!=P:return
            self.play(self.chosen)
        elif pc==TICK:
            # Video and transition work is asynchronous on the host.
            if self.pending:
                self.store(P+4,word(0))
                self.pending=False
            return
        elif pc in VIDEO and not self.state and pc in (0x17184,0x17710):
            self.play(self.chosen)
        m.reg_write(UC_ARM_REG_R0,0)
        m.reg_write(UC_ARM_REG_PC,lr)
