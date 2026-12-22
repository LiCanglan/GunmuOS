"""a1.4 ARM926 process. Run the firmware's main loop, PRTS, scanner, font
and UI. Only Linux APIs and the DRM/video hardware touch host adapters."""
from chip import Chip
import time,struct,random,logging
from threading import Thread,Event
from queue import Queue, Empty
from collections import deque
from PIL import Image
from host import State
from sim import Sim,FB,SP,END,R,pack,BX
from firmware import LEGACY_ABI,sha
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_ARM,UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_PC,UC_ARM_REG_LR,UC_ARM_REG_SP,UC_CPU_ARM_926

UI=0x2b378
PRTS=0x2b280
PROFILE=LEGACY_ABI
END_FRAME=0x122d0
def file_bytes(path,n):
    if path and path.is_file() and path.stat().st_size==n:
        return path.read_bytes()

class Player14(Sim):
    def __init__(self,code,entries,home,chip=Chip.F1C200S):
        self.ram_bytes=chip.ram
        if sha(code)!=PROFILE['app']:raise ValueError('a1.4 应用校验失败')
        self.m=m=Uc(UC_ARCH_ARM,UC_MODE_ARM)
        m.ctl_set_cpu_model(UC_CPU_ARM_926)
        m.mem_map(0x10000,self.ram_bytes-0x10000)
        self.w=m.mem_write
        self.read=m.mem_read
        self.w(0x10000,code[:0xada8])
        self.w(0x2ae70,code[0xae70:0xb1e4])
        self.mem={}
        self.spare={}
        self.high=0x700000
        self.event=None
        self.start=time.monotonic()
        self.version=0
        self.index=0
        self.intro=False
        self.entries=entries[:50]
        self.home=home
        self.cfg=home/'Electric Pass'/'app'/'epass_cfg-a1.4.bin'
        self.saved=file_bytes(self.cfg,24)
        if self.saved and (self.saved[:12]!=b'FNOCSAPE'+pack(1) or
                           any(a>b for a,b in zip(struct.unpack_from('<III',self.saved,12),(10,3,2)))):
            self.saved=None
        self.notice=''
        self.layer=None
        self.dirty=True
        self.directory={}
        self.files={}
        self.media={}
        self.fp={}
        self.usb=False
        self.levels=deque(maxlen=2)
        self.us=deque(maxlen=2)
        self.files[b'/assets/display.argb']=home/'Electric Pass/assets/display.argb'
        sd=False
        for i,e in enumerate(self.entries):
            mount=b'/sd/assets' if e.get('mount')=='/sd/assets/' else b'/assets'
            sd=sd or mount==b'/sd/assets'
            name=e['folder'].name.encode('utf8')
            if len(name)>75 or name in self.directory.get(mount,[]):name=('op%03d'%i).encode()
            self.directory.setdefault(mount,[]).append(name)
            prefix=mount+b'/'+name+b'/'
            for filename,path in [(b'loop.mp4',e['video']),(b'intro.mp4',e.get('start'))]:
                if path:
                    self.files[prefix+filename]=path
                    self.media[prefix+filename]=(i,filename==b'intro.mp4')
            for f in ('logo.argb','overlay.argb','epconfig.txt'):
                p=e['folder']/f
                if p.is_file():self.files[prefix+f.encode()]=p
        bindings={int(k):v for k,v in PROFILE['imports'].items()}
        for fn in ('drm_warpper_init','drm_warpper_init_layer','drm_warpper_get_layer_buffer',
                   'drm_warpper_set_layer_position','drm_warpper_set_ui_alpha','mediaplayer_init',
                   'mediaplayer_set_output_buffer','mediaplayer_set_video','mediaplayer_start',
                   'mediaplayer_stop','log_log','enter_usb_download','fbdraw_argb_bitmap_from_file',
                   'fbdraw_argb_bitmap_region_from_file','fbdraw_argb_bitmap_from_file_with_delay'):
            bindings[PROFILE['symbols'][fn]]=fn
        self.func={}
        for addr,fn in bindings.items():
            if fn in ('log_log','usleep','puts','printf','signal','close','fclose','closedir','fflush'):
                self.w(addr,bytes.fromhex('0000a0e31eff2fe1'))
                continue
            target=0x350000+4*len(self.func)
            self.func[target]=fn
            self.w(addr,pack(0xea000000|((target-addr-8)>>2)))
        self.w(0x350000,BX*len(self.func))
        m.hook_add(UC_HOOK_CODE,self.external,begin=0x350000,end=0x350000+len(self.func)*4-1)
        self.w(0x380000,pack(0x380100,0x380120,0))
        self.w(0x380100,b'epass_drm_app\0')
        self.w(0x380120,b'aux\0')
        m.reg_write(UC_ARM_REG_SP,SP)
        m.reg_write(UC_ARM_REG_LR,END)
        m.reg_write(R[0],2 if sd else 1)
        m.reg_write(R[1],0x380000)
        self.tick(None,PROFILE['symbols']['main'])
        self.tick()

    def external(self,m,pc,size,user):
        name=self.func[pc]
        a,b,c,d=[m.reg_read(r) for r in R[:4]]
        sp=m.reg_read(UC_ARM_REG_SP)
        ret=0
        if name in ('_Znwj','malloc'):ret=self.alloc(a)
        elif name=='opendir':
            p=self.string(a)
            self.files_iter=iter(self.directory.get(p,()))
            ret=33
        elif name=='readdir64':
            n=next(self.files_iter,None)
            if n:
                ret=0x380200
                self.w(ret,bytes(18)+b'\x04'+n+b'\0')
        elif name=='access':ret=0 if self.string(a) in self.files else -1
        elif name=='gettimeofday':
            us=int((time.monotonic()-self.start)*1000000)
            self.w(a,pack(us//1000000,us%1000000))
        elif name=='open64':
            path=self.string(a)
            ret=22 if b'event0' in path else -1
        elif name=='libevdev_new_from_fd':self.w(b,pack(22))
        elif name=='libevdev_get_name':ret=0x380100
        elif name=='libevdev_next_event':
            if self.event:
                self.w(c,self.event)
                self.event=None
            else:ret=-11
        elif name=='drm_warpper_get_layer_buffer':
            self.w(c,pack(FB if b==1 else 0x600000))
        elif name=='mediaplayer_set_video':
            path=self.string(b)
            self.index,self.intro=self.media[path]
            self.version+=1
            self.dirty=True
        elif name.startswith(('drm_warpper_','mediaplayer_')):pass
        elif name=='rand':ret=random.randrange(0x7fffffff)
        elif name=='enter_usb_download':self.usb=True
        elif name=='fopen64':
            path,mode=self.string(a),self.string(b)
            if path==b'/root/epass_cfg.bin':
                ret=(11 if self.saved else 0) if b'r' in mode else 12
            elif path.endswith(b'/brightness'):ret=13
            elif path in self.files:
                self.fp[14]=self.files[path]
                ret=14
        elif name=='fread' and d==11 and b*c==24:
            self.w(a,self.saved)
            ret=1
        elif name=='fwrite' and d==12 and b*c==24:
            self.saved=bytes(self.read(a,24))
            ret=1
        elif name=='__isoc99_fscanf' and a==14:
            with self.fp[a].open('rb') as f:parts=f.read(96).split()
            try:
                stamp=int(parts[0])
                color=int(parts[1],16)
                self.w(c,struct.pack('<Q',max(0,min(stamp,3600000000))))
                self.w(d,pack(color))
                ret=2
            except (ValueError,IndexError):ret=-1
        elif name=='snprintf':
            fmt=self.string(c)
            if fmt==b'%s/%s':txt=self.string(d)+b'/'+self.string(self.u(sp))
            elif b'%lld' in fmt:
                txt=fmt.replace(b'%lld',b'%d')%(d,self.string(self.u(sp)),self.u(sp+4),self.u(sp+8),self.u(sp+16))
            else:raise ValueError(('a1.4 snprintf',fmt))
            if b:self.w(a,txt[:b-1]+b'\0')
            ret=len(txt)
        elif name=='vsprintf':
            fmt=self.string(b)
            value=self.u(c)
            txt=fmt%(self.string(value) if b'%s' in fmt else value)
            self.w(a,txt[:511]+b'\0')
            ret=len(txt)
        elif name=='fbdraw_argb_bitmap_region_from_file':
            # Partial logo blits during transitions are composited by the video layer.
            ret=-1
        elif name.startswith('fbdraw_argb_bitmap_from_file'):
            path=self.string(self.u(sp+4))
            data=file_bytes(self.files.get(path),360*640*4)
            if data:
                self.w(FB,data)
                self.dirty=True
            else:ret=-1
        else:return super().external(m,pc,size,user)
        m.reg_write(R[0],ret&0xffffffff)

    def tick(self,key=None,pc=0x1225c):
        if key:
            k,down=key
            self.event=struct.pack('<IIHHI',0,0,1,k,down)
            self.dirty=True
        if self.u(UI+0x28)!=3 or self.u(UI+0x24):self.dirty=True
        if self.u(PRTS+0xdc)==1 and self.u(PRTS+0x10)==1:
            # With one asset the firmware's "pick a different random item" loop cannot terminate.
            self.w(PRTS+0xe8,struct.pack('<Q',int((time.monotonic()-self.start)*1e6)))
        self.m.emu_start(pc,END_FRAME,timeout=1800000)
        if self.m.reg_read(UC_ARM_REG_PC)!=END_FRAME:
            raise RuntimeError(f'a1.4 主循环停止 {self.m.reg_read(UC_ARM_REG_PC):08x}')
        if self.dirty:
            raw=bytes(self.read(FB,360*640*4))
            im=Image.frombytes('RGBA',(360,640),raw,'raw','BGRA').transpose(Image.Transpose.ROTATE_180)
            self.layer=im if im.getbbox() else None
            self.dirty=False
        return self.u(UI+8)

def assets14(home,sd):
    """The a1.4 loader scans directories containing loop.mp4, without JSON."""
    from media import Clip
    from device import RES,asset
    import json
    root=home/'Electric Pass'
    items=[]
    (root/'app').mkdir(exist_ok=True,parents=True)
    for mount in (['assets','sd/assets'] if sd else ['assets']):
        volume=root/mount
        volume.mkdir(exist_ok=True,parents=True)
        for folder in sorted(volume.iterdir()):
            if not folder.is_dir() or len(items)>=50:continue
            loop=folder/'loop.mp4'
            intro=folder/'intro.mp4'
            if not loop.is_file():
                # Make a newer pack's configured loop visible at the a1.4 virtual path.
                try:
                    desc=json.loads((folder/'epconfig.json').read_text('utf-8-sig'))
                    loop=asset(folder,desc['loop']['file'])
                    if not loop:continue
                except (OSError,KeyError,ValueError,TypeError,AttributeError):continue
            try:
                Clip(loop).close()
            except Exception:
                logging.warning('a1.4 skipped invalid loop video')
                continue
            if intro.is_file():
                try:Clip(intro).close()
                except Exception:intro=None
            else:intro=None
            items.append(dict(folder=folder,mount='/'+mount+'/',name=folder.name,video=loop,start=intro))
    if not items:
        # Keep the menu usable before the user has imported their first file.
        fallback=RES/'rom'/'fallback'
        items.append(dict(folder=fallback,mount='/assets/',name='fallback',video=fallback/'loop_1.mp4',start=None))
    return items

class Machine14(Thread):
    def __init__(self,code,home,sd,chip=Chip.F1C200S):
        self.chip=chip
        super().__init__(daemon=True,name='a1.4 ARM926')
        self.state=State()
        self.jobs=Queue()
        self.halt=Event()
        self.visible=Event()
        self.code,self.home,self.sd=code,home,sd
        self.entries=None
        self.failed=''
        self.loader_usb=False
    def edge(self,k,down):
        if self.jobs.qsize()<24 or not down:self.jobs.put((k,int(down)))
    def stop(self):
        self.halt.set()
        self.jobs.put(None)
    def publish(self):
        p=self.program
        level=max(0,min(9,p.u(UI+0x18)-1))
        self.state=State(layer=p.layer,scene=p.u(UI+8),index=p.index,version=p.version,
                         level=level,flags=0 if p.intro else 2,ready=True,sd=self.sd)
        self.loader_usb=p.usb
    def run(self):
        try:
            self.entries=assets14(self.home,self.sd)
            if self.halt.is_set():return
            self.program=p=Player14(self.code,self.entries,self.home,self.chip)
            self.code=None
            self.publish()
            while not self.halt.is_set() and not self.visible.wait(.1):pass
            p.start=time.monotonic()
            last=p.saved
            while not self.halt.is_set() and not p.usb:
                try:edge=self.jobs.get(timeout=.05)
                except Empty:edge=None
                if self.halt.is_set():break
                p.tick(edge)
                if last!=p.saved:
                    tmp=p.cfg.with_suffix('.tmp')
                    tmp.write_bytes(p.saved)
                    tmp.replace(p.cfg)
                    last=p.saved
                self.publish()
        except Exception as e:
            self.failed=str(e) or type(e).__name__
            logging.exception('a1.4 ARM player')

class Boot14:
    def __init__(self,code,sd):
        self.started=time.monotonic()
        self.last=None
        self.sd=sd
        self.error=''
        self.usb=False
    def draw(self,force=False):
        from glyphs import label,MONO
        from PIL import ImageDraw
        from terminal import mark
        t=time.monotonic()-self.started
        key=(min(int(t*2),6),self.error,self.usb)
        if self.last==key and not force:return None
        self.last=key
        im=Image.new('RGB',(360,640),'#070e12')
        d=ImageDraw.Draw(im)
        d.bitmap((106,86),mark(148),fill='white')
        def line(y,text,col='#dbe5ed',face=MONO):
            label(d,20,y,text,15,col,face,limit=320)
        line(287,'PRTS   /   EPASS','#6ed9fa')
        if self.error:
            line(340,'ARM application stopped','#ff846b')
            line(379,self.error,'#ff846b','msyh.ttc')
            line(486,'按第 5 键重新进入 FEL','#dbe5ed','msyh.ttc')
        elif self.usb:
            line(342,'USB Download')
            line(377,'Electric Pass / assets','#6ed9fa')
            line(422,'将素材放入上方目录，按电源键重启。','#dbe5ed','msyh.ttc')
        else:
            line(339,'Welcome to Rhodes Island!')
            line(366,'You are in Terminal /dev/tty0.')
            line(393,'Access Level: Operator')
            line(438,'SPI NAND   /   128 MiB')
            if self.sd:line(467,'SD Card Mounted!')
            line(511,'System initializing'+'.'*min(3,int(t)+1),'#8befb9')
            if t>=3:line(543,'Starting Application...')
        return im
