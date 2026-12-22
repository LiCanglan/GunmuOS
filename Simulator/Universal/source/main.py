"""Windows desktop simulator for the four-button a2.1 player."""
import ctypes,logging,sys,time,gc
from queue import Empty
import tkinter as tk
from tkinter import messagebox
from PIL import Image, ImageDraw,ImageTk
import panel
from chip import Chip
from media import Stream,Gallery
from glyphs import label as glyph_label
from terminal import Terminal
from display import Picture
from device import APP,RES
from library import Loader,MTP
from mtp import MediaSession
from epm_usb import WebSession
from boot import Boot
from board import BoardClock, SubmitMeter, PANEL_HZ, ECO_UI_HZ
from keys import KEYS
from host import Machine
from linux_ui import Screen as LinuxScreen
from legacy14 import Machine14, Boot14
from fel_screen import Session,available,draw_screen,open_flasher
TITLE='电子通行证模拟器'
PAGES=['主菜单','干员列表','设备信息','全屏播放','扩列图','文件浏览','设备设置','设备提示']
def setdpi():
    try:ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:pass
class Front:
    def __init__(self,root,testing=False,home=APP,fel=False):
        self.root=root
        self.alive=True
        self.powered_off=False
        self.usb=None
        self.mtp=self.web=None
        self.mtp_error=None
        # None retains automatic connection on initial FEL entry; an
        # explicit unplug persists across guest boots until the next plug.
        self.cable=None
        self.usb_badge=None
        self.usb_last=None
        self.pending=None
        self.flasher=None
        self.tool='V3'
        self.fel_hold=None
        self.fel_boot=fel
        self.hover=self.down=0
        self.owner=None
        self.previous=None
        self.rendered=None
        self.tkp=None
        self.home=home
        self.chip=Chip.load(home)
        self.chip_menu=None
        self.sd=(home/MTP/'sd').is_dir()
        self.legacy=None
        self.linux=None if fel else LinuxScreen(home,self.chip)
        if self.linux and not self.linux.layout:self.linux=None
        self.boot=self.linux or Boot(self.sd,chip=self.chip)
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
        root.title(self.linux.title() if self.linux else self.caption())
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
        if self.fel_boot:self.enter_fel()
        else:self.draw(self.screen,'启动中',False)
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
    def caption(self,mode='USB'):
        return f'{TITLE} · {self.chip.name} · {self.chip.value} MiB · {mode}'

    def chip_lock(self):
        if self.usb or self.pending:return '退出 FEL 后切换'
        if self.media_busy():return '文件传输完再切换'
        return ''

    def select_chip(self,chip):
        if not self.alive or self.chip_lock() or self.chip is chip:return
        try:chip.save(self.home)
        except OSError as ex:
            messagebox.showerror('主控设置',f'无法保存主控选择。{ex}',parent=self.root)
            return
        self.chip=chip
        if self.web:self.web.set_chip(chip)
        self.hover=0
        self.canvas.config(cursor='')
        if self.powered_off:
            self.root.title(self.caption('关机'))
            self.redraw()
        else:
            # Retire the old CPU/journal before starting a new RAM map.
            # The existing pulse loop continues. No extra timers or USB resets.
            self.terminal=None
            self.restart()

    def build_chip_menu(self):
        if self.chip_menu:self.chip_menu.destroy()
        menu=self.chip_menu=tk.Menu(self.root,tearoff=0)
        self.chip_var=tk.StringVar(master=self.root,value=self.chip.name)
        lock=self.chip_lock()
        menu.add_command(label=lock or ('下次开机生效' if self.powered_off else '切换主控后重启模拟器'),state='disabled')
        menu.add_separator()
        for chip in Chip:
            menu.add_radiobutton(label=chip.label,value=chip.name,variable=self.chip_var,
                  state='disabled' if lock else 'normal',command=lambda c=chip:self.select_chip(c))
        return menu

    def choose_chip(self):
        if self.down or not self.alive:return
        menu=self.build_chip_menu()
        x=self.canvas.winfo_rootx()+round(panel.CHIP_X*self.scale)
        y=self.canvas.winfo_rooty()+round((panel.CHIP_Y+panel.CHIP_H+1)*self.scale)
        try:menu.tk_popup(x,y)
        finally:
            if self.alive:
                menu.grab_release()
                self.canvas.focus_set()

    def stop_media(self):
        if self.linux:
            self.linux.close()
            self.linux=None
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
    def power_off(self):
        self.drop_media_usb()
        self.fel_hold=None
        self.stop_media()
        self.loader=self.boot=self.terminal=self.legacy=None
        self.powered_off=True
        self.screen=draw_screen()
        self.draw(self.screen,'',False,submit=False)
        self.root.title(self.caption('关机'))

    def power_key(self):
        if self.pending or self.media_busy():return
        if self.usb:
            s=self.usb
            if s.done or s.error or not s.fel or not (s.fel.ddr or s.fel.flash.dirty):
                s.cancel.set()
                self.pending='return'
            elif s.status=='回读校验':
                self.choice='return'
            elif (token:=s.pending_write()):
                self.choice='return'
                s.manual=token
            # Ignore the power switch during active writes.
        elif self.powered_off or (self.legacy and self.boot and self.boot.usb):
            self.restart()
        else:self.power_off()

    def restart(self):
        self.powered_off=False
        self.fel_hold=None
        self.stop_media()
        self.loader=None
        self.clock=BoardClock()
        self.fps=SubmitMeter(time.monotonic())
        self.legacy=None
        self.linux=LinuxScreen(self.home,self.chip)
        if not self.linux.layout:self.linux=None
        self.sd=(self.home/MTP/'sd').is_dir()
        self.root.title(self.linux.title() if self.linux else self.caption())
        self.boot=self.linux or Boot(self.sd,self.terminal if isinstance(self.terminal,Boot) else None,self.chip)
        self.terminal=self.boot
        self.draw(self.boot.draw(),'重启程序',False)
    def legacy_tick(self,now):
        if self.host is None:
            self.host=Machine14(self.legacy,self.home,self.sd,self.chip)
            self.host.start()
        h=self.host
        if h.failed or h.loader_usb:
            if not self.boot:
                self.boot=Boot14(self.legacy,self.sd)
                if self.media:self.media.close()
                self.media=None
            self.boot.error=h.failed
            self.boot.usb=h.loader_usb
            view=self.boot.draw()
            if view:self.draw(view,'启动失败' if h.failed else '素材传输',False)
            self.root.after(80,self.pulse)
            return
        state=h.state
        if self.boot:
            if now-self.boot.started<3.25 or not state.ready:
                view=self.boot.draw()
                if view:self.draw(view,'启动播放器',False)
                self.root.after(40,self.pulse)
                return
            self.media=Stream(h.entries,self.chip)
            h.visible.set()
            self.boot=None
            self.fps=SubmitMeter(now)
        refresh=self.fps.poll(now)
        frame=self.media.show(now,state)
        stamp=(frame,state.layer,state.level,state.scene)
        key=(id(frame),id(state.layer),state.level,state.scene)
        if key!=self.source:
            self.source=key
            self.refs=stamp
            screen=frame
            if state.layer:
                screen=frame.copy()
                screen.paste(state.layer,(0,0),state.layer)
            self.screen=self.picture.grade(screen,state)
            self.draw(self.screen,'ARM  /  NAND',False)
        elif refresh:self.redraw()
        self.schedule(PANEL_HZ)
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
                    self.terminal_ui=Terminal(data.items,self.chip)
                    self.media=Stream(data.items,self.chip)
                    self.host=Machine(data.items,data.photos,not self.testing,self.sd,data.warning,self.home,self.chip)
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
    def enter_fel(self):
        if self.usb and self.usb.is_alive():return
        if self.media_busy():
            self.fel_hold=None
            return
        self.drop_media_usb()
        self.powered_off=False
        self.fel_hold=None
        self.stop_media()
        self.loader=None
        self.boot=None
        self.terminal=None
        self.legacy=None
        self.suspended=False
        self.root.title(self.caption('USB   /   FEL'))
        if self.cable is None:self.cable=True
        self.open_usb()

    def open_usb(self):
        # FEL mode and an attached USB cable are independent. An unstarted
        # session has no NAND handle, transport or Windows USB device.
        self.usb_last=None
        self.choice=None
        self.usb=Session(self.home/'VirtualFlash',self.chip)
        self.screen=draw_screen()
        self.draw(self.screen,'',False,submit=False)
        if self.cable:self.usb.start()

    def media_busy(self):
        return (self.mtp and self.mtp.busy) or (self.web and self.web.busy)

    def drop_media_usb(self):
        sessions=(self.mtp,self.web)
        self.mtp=self.web=None
        for session in sessions:
            if session:session.cancel.set()
        for session in sessions:
            if session:session.join(2)
        self.mtp_error=None

    def mtp_tick(self):
        if not self.cable or self.powered_off or self.usb:return
        if self.mtp is None:
            self.mtp=MediaSession(self.home)
            self.web=WebSession(self.home,self.chip)
            self.web.start()
            self.mtp.start()
        if self.usb_badge!=self.usb_display():self.redraw()
        err='\n'.join(label+'  '+s.error for label,s in (('MTP',self.mtp),('WebUSB',self.web)) if s.error)
        if err and self.mtp_error!=err:
            self.mtp_error=err
            if not self.testing:messagebox.showerror('EPASS 文件传输',err,parent=self.root)
            return
        dev=self.web.device
        if dev:
            guest=self.linux.system if self.linux else None
            if guest and guest.kernel_name:dev.media.kernel=guest.kernel_name
            if guest and guest.video is not None:
                dev.media.app_bridge=bool(getattr(guest.video,'card',None))
            elif not guest or guest.mounted:
                dev.media.app_bridge=False
            # The Eco launcher imports its card once at boot. Keep the two
            # USB sessions intact and wait for any foreground app to exit.
            if (dev.media.reload.is_set() and not self.media_busy()
                    and not (guest and guest.external_app)):
                dev.media.reload.clear()
                self.restart()

    def usb_display(self):
        s=self.usb
        if not s:
            if not self.cable:return 'open'
            if self.powered_off:return 'armed'
            if self.mtp and self.web:
                if self.media_busy():return 'transfer'
                if self.mtp.mounted and self.web.mounted:return 'connected'
                if self.web.error and self.mtp.mounted:return 'mtp'
                if self.mtp.error and self.web.mounted:return 'web'
                if self.web.error and self.mtp.error:return 'retry'
            return 'starting'
        if self.pending:return 'closing'
        if not self.cable:return 'open'
        if s.error:return 'retry'
        if s.done:return 'saved'
        if s.fel and (s.fel.ddr or s.fel.flash.dirty):return 'transfer'
        server=s.server
        if available(s) and server and server.connected.is_set():return 'connected'
        return 'starting'

    def cable_key(self):
        if self.pending:return
        s=self.usb
        if not s:
            if self.media_busy():return
            self.cable=bool(not self.cable or self.usb_display()=="retry")
            self.drop_media_usb()
            self.mtp_tick()
        elif s.error or s.done or not self.cable:
            self.cable=True
            if s.is_alive():
                self.pending='reconnect'
                s.cancel.set()
            else:self.open_usb()
        elif not (s.fel and (s.fel.ddr or s.fel.flash.dirty)):
            self.cable=False
            self.pending='unplug'
            s.cancel.set()

    def usb_state(self):
        s=self.usb
        if self.pending:return
        if s.error and self.usb_last!='error':
            self.usb_last='error'
            messagebox.showerror('虚拟 USB',s.error,parent=self.root)
        elif s.done:
            # The LCD stays dark. Only an explicit button press can reboot.
            if self.choice:
                s.cancel.set()
                self.pending=self.choice
        elif s.manual and s.manual!=s.pending_write() and s.status!='回读校验':
            # A resumed transfer invalidates a pending key press.
            self.choice=s.manual=None
    def usb_key(self,k):
        if self.pending:return
        if self.usb.done:
            if k==6:
                self.usb.cancel.set()
                self.pending='fel'
            return
        if self.usb.status=='回读校验' or self.usb.pending_write():return
        if k in (2,3) and available(self.usb):
            self.tool='V3' if self.tool=='a1.4' else 'a1.4'
        elif k==5 and (not self.cable or available(self.usb)):
            self.pending="off"
            self.usb.cancel.set()
        elif k==4:
            if self.usb.error:self.enter_fel()
            elif available(self.usb):
                if self.flasher and self.flasher.poll() is None:
                    messagebox.showinfo('原装刷机程序','刷机程序已经打开，请切换到它的窗口。',parent=self.root)
                    return
                try:self.flasher=open_flasher(self.home,self.usb,self.tool)
                except (OSError,ValueError) as e:
                    messagebox.showerror('无法打开刷机程序',str(e),parent=self.root)
    def leave_fel(self,closing):
        s=self.usb
        if self.pending:return
        if not s.done and s.is_alive() and s.fel and (s.fel.ddr or s.fel.flash.dirty):
            if not messagebox.askyesno('中止烧录','正在刷写虚拟闪存。确认中止并丢弃本次未完成的写入吗？',parent=self.root,default='no'):return
        self.pending='close' if closing else 'return'
        s.cancel.set()
    def usb_tick(self):
        if self.pending and not self.usb.is_alive():
            op=self.pending
            self.pending=self.usb=self.usb_last=None
            if op=='close':
                self.quit()
                return
            if op in ('unplug','reconnect'):self.open_usb()
            elif op=='fel':self.enter_fel()
            elif op=='off':self.power_off()
            else:
                self.root.title(self.caption())
                self.restart()
        else:self.usb_state()
        if self.usb and self.usb_display()!=self.usb_badge:self.redraw()
        self.root.after(75,self.pulse)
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
        if ev.keysym=="F2" and not ev.state&0x2000:
            self.choose_chip()
            return "break"
        if ev.keysym in KEYS and not ev.state&0x2000:
            self.press(KEYS[ev.keysym],ev.keysym)
            return 'break'
    def press(self,k,owner):
        if k==panel.CHIP:
            self.choose_chip()
            return
        if self.down or k not in (2,3,4,5,6,7,panel.USB):return
        if k==panel.USB:
            self.owner,self.down,self.consumed=owner,k,True
            self.cable_key()
            self.redraw()
            return
        if k==7 or self.powered_off:
            if k not in (6,7):return
            self.owner,self.down,self.consumed=owner,k,True
            if k==7:self.power_key()
            else:self.enter_fel()
            self.redraw()
            return
        if self.usb or k==6:
            self.owner=owner
            self.down=k
            self.consumed=True
            self.redraw()
            if self.usb:self.usb_key(k)
            elif self.boot:self.enter_fel()
            else:self.fel_hold=time.monotonic()
            return
        if self.linux:
            self.owner=owner
            self.down=k
            self.consumed=True
            if self.linux.system:self.linux.system.edge(k,True)
            self.redraw()
            return
        if self.legacy and self.boot and self.boot.usb:return
        if not self.boot and (not self.host or not self.host.state.ready):return
        self.owner=owner
        self.down=k
        self.consumed=bool(self.boot)
        self.redraw()
        if not self.consumed:self.host.edge(k,True)
    def release(self,owner):
        if self.down and self.owner==owner:
            if 2<=self.down<=5 and self.linux and self.linux.system:self.linux.system.edge(self.down,False)
            if not self.consumed and self.host:self.host.edge(self.down,False)
            self.fel_hold=None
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
        if not self.powered_off and not self.usb and (self.hover==6 or self.down==6):
            label='按下进入 FEL' if self.boot else '长按进入 FEL'
            eco=False
        if self.hover==panel.CHIP and not self.usb:
            label=self.chip_lock() or "切换主控   F2"
            eco=False
        self.usb_badge=self.usb_display()
        if self.hover==panel.USB and not self.usb and self.usb_badge=='connected':
            label='WebUSB + MTP'
            eco=False
        view=self.rendered=panel.frame(screen,label,eco,self.hover,6 if self.usb and not self.down else self.down,None if self.usb or self.powered_off else self.fps.value,off=self.powered_off,usb=self.usb_badge,chip=self.chip)
        if self.scale!=1:
            view=view.resize(self.dimensions,Image.Resampling.BILINEAR)
            if self.usb or self.powered_off:
                view.paste('black',tuple(round(v*self.scale) for v in (panel.X,panel.Y,panel.X+360,panel.Y+640)))
        if self.tkp is None:
            self.tkp=ImageTk.PhotoImage(view)
            self.canvas.itemconfigure(self.layer,image=self.tkp)
        else:self.tkp.paste(view)
        if submit:self.fps.record(time.monotonic())
    def pulse(self):
        if not self.alive:return
        if self.powered_off:
            self.root.after(100,self.pulse)
            return
        now=time.monotonic()
        if self.fel_hold is not None and now-self.fel_hold>=.85:self.enter_fel()
        if self.usb:
            self.usb_tick()
            return
        self.mtp_tick()
        if self.linux:
            self.linux.tick(self)
            return
        state=self.host.state if self.host else None
        if state and state.restart:
            self.restart()
            self.root.after(20,self.pulse)
            return
        if state and state.off:
            self.power_off()
            self.root.after(100,self.pulse)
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
        if self.legacy:
            self.legacy_tick(now)
            return
        refresh=self.fps.poll(now)
        if self.boot and self.startup():
            if refresh:self.redraw()
            self.schedule(PANEL_HZ)
            return
        if self.linux:
            self.linux.tick(self)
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
        if self.usb:
            self.leave_fel(True)
            return
        if self.media_busy():
            if not messagebox.askyesno('EPASS 文件传输','正在写入文件。确认取消当前传输并退出吗？',parent=self.root,default='no'):return
        self.alive=False
        self.drop_media_usb()
        self.stop_media()
        if self.fine_timer:ctypes.windll.winmm.timeEndPeriod(1)
        for job in self.root.tk.splitlist(self.root.tk.call('after','info')):
            self.root.after_cancel(job)
        self.root.destroy()
def launch():
    setdpi()
    try:logging.basicConfig(handlers=[logging.FileHandler(APP/'模拟器日志.txt',encoding='utf-8',delay=True)],level=logging.ERROR)
    except OSError:pass
    root=tk.Tk()
    try:
        if '--usb-check' in sys.argv:
            # Test startup with the same board and event loop, without modal dialogs.
            root.withdraw()
            front=Front(root,True,APP)
            front.cable_key()
            outcome=APP/'usb-check.txt'
            start=time.monotonic()
            def inspect_usb():
                elapsed=time.monotonic()-start
                state=front.usb_display()
                if state=='connected' and elapsed>=4:
                    outcome.write_text('MTP + WebUSB OK',encoding='utf8')
                    if elapsed>=35 or (APP/'usb-check.stop').exists():
                        front.quit()
                        return
                elif front.mtp_error or elapsed>20:
                    outcome.write_text(front.mtp_error or state,encoding='utf8')
                    front.quit()
                    return
                root.after(250,inspect_usb)
            root.after(250,inspect_usb)
            root.mainloop()
        elif '--nand-check' in sys.argv:
            from verify14 import check as check14
            root.attributes('-alpha',0)
            out=APP/'自检'
            out.mkdir(exist_ok=True)
            check14(root,Front,APP/'VirtualFlash'/'nand.bin',out)
        elif '--self-check' in sys.argv:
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
            if len(sys.argv)==2 and not sys.argv[1].startswith('-'):
                from connect import import_nand
                from pathlib import Path
                src=Path(sys.argv[1])
                root.withdraw()
                if not messagebox.askyesno('导入 NAND 镜像',f'用 {src.name} 替换模拟器闪存？\n旧闪存会备份到 VirtualFlash\\previous，真机不受影响。',parent=root,default='no'):
                    root.destroy()
                    return
                try:import_nand(APP/'VirtualFlash',src)
                except (OSError,ValueError) as exc:
                    messagebox.showerror('导入失败',str(exc),parent=root)
                    root.destroy()
                    return
                root.destroy()
                return
            front=Front(root,fel='--fel' in sys.argv or bool(ctypes.windll.user32.GetAsyncKeyState(0x35)&0x8000))
            if "--connect" in sys.argv and not front.usb:front.cable_key()
            root.mainloop()
    except Exception:
        logging.exception('Simulator')
        if '--self-check' in sys.argv or '--nand-check' in sys.argv or '--usb-check' in sys.argv:raise SystemExit(1)
        messagebox.showerror(TITLE,'模拟器未能打开，请检查程序文件和素材是否完整。')
if __name__=='__main__':launch()
