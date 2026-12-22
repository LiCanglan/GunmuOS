"""Local media side of the simulator. No device I/O."""
import logging,os
from PIL import Image,ImageFont,ImageOps,ImageColor
from device import asset
from overlay import Overlay
from display import Picture
from board import decode_period,video_period
from pathlib import Path
import av
SIZE=(360,640)
FONTS=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
def font(name,px):
    try:return ImageFont.truetype(str(FONTS/name),px)
    except OSError:return ImageFont.truetype('arial.ttf',px)
def fit(img):
    if img.size==(384,640):return img.crop((0,0,360,640))
    if img.size==SIZE:return img
    return ImageOps.pad(img,SIZE,method=Image.Resampling.BILINEAR,color='#0b1015')
def open_image(folder,name,bounds):
    f=asset(folder,name)
    if f:
        try:
            with Image.open(f) as im:
                im.thumbnail(bounds,Image.Resampling.LANCZOS)
                return im.convert('RGBA')
        except (OSError,ValueError,Image.DecompressionBombError):pass
def frame_image(frame):
    # Downscale large clips directly in the decoder's conversion pass.
    turn=frame.rotation%360
    w,h=frame.width,frame.height
    if (w,h)!=(384,640):
        box=SIZE[::-1] if turn in (90,270) else SIZE
        ratio=min(1,box[0]/w,box[1]/h)
        w,h=max(1,round(w*ratio)),max(1,round(h*ratio))
    im=frame.to_image(width=w,height=h)
    if turn:im=im.rotate(turn,expand=True)
    return fit(im)
def shared_video(path):
    # Let Explorer rename or remove an active clip while we keep reading
    # its existing handle. No write or delete access is requested by us.
    if os.name!='nt':return open(path,'rb')
    import ctypes,msvcrt
    from ctypes import wintypes as w
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    create=kernel.CreateFileW
    create.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,w.LPVOID,w.DWORD,w.DWORD,w.HANDLE]
    create.restype=w.HANDLE
    handle=create(str(path),0x80000000,7,None,3,0x80,None)
    if handle==w.HANDLE(-1).value:raise ctypes.WinError(ctypes.get_last_error())
    try:fd=msvcrt.open_osfhandle(handle,os.O_RDONLY|os.O_BINARY)
    except Exception:
        kernel.CloseHandle(w.HANDLE(handle))
        raise
    return os.fdopen(fd,'rb')
class Clip:
    def __init__(self,path):
        self.stream=shared_video(path)
        self.f=None
        try:
            self.f=av.open(self.stream,options={'protocol_whitelist':'file','threads':'2'})
            v=next(s for s in self.f.streams.video if not (s.disposition & av.stream.Disposition.attached_pic))
            v.thread_count=2
            self.it=iter(self.f.decode(v))
            self.rate=min(max(float(v.average_rate or 30),1.0),120)
            self.current=next(self.it)
            self.decode=decode_period(self.current.width,self.current.height)
            self.first=self.current.time or 0
            self.next_at=0
            self.prev=-1
            self.finished=False
            self.image=None
            self.frame(0)
        except Exception:
            self.close()
            raise
    def frame(self,t):
        if self.finished:return self.image
        # Advance through reference pictures even when Eco skips an update.
        if t>=self.next_at:
            for _ in range(18):
                if t<self.next_at:break
                frame=self.current
                try:
                    self.current=next(self.it)
                    stamp=self.current.time
                    self.next_at=max(self.next_at+0.001,stamp-self.first) if stamp is not None else self.next_at+1/self.rate
                except StopIteration:
                    self.finished=True
                    break
            self.image=frame_image(frame)
        return self.image
    def close(self):
        try:
            if self.f:self.f.close()
        finally:self.stream.close()
class Player:
    def __init__(self,entries):
        self.entries=entries
        self.video=None
        self.fade=None
        self.sheet=None
        self.number=0
        self.version=-1
        self.start=0
        self.renderer=None
        self.info_start=None
        self.info_ready=False
        self.last=Image.new('RGB',SIZE,'#101318')
        self.mode='loop'
        self.next_paint=0
        self.error=''
        self.auto=False
    def load(self,e,intro,transition,now,flags):
        self.error=''
        self.fade=None
        self.next_paint=0
        try:
            vid=Clip(e['start'] if intro else e['video'])
        except Exception:
            if intro:return self.load(e,False,transition,now,flags)
            self.error='素材无法播放'
            return
        old=self.video
        if old:old.close()
        self.video=vid
        self.mode='intro' if intro else 'loop'
        self.start=now
        # Decoding may reopen the loop many times. Only a new operator or
        # the intro-to-loop transition starts the information layer.
        if transition:
            self.info_start=None
            self.info_ready=False
            spec=e.get('opinfo')
            if not intro and spec and int.from_bytes(spec[:4],'little') in (0,1):
                self.info_start=now+int.from_bytes(spec[4:8],'little')/1e6
        if transition and old:
            cfg=e.get(transition) or {}
            options=cfg.get('options') or {}
            length=max(0,min(2,float(options.get('duration',200000))/1e6))
            if length and cfg.get('type') not in (None,'none'):
                try:bg=ImageColor.getrgb(options.get('background_color','#000000'))
                except ValueError:bg=(0,0,0)
                sheet=Image.new('RGB',SIZE,bg)
                mark=open_image(e['folder'],options.get('image'),SIZE)
                if mark:sheet.paste(mark,((360-mark.width)//2,(640-mark.height)//2),mark)
                self.fade=(now,length,self.last,vid.image,sheet,cfg.get('type','fade'))
                self.start+=length*3
                if self.info_start is not None:self.info_start+=length*3
    def close(self):
        if self.video:self.video.close()
        self.video=None
        self.renderer=None
    def resume(self,dt):
        self.start+=dt
        self.next_paint+=dt
        if self.info_start is not None:self.info_start+=dt
        if self.fade:self.fade=(self.fade[0]+dt,*self.fade[1:])
    def show(self,now,state):
        e=self.entries[state.index]
        if state.version!=self.version:
            self.version=state.version
            self.number=state.index
            self.auto=False
            self.chosen=now
            intro=bool(e.get('start') and not state.flags&2)
            self.load(e,intro,'transition_in',now,state.flags)
        if self.error:return self.last
        if now<self.next_paint:return self.last
        if self.fade:
            begin,d,old,new,sheet,style=self.fade
            u=(now-begin)/d
            if u<3:
                self.next_paint=now+(0.060 if state.eco else 0.015)
                bg=old if u<1 else new
                v=max(0,min(1,u,3-u))
                v=v*v*(3-2*v)
                if style=='move':
                    img=bg.copy()
                    img.paste(sheet,(round(360*(1-v)*(1 if u<1 else -1)),0))
                elif style=='swipe':
                    img=bg.copy()
                    x=round(360*v)
                    x0,x1=(0,x) if u<1 else (360-x,360)
                    img.paste(sheet.crop((x0,0,x1,640)),(x0,0))
                elif v==1:img=sheet
                else:img=Image.blend(bg,sheet,v)
                self.last=img
                return img
            self.fade=None
        elapsed=max(0,now-self.start)
        duration=float((e.get('intro') or {}).get('duration',0))/1e6
        if self.video.finished or (self.mode=='intro' and duration and elapsed>=duration):
            transition='transition_loop' if self.mode=='intro' else None
            self.load(e,False,transition,now,state.flags)
            if self.fade or self.error:return self.last
            elapsed=0
        img=self.video.frame(elapsed)
        self.next_paint=now+0.060 if state.eco else self.start+self.video.next_at
        if self.info_start is not None and now>=self.info_start and not (state.flags&4):
            try:
                if not self.info_ready:
                    if self.renderer is None:self.renderer=Overlay()
                    self.renderer.begin(e)
                    self.info_ready=True
                age=now-self.info_start
                img=self.renderer.composite(img,age)
                if self.renderer.kind==1 or age*50<len(self.renderer.motion):
                    self.next_paint=min(self.next_paint,now+(.060 if state.eco else .020))
            except Exception:
                logging.exception('Operator info overlay')
                self.info_start=None
                self.info_ready=False
                self.renderer=None
        self.last=img
        return img
class Gallery:
    def __init__(self,photos):
        self.photos=photos
        self.source=self.image=None
        self.index=-1
        self.due=0
    def close(self):
        if self.source:self.source.close()
        self.source=None
    def frame(self,i,now):
        if not self.photos:return
        try:
            if i!=self.index:
                if self.source:self.source.close()
                self.source=None
                self.index=i
                self.image=None
                self.due=0
                self.source=Image.open(self.photos[i])
            if self.source and now>=self.due:
                if self.image and getattr(self.source,'is_animated',False):
                    try:self.source.seek(self.source.tell()+1)
                    except EOFError:self.source.seek(0)
                self.image=fit(self.source.convert('RGB'))
                self.due=now+max(0.035,self.source.info.get('duration',100)/1000) if getattr(self.source,'is_animated',False) else float('inf')
        except Exception:self.due=float('inf')
        return self.image


# Only the media owner touches AV containers and the animated ARM overlay.
# The window pulls one completed frame. Late frames cannot queue up.
from threading import Thread,Condition
import time
class Stream(Thread):
    def __init__(self,entries):
        super().__init__(daemon=True,name='EPASS video')
        self.player=Player(entries)
        self.filters=Picture()
        self.paused=False
        self.last=self.player.last
        self.lock=Condition()
        self.state=None
        self.stop_request=False
        self.revision=None
        self.next_due=0
        self.start()
    @property
    def error(self):return self.player.error
    @property
    def number(self):return self.player.number
    def show(self,now,state,paused=False):
        revision=(state.version,state.eco,state.flags,state.picture,paused)
        if revision!=self.revision:
            with self.lock:
                self.state=state
                self.revision=revision
                self.paused=paused
                self.next_due=0
                self.lock.notify()
        return self.last
    def close(self):
        with self.lock:
            self.stop_request=True
            self.lock.notify_all()
        self.join(1.5)
    def run(self):
        p=self.player
        sleep_start=None
        try:
            while True:
                with self.lock:
                    if self.stop_request:return
                    if self.state is None or (self.paused and sleep_start is not None):
                        self.lock.wait()
                        continue
                    delay=self.next_due-time.monotonic()
                    if delay>0:
                        self.lock.wait(delay)
                        continue
                    state,hidden=self.state,self.paused
                now=time.monotonic()
                if sleep_start is not None:
                    p.resume(now-sleep_start)
                    sleep_start=None
                # On startup prepare the first frame behind the boot screen.
                # Covered and minimized windows keep no active decode timer.
                if hidden:
                    sleep_start=now
                    if p.version==state.version:continue
                try:
                    frame=self.filters.detail(p.show(now,state),state.picture[0])
                except Exception:
                    logging.exception('Video')
                    p.error='视频读取失败'
                    frame=p.last
                with self.lock:
                    if state is not self.state:continue
                    self.last=frame
                    cadence=video_period(state.eco,state.picture,p.video.decode if p.video else 0)
                    if self.next_due<now-cadence:self.next_due=now
                    self.next_due=max(self.next_due+cadence,p.next_paint)
                    if p.error:self.next_due=now+.25
        finally:p.close()

