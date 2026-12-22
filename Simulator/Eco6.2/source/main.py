"""Windows desktop simulator for the four-button a2.1 player."""
import ctypes,logging,sys,time,gc
from queue import Empty
import tkinter as tk
from tkinter import messagebox
from PIL import Image, ImageDraw,ImageTk
import panel
from media import Stream,Gallery
from glyphs import label as glyph_label
from terminal import Terminal
from display import Picture
from device import APP,RES
from library import Loader,MTP
from boot import Boot
from board import BoardClock, SubmitMeter, PANEL_HZ, ECO_UI_HZ
from keys import KEYS
from host import Machine
TITLE='电子通行证模拟器 · Eco 6.2 · F1C200S'
PAGES=['主菜单','干员列表','设备信息','全屏播放','扩列图','文件浏览','设备设置','设备提示']
def setdpi():
    try:ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:pass
class Front:
    def __init__(self,root,testing=False,home=APP):
        self.root=root
        self.alive=True
        self.hover=self.down=0
        self.owner=None
        self.previous=None
        self.rendered=None
        self.tkp=None
        self.home=home
        self.sd=(home/MTP/'sd').is_dir()
        self.boot=Boot(self.sd)
        self.terminal=self.boot
        self.loader=None
        self.gallery=None
        self.data=None
        self.consumed=False
        self.screen=self.boot.draw()
        self.scale=1
        self.source=None
        self.picture=Picture()
        self.clock=BoardClock()
        self.fps=SubmitMeter(time.monotonic())
        self.suspended=False
        self.terminal_ui=None
        self.samples=None
        self.testing=testing
        self.fine_timer=False
        try:self.fine_timer=ctypes.windll.winmm.timeBeginPeriod(1)==0
        except Exception:pass
        self.host=None
        self.media=None
        root.title(TITLE)
        root.configure(bg=panel.BG)
        root.iconbitmap(default=str(RES/'device.ico'))
        root.resizable(False,False)
        width,height=root.winfo_screenwidth(),root.winfo_screenheight()
        ratio=min(1,(height-120)/panel.H,(width-20)/panel.W)
        self.scale=max(0.48,ratio)
        w,h=self.dimensions=round(panel.W*self.scale),round(panel.H*self.scale)
        root.geometry(f'{w}x{h}+{max(0,(width-w)//2)}+{max(14,(height-h-50)//2)}')
        self.canvas=cv=tk.Canvas(root,width=w,height=h,bg=panel.BG,highlightthickness=0,bd=0)
        cv.pack()
        self.layer=cv.create_image(0,0,anchor='nw')
        self.draw(self.screen,'启动中',False)
        self.canvas.bind('<Motion>',self.move)
        self.canvas.bind('<Leave>',lambda ev:self.set_hover(0))
        cv.bind('<ButtonPress-1>',self.mousepress)
        root.bind('<ButtonRelease-1>',lambda ev:self.release('mouse'))
        root.bind('<KeyPress>',self.keypress)
        root.bind('<KeyRelease>',lambda ev:self.release(ev.keysym))
        root.bind('<FocusOut>',self.focus_out)
        root.protocol('WM_DELETE_WINDOW',self.quit)
        self.root.report_callback_exception=self.callback_exception
        root.after(30,self.start)
    def callback_exception(self,exc,value,tb):
        logging.error('Host exception',exc_info=(exc,value,tb))
        self.quit()
    def start(self):
        self.root.after(10,self.pulse)
        self.canvas.focus_set()
    def stop_media(self):
        if self.host:
            self.host.stop()
            self.host.join(1)
            self.host=None
        if self.media:self.media.close()
        if self.gallery:self.gallery.close()
        self.media=self.gallery=self.terminal_ui=None
        self.picture=Picture()
        self.source=None
        self.refs=None
        self.data=None
        gc.collect()
    def restart(self):
        self.stop_media()
        self.loader=None
        self.clock=BoardClock()
        self.fps=SubmitMeter(time.monotonic())
        self.boot=Boot(self.sd,self.terminal)
        self.terminal=self.boot
        self.draw(self.boot.draw(),'重启程序',False)
    def startup(self):
        b=self.boot
        if not self.loader and b.elapsed()>=b.scheduled-3:
            self.loader=Loader(self.home,self.sd)
            self.loader.start()
        if self.loader and not self.data:
            try:self.data=self.loader.results.get_nowait()
            except Empty:pass
            if self.data:
                data=self.data
                if not data.items:b.finish('PRTS initialization failed')
                else:
                    self.gallery=Gallery(data.photos)
                    self.terminal_ui=Terminal(data.items)
                    self.media=Stream(data.items)
                    self.host=Machine(data.items,data.photos,not self.testing,self.sd,data.warning,self.home)
                    self.host.start()
        if not b.done and self.host:
            state=self.host.state
            if state.ready:
                self.media.show(time.monotonic(),state,paused=True)
                b.finish(data=self.data)
            elif state.notice:b.finish('ARM initialization failed')
        if b.complete():
            self.host.visible.set()
            self.boot=None
            return False
        view=b.draw()
        if view:self.draw(view,'启动失败' if b.failed else '启动中',False)
        return True
    def move(self,ev):self.set_hover(panel.hit(ev.x/self.scale,ev.y/self.scale) or 0)
    def set_hover(self,k):
        if self.hover!=k:
            self.hover=k
            self.canvas.config(cursor='hand2' if k else '')
            self.redraw()
    def mousepress(self,ev):
        self.canvas.focus_set()
        k=panel.hit(ev.x/self.scale,ev.y/self.scale)
        if k:self.press(k,'mouse')
    def keypress(self,ev):
        if ev.keysym in KEYS and not ev.state&0x2000:
            self.press(KEYS[ev.keysym],ev.keysym)
            return 'break'
    def press(self,k,owner):
        if self.down or k not in (2,3,4,5):return
        if not self.boot and (not self.host or not self.host.state.ready):return
        self.owner=owner
        self.down=k
        self.consumed=bool(self.boot)
        self.redraw()
        if not self.consumed:self.host.edge(k,True)
    def release(self,owner):
        if self.down and self.owner==owner:
            if not self.consumed and self.host:self.host.edge(self.down,False)
            self.owner=None
            self.down=0
            self.consumed=False
            self.redraw()
    def focus_out(self,event):
        # The hidden benchmark holds a synthetic key even if the user changes
        # desktop focus. Mouse and keyboard events still release on focus loss.
        if not self.testing or self.owner not in ('bench','real'):self.release(self.owner)
    def redraw(self):
        if self.previous is not None:self.draw(*self.previous,submit=False)
    def draw(self,screen,label,eco,submit=True):
        self.previous=(screen,label,eco)
        view=self.rendered=panel.frame(screen,label,eco,self.hover,self.down,self.fps.value)
        if self.scale!=1:view=view.resize(self.dimensions,Image.Resampling.BILINEAR)
        if self.tkp is None:
            self.tkp=ImageTk.PhotoImage(view)
            self.canvas.itemconfigure(self.layer,image=self.tkp)
        else:self.tkp.paste(view)
        if submit:self.fps.record(time.monotonic())
    def pulse(self):
        if not self.alive:return
        now=time.monotonic()
        state=self.host.state if self.host else None
        if state and state.restart:
            self.restart()
            self.root.after(20,self.pulse)
            return
        if state and state.off:
            self.quit()
            return
        self.started=now
        if not self.testing and self.root.state()=='iconic':
            if self.media and state and state.ready:self.media.show(now,state,paused=True)
            self.suspended=True
            self.root.after(200,self.pulse)
            return
        if self.suspended:
            self.fps=SubmitMeter(now)
            self.clock=BoardClock()
            self.suspended=False
            self.redraw()
        refresh=self.fps.poll(now)
        if self.boot and self.startup():
            if refresh:self.redraw()
            self.schedule(PANEL_HZ)
            return
        state=self.host.state if self.host else None
        if not state or not state.ready:
            self.root.after(50,self.pulse)
            return
        ui=self.terminal_ui
        covered=state.scene in (2,4,5,6) and not state.calibrate and ui.scene==state.scene and not ui.motion
        video=self.media.show(now,state,paused=covered)
        pic=self.gallery.frame(state.photo,now) if state.scene==4 else None
        label='屏幕校准' if state.calibrate else PAGES[state.scene]
        if self.media.error:label='播放异常'
        if pic is not None:pic=self.picture.detail(pic,state.picture[0])
        screen=ui.composite(video,state,now,pic)
        text=state.notice or self.media.error
        stamp=(screen,state.picture,state.level,label,state.eco,text)
        key=(id(screen),*stamp[1:])
        work=0
        if self.source!=key:
            work=self.clock.charge(ui,video,state)
            self.source=key
            self.refs=stamp
            screen=self.picture.grade(screen,state)
            if text:
                screen=screen.copy()
                d=ImageDraw.Draw(screen)
                y=245 if state.calibrate else 565
                d.rectangle((62,y-19,298,y+19),'#13232d',outline='#62dafa')
                glyph_label(d,180,y,text,15,'white',limit=226,align='c')
            self.screen=screen
            self.draw(screen,label,state.eco)
            if self.samples is not None:self.samples.append((time.perf_counter(),state.scene,ui.motion,state.focus))
        elif refresh:self.redraw()
        rate=PANEL_HZ if not state.eco else ECO_UI_HZ
        if not ui.motion and state.scene in (2,5,6) and not state.calibrate:rate=30
        self.schedule(rate,work)
    def schedule(self,rate,work=0):
        deadline=self.clock.next_time(self.started,rate,work)
        self.root.after(max(1,round(1000*(deadline-time.monotonic()))),self.pulse)
    def quit(self):
        if not self.alive:return
        self.alive=False
        self.stop_media()
        if self.fine_timer:ctypes.windll.winmm.timeEndPeriod(1)
        self.root.destroy()
def launch():
    setdpi()
    try:logging.basicConfig(handlers=[logging.FileHandler(APP/'模拟器日志.txt',encoding='utf-8',delay=True)],level=logging.ERROR)
    except OSError:pass
    root=tk.Tk()
    try:
        if '--self-check' in sys.argv:
            from verify import verify
            root.attributes('-alpha',0)
            out=APP/'自检'
            out.mkdir(exist_ok=True)
            from verify import demo_home
            with demo_home() as home:
                front=Front(root,True,home)
                try:verify(root,front,out)
                finally:front.quit()
            if '--media-check' in sys.argv:
                from verify_media import run_check
                run_check(out)
            if '--terminal-check' in sys.argv:
                from verify_terminal import check
                check(out)
        else:
            front=Front(root)
            root.mainloop()
    except Exception:
        logging.exception('Simulator')
        if '--self-check' in sys.argv:raise SystemExit(1)
        messagebox.showerror(TITLE,'模拟器未能打开，请检查程序文件和素材是否完整。')
if __name__=='__main__':launch()
