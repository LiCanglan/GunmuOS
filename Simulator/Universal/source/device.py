"""Live front panel of the a2.1 Eco 5 player."""
from chip import Chip
from sim import Sim, FB, TICK, OBJ, CFG, BX, R, pack, UC_HOOK_CODE
import sys, struct, json, time, os
from pathlib import Path
from PIL import Image, ImageOps
APP=Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).parent
RES=Path(__file__).parent
P=0x25edc0
G=0x298f5c
DIMG=0x24b708
SAVED=APP/'Electric Pass'/'app'/'epass_cfg.bin'
def asset(folder,name):
    if not isinstance(name,str) or not name:return None
    try:
        if Path(name).drive or name.startswith(('/','\\')):return
        p=(folder/name).resolve()
        if p.is_relative_to(folder.resolve()) and p.is_file():return p
    except (ValueError,OSError,RuntimeError):pass
VIDEO_TYPES={'.mp4','.mov','.mkv','.avi','.webm','.m4v','.ts','.m2ts','.flv','.mpg','.mpeg','.wmv','.3gp'}
def catalog(root=APP,subdir='素材',issues=None):
    entries=[]
    for f in sorted((root/subdir).glob('*/epconfig.json')):
        try:
            if f.stat().st_size>256000 or not f.resolve().is_relative_to((root/subdir).resolve()):
                raise ValueError
            e=json.loads(f.read_text(encoding='utf-8-sig'))
            folder=f.parent
            video=asset(folder,e['loop']['file'])
            if not video or video.suffix.lower() not in VIDEO_TYPES:raise ValueError
            e['video']=video
            intro=e.get('intro') or {}
            e['start']=asset(folder,intro.get('file')) if intro.get('enabled') else None
            if e['start'] and e['start'].suffix.lower() not in VIDEO_TYPES:e['start']=None
            e.pop('thumb',None)
            e.pop('raw',None)
            e['folder']=folder
            e['name']=str(e.get('name') or folder.name)
            e['description']=str(e.get('description',''))
            entries.append(e)
        except (AttributeError,KeyError,ValueError,OSError,TypeError,RecursionError,RuntimeError):
            if issues is not None:issues.append(f'{f.parent.name}  素材配置或视频路径无效')
    return entries
def clipped(text,n):
    return text.encode()[:n-1].decode('utf-8','ignore').encode()+b'\0'
def images(root=APP):
    return sorted(p for p in (root/'dispimg').glob('*') if p.is_file() and p.suffix.lower() in ('.jpg','.jpeg','.png','.bmp','.gif'))[:128]
def readprefs():
    try:
        b=(SAVED if SAVED.exists() else APP/'模拟器设置.bin').read_bytes()
        if len(b)==32 and b[:12]==bytes.fromhex('464e4f435341504502000000') and 1<=int.from_bytes(b[12:16],'little')<=9 and b[16]<5 and b[20]<3:return b
    except OSError:pass
def saveprefs(b):
    try:
        tmp=SAVED.with_suffix('.tmp')
        tmp.write_bytes(b)
        tmp.replace(SAVED)
    except OSError:pass
class Device(Sim):
    def __init__(self,entries,photos=(),prefs=None,sd=False,chip=Chip.F1C200S):
        super().__init__((RES/'eco.elf').read_bytes(),prefs,chip)
        self.sd=sd
        self.w(0x24b590,bytes([sd]))
        self.entries=entries
        self.photos=photos
        self.pos=640
        self.index=0
        self.selection=0
        self.stats=0
        self.notice=None
        self.dirs={}
        self.icon_cache={}
        self.external_icons=False
        # Run LVGL's own software rendering synchronously inside the emulator.
        for pc,s in [(0x8f858,'200084e28bffffeb000000ea'),(0x8f714,'f081bde8'),(0x8f744,'f2ffffea')]:
            self.w(pc,bytes.fromhex(s))
        self.w(0x5f80c,BX)
        # A second confirm can reach the LVGL browser before a row
        # has been selected. Ignore a null cell, preserving valid paths.
        self.w(0x603a8,bytes.fromhex('a434ffea'))
        self.w(0x2d640,bytes.fromhex('000050e384cb000a00109fe556cb00ea402e1d00'))
        # A private virtual filesystem. No host shell, flash or drivers.
        for pc in (0x2c7d8,0x14050,0x5ac6c,0x5a47c,0x5a4e0,0x1c928,0x1e48c):
            self.w(pc,BX)
            self.m.hook_add(UC_HOOK_CODE,self.port,begin=pc,end=pc)
        self.m.hook_add(UC_HOOK_CODE,self.image_src,begin=0x75e90,end=0x75e90)
        self.screen()
        r=self.run
        r(0x44184,self.disp,0x44a44)
        for a in [0x19fd4,0x1ace8,0x1af50,0x1b8f8]:r(a)
        self.w(0x24f790,pack(1)+(f'电子通行证播放程序\n版本号  a2.1_d8b0d53\n校验码  668DB5CC\n\nEco 5    {chip.name}\nARM926    360 x 640\n\n当前为电脑模拟环境\n存储容量和亮度为模拟值').encode()+b'\0')
        r(0x1a82c)
        r(0x1bc88)
        self.w(P+0x3a008,pack(len(entries),0))
        for i,e in enumerate(entries):
            a=P+8+i*0x740
            self.w(a,pack(i))
            self.w(a+4,clipped(e['name'],40))
            self.w(a+60,clipped(e['description'],256))
            self.w(a+0x13c,b'icon\0')
        r(0x1e798,P)
        self.w(DIMG,pack(len(photos),0))
        for i,p in enumerate(photos):
            self.w(DIMG+8+129*i,clipped('A:/root/dispimg/'+p.name,128))
        if photos:
            # The host gallery compositor supports animated GIFs, too.
            self.w(0x1dc18,BX)
        r(0x1b210)
        r(0x1cac8)
        self.w(0x25eca4,pack(0x25e700))
        self.w(0x24b4ac,pack(1))
        r(0x1cc1c,3)
        self.tick(0)
        # A Linux CPU/FPS counter would show zero in the host simulator.
        self.w(0x2d590,BX)
        if not photos:
            self.w(0x2286db,b'\0')
            self.w(0x1deb0,bytes.fromhex('0030a0e3'))
            text='暂无扩列图\n\n请将图片放入 app/dispimg\n然后重启程序。'.encode()+b'\0'
            p=self.alloc(len(text))
            self.w(p,text)
            r(0x78064,self.u(OBJ+0x98),p)
        self.m.ctl_flush_tb()
    def port(self,m,pc,size,user):
        a,b,c=[m.reg_read(x) for x in R[:3]]
        ret=0
        if pc==0x2c7d8:
            if a==0x25e700+2*0x148+0x20 and self.u(b+4)==2:
                self.pos=min(640,self.u(b+8)>>16)
            self.release(b)
        elif pc==0x14050:
            if b<len(self.entries):
                self.index=b
                self.selection+=1
                self.w(P+0x3a00c,pack(b))
        elif pc==0x5ac6c:
            v=self.string(b).decode('utf-8','replace').replace('A:','').rstrip('/')
            if v=='':lst=['/root','/assets']+(['/sd'] if self.sd else [])
            elif v=='/root':lst=['/dispimg','/res','asset.log','epass_cfg.bin','epass_drm_app']
            elif v=='/root/dispimg':lst=[p.name for p in self.photos]
            elif v=='/root/res':lst=['/fallback']
            elif v=='/root/res/fallback':lst=sorted(p.name for p in (RES/'rom'/'fallback').glob('*'))
            elif v=='/sd' and self.sd:lst=['/assets']
            elif v in ('/assets','/sd/assets'):
                lst=['/'+e['folder'].name for e in self.entries if e.get('mount')==v+'/']
            elif any(x.get('mount','')+x['folder'].name==v for x in self.entries):
                folder=next(x['folder'] for x in self.entries if x.get('mount','')+x['folder'].name==v)
                lst=sorted(p.name for p in folder.glob('*') if p.is_file())[:128]
            else:lst=[]; ret=3
            self.dirs[a]=iter(lst)
        elif pc==0x5a47c:
            item=next(self.dirs.get(a,iter(())),'')
            self.w(b,clipped(item,c))
        elif pc==0x5a4e0:self.dirs.pop(a,None)
        elif pc==0x1e48c:self.notice='模拟器不执行格式化'
        elif pc==0x1c928:
            self.notice='文件仅供浏览'
        m.reg_write(R[0],ret)
    def image_src(self,m,pc,size,user):
        ptr=m.reg_read(R[1])
        if not P+8<=ptr<P+0x3a008:return
        if self.external_icons:
            m.reg_write(R[1],0x24a234)
            return
        i=(ptr-P-8)//0x740
        if i not in self.icon_cache:
            e=self.entries[i]
            val=0x24a234
            try:
                im=None
                f=asset(e['folder'],e.get('icon'))
                if f:
                    with Image.open(f) as src:
                        im=ImageOps.fit(src.convert('RGB'),(64,64),method=Image.Resampling.LANCZOS)
                if im is not None:
                    px=bytearray()
                    for rr,gg,bb in im.get_flattened_data():
                        px.extend(struct.pack('<H',((rr>>3)<<11)|((gg>>2)<<5)|(bb>>3)))
                    val=self.alloc(28+len(px))
                    self.w(val,pack(0x1219,64*65537,128,len(px),val+28,0,0)+bytes(px))
            except (ValueError,OSError,Image.DecompressionBombError):pass
            self.icon_cache[i]=val
        m.reg_write(R[1],self.icon_cache[i])
    @property
    def scene(self):return self.u(0x24b5d0)
    @property
    def moving(self):return self.u(CFG+84)>>16!=0
    @property
    def eco(self):return self.u(CFG+28)>>16==0xec00
    def tick(self,ms,key=None,held=False):
        self.w(TICK,pack(self.u(TICK)+ms))
        if key:
            k,state=key
            self.event=struct.pack('<IIHHI',0,0,1,k,state)
        if key or held:
            self.run(0x4ffa0,self.input)
            assert self.event is None
        self.run(0x16b00,33000)
    def paint(self):
        if self.scene!=3:
            self.run(0x1c914)
            self.run(0x55f98)
            self.run(0x43914,self.disp)
        return Image.frombytes('RGB',(360,640),bytes(self.read(FB,360*640*2)),'raw','BGR;16')
    def tap(self,k):
        self.tick(40,(k,1))
        self.tick(40,(k,0))
        self.tick(260)
        return self.scene
