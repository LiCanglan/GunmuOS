"""Live Linux UART and LCD for the existing front panel."""
import time,sys
from pathlib import Path
from PIL import Image,ImageDraw
from linux_board import Linux,identify
from board import PANEL_HZ
from chip import Chip
from glyphs import label,REG,BOLD,MONO

class Screen:
    def __init__(self,home,chip=None):
        self.chip=chip or Chip.load(home)
        self.system=None
        self.error=''
        self.last=None
        self.started=False
        try:
            self.layout=identify(home/'VirtualFlash'/'nand.bin')
            if self.layout:self.system=Linux(home,self.layout,self.chip)
        except Exception as exc:
            self.layout='NAND'
            self.error=str(exc)
    def title(self):
        return f'电子通行证模拟器 · {self.chip.name} · {self.chip.value} MiB · Linux / NAND'
    def draw(self):
        guest=self.system
        if guest and not self.error:self.error=guest.error
        if guest and guest.frame is not None and not self.error:return guest.frame
        im=Image.new('RGB',(360,640),'#081116')
        d=ImageDraw.Draw(im)
        label(d,16,26,'ARK EPASS   /   '+self.layout,18,'#6ddafd',MONO,326)
        label(d,16,57,'启动失败' if self.error else guest.status,20,'#ff887b' if self.error else '#ebf3f5',BOLD,326)
        d.line((16,82,343,82),'#2f444e')
        rows=[]
        if guest:
            for line in guest.history:
                if line.startswith('[') and '] ' in line:line=line.split('] ',1)[1]
                rows.extend(line[i:i+46] for i in range(0,len(line),46))
        for i,line in enumerate(rows[-23:]):
            label(d,16,102+19*i,line,13,'#c1d2d8',MONO,328)
        if self.error:
            for i in range(2):label(d,16,551+23*i,self.error[i*21:i*21+21],14,'#ff9a86',REG,330)
        d.line((16,592,343,592),'#2f444e')
        label(d,16,615,'按第 5 键进入 FEL' if self.error else f'{self.chip.name}    /    SPI NAND  128 MiB',14,'#70e3b7',REG if self.error else MONO,328)
        return im
    def close(self):
        if self.started:
            self.system.stop()
            self.system.join()
            self.started=False
    def tick(self,front):
        guest=self.system
        if guest and not self.started:
            guest.start()
            self.started=True
        if guest:
            if guest.poweroff:
                front.power_off()
                front.root.after(100,front.pulse)
                return
            if guest.reboot:
                front.restart()
                front.root.after(20,front.pulse)
                return
            guest.paused=not front.testing and front.root.state()=='iconic'
            if guest.paused:
                front.root.after(100,front.pulse)
                return
            if guest.standalone and guest.mounted and guest.system and guest.system.reg[0x23404] and guest.system.frames>=180 and '--native' not in sys.argv:
                # The legacy board requires an external codec. Hand off only to
                # the verified ARM player from the very same NAND, after init.
                from legacy14 import Boot14
                self.close()
                front.linux=None
                front.legacy=guest.standalone
                front.boot=front.terminal=Boot14(front.legacy,front.sd)
                front.root.after(20,front.pulse)
                return
        now=time.monotonic()
        fps=front.fps.poll(now)
        frame=guest.frame if guest else None
        key=(id(frame),guest.lines if guest and not frame else 0,guest.error if guest else self.error)
        changed=self.last!=key
        if changed:
            self.last=key
            front.screen=frame if frame and not guest.error else self.draw()
            if frame:front.boot=None
            front.draw(front.screen,'启动失败' if self.error else self.layout+'  /  Linux',False,submit=bool(frame))
        elif fps:front.redraw()
        if frame:
            # The decoder and Tk have independent clocks. If the decoder is
            # just late, check again within this slot rather than miss a frame.
            if not changed and guest.video and guest.video.state and now<front.clock.due+.005:
                front.root.after(3,front.pulse)
                return
            front.started=now
            front.schedule(PANEL_HZ)
        else:front.root.after(80,front.pulse)
