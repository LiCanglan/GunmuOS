"""Serialize hardware key edges and LVGL renders off the host event thread."""
from chip import Chip
from dataclasses import dataclass
from queue import Queue, Empty
from threading import Thread,Event
import logging,time,random
from device import *
from display import Calibration
@dataclass(frozen=True)
class State:
    layer: object=None
    y:int=640
    scene:int=3
    index:int=0
    version:int=0
    eco:bool=False
    level:int=4
    flags:int=1
    photo:int=0
    notice:str=''
    off:bool=False
    ready:bool=False
    restart:bool=False
    focus:int=0
    editing:bool=False
    options:tuple=(4,2,0,0)
    choice:int=0
    picture:tuple=(0,0,0)
    calibrate:bool=False
    files:tuple=()
    warning:tuple=()
    sd:bool=False
class Machine(Thread):
    def __init__(self,entries,photos,persist=True,sd=False,warning=0,home=APP,chip=Chip.F1C200S):
        self.chip=chip
        super().__init__(name='ARM926',daemon=True)
        self.entries=entries
        self.photos=photos
        self.jobs=Queue()
        self.halt=Event()
        self.state=State()
        self.persist=persist
        self.version=0
        self.sd=sd
        self.warning=warning
        self.visible=Event()
        self.prefs=readprefs() if persist else None
        self.last_notice=0
        self.settings=Calibration(home/'Electric Pass'/'app'/'display.json')
        self.blocked=None
        self.files=()
        self.warn_text=()
        self.options=(4,2,0,0)
        self.ui_focus=0
        self.editing=False
        self.choice=0
    def edge(self,k,down):
        if self.jobs.qsize()<24 or not down:self.jobs.put((k,int(down)))
    def stop(self):
        self.halt.set()
        self.jobs.put(None)
    def boot(self):
        self.d=d=Device(self.entries,self.photos,self.prefs,self.sd,self.chip)
        # The desktop compositor owns pixels. LVGL still handles input,
        # focus, settings, and screen transitions, without an unused redraw.
        d.external_icons=True
        d.w(0x43014,BX)
        d.m.ctl_flush_tb()
        self.version+=1
        self.settings.leave()
        self.blocked=None
        self.held=None
        self.next_hold=0
        self.draw_until=0
        self.last=time.monotonic()
        self.chosen=self.last
        self.layer=None
        self.last_poll=0
        self.details()
        self.publish()
    def details(self):
        d=self.d
        scene=d.scene
        self.options=tuple(d.u(CFG+off) for off in (12,16,20,24))
        self.editing=False
        if scene==1:
            self.ui_focus=min(len(self.entries),d.u(G+64))
        elif scene in (0,2,6):
            ptr=d.focus()
            self.editing=bool(d.run(0x32140,d.grp))
            offsets={0:(32,36,40,44,48,52,56,60),2:(124,128),6:(172,176,180,184,188,192,-1,-1,196)}
            self.ui_focus=next((j for j,a in enumerate(offsets[scene]) if a>=0 and d.u(OBJ+a)==ptr),7 if scene==6 else 0)
            if scene==6:
                if self.ui_focus in (3,4,5):
                    self.choice=d.run(0x73ac4,ptr)
                if self.settings.anchor is not None:self.ui_focus=6
                if self.settings.page:
                    self.ui_focus=self.settings.row
                    self.editing=self.settings.editing
        elif scene==5:
            exp=d.u(0x24b5cc)
            tab=d.run(0x60a7c,exp)
            self.editing=bool(d.run(0x32140,d.grp))
            count=d.run(0x89f7c,tab)
            sel=d.u(tab+0x44)
            self.ui_focus=sel if sel<count else -1
            begin=max(sel,0)//9*9 if sel<count else 0
            path=d.string(d.run(0x60a08,exp)).decode('utf8','replace')
            cells=tuple(d.string(d.run(0x89e84,tab,i,0)).decode('utf8','replace') for i in range(begin,min(begin+9,count)))
            self.files=(path,begin,count,cells)
        elif scene==7:
            self.warn_text=tuple(d.string(d.run(addr)).decode('utf8','replace') for addr in (0x1d490,0x1d53c))
        if scene!=6:self.settings.leave()
    def publish(self):
        d=self.d
        self.state=State(self.layer,d.pos,d.scene,d.index,self.version,d.eco,d.levels[-1] if d.levels else 4,
                  d.u(CFG+28)&255,d.u(DIMG+4),d.notice or '',False,True,False,self.ui_focus,self.editing,
                  self.options,self.choice,self.settings.current,self.settings.page,self.files,self.warn_text,self.sd)
    def step(self,edge):
        d=self.d
        prev=d.scene
        if self.warning and self.visible.is_set() and self.warning_at<=time.monotonic() and prev==3:
            d.w(0x24b680,pack(self.warning))
            d.run(0x1cc90,7)
            self.warning=0
        old=d.selection
        now=time.monotonic()
        ms=max(1,min(2000,int((now-self.last)*1000)))
        self.last=now
        if edge is not None:
            k,down=edge
            if down:
                if self.held==k:return
                if self.held:d.tick(1,(self.held,0))
                self.held=k
                self.next_hold=now+0.48
                d.notice=None
            else:
                if self.held!=k:return
                self.held=None
        elif self.held in (2,3) and now>=self.next_hold:
            if self.blocked!=self.held:d.tick(ms,(self.held,0))
            edge=(self.held,1)
            ms=1
            self.next_hold=now+0.14
        real=edge
        if edge:
            k,down=edge
            if down and prev==6 and self.settings.route(d,k,self.ui_focus,self.editing):
                self.blocked=k
                real=None
            elif not down and self.blocked==k:
                self.blocked=None
                real=None
            elif down:self.blocked=None
        d.tick(ms,real,held=(edge is None and self.held==4 and self.blocked is None))
        if d.saved!=self.prefs:
            self.prefs=d.saved
            if self.persist:saveprefs(self.prefs)
        if not d.u(0x24b4ac):
            if d.u(0x24b58c)==1:
                self.d=None
                self.state=State(restart=True)
                self.halt.set()
            else:self.state=State(off=True);self.halt.set()
            return
        if d.selection!=old:
            self.version+=1
            self.chosen=now
        if d.scene==3 and not d.moving:
            span=(60,300,600,1800)[min(3,d.u(CFG+16))]
            mode=d.u(CFG+20)
            if mode in (0,1) and len(self.entries)>1 and now-self.chosen>span:
                idx=(d.index+(1 if mode==0 else random.randrange(1,len(self.entries))))%len(self.entries)
                d.index=idx
                d.w(P+0x3a00c,pack(idx))
                self.version+=1
                self.chosen=now
        if edge or prev!=d.scene:
            self.draw_until=now+0.24
            if d.notice:self.last_notice=now
        if d.notice and now-self.last_notice>1.4:d.notice=None
        if edge or prev!=d.scene:
            self.details()
        if d.scene==4 and not self.photos:self.layer=None
        if prev!=d.scene:self.last=time.monotonic()
        self.publish()
    def run(self):
        try:
            self.boot()
            while not self.halt.is_set() and not self.visible.wait(.1):pass
            self.last=self.chosen=time.monotonic()
            self.warning_at=self.last+3
            while not self.halt.is_set():
                delay=0.016 if self.d.moving else (0.035 if time.monotonic()<self.draw_until or self.held else 0.12)
                try:edge=self.jobs.get(timeout=delay)
                except Empty:edge=None
                if self.halt.is_set():break
                try:self.step(edge)
                except Exception:
                    logging.exception('Firmware event')
                    self.d=None
                    self.boot()
                    self.d.notice='模拟器已恢复'
                    self.last_notice=time.monotonic()
                    self.publish()
        except Exception as exc:
            logging.exception('Simulator startup')
            self.state=State(notice=str(exc)[:17] if isinstance(exc,ValueError) else '程序加载失败')
