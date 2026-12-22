from pathlib import Path
import time, panel
if __name__=='__main__':from main import *
from types import SimpleNamespace
from host import State
from contextlib import contextmanager
from tempfile import TemporaryDirectory
from library import MTP,DEMO
import shutil
@contextmanager
def demo_home():
    with TemporaryDirectory() as tmp:
        home=Path(tmp)
        shutil.copytree(DEMO/'素材',home/MTP/'assets')
        yield home
def verify(root,front,where):
    def wait(dt):
        end=time.monotonic()+dt
        while time.monotonic()<end:
            root.update()
            time.sleep(0.005)
    def until(predicate,limit=16):
        end=time.monotonic()+limit
        while not predicate():
            assert time.monotonic()<end,(front.host.state if front.host else None)
            wait(0.025)
    def press(k):
        x,y=panel.xy(k)
        front.canvas.event_generate('<ButtonPress-1>',x=round((x+30)*front.scale),y=round((y+25)*front.scale))
        wait(.045)
        assert front.down==k,(front.down,front.owner,k,front.host.state)
        front.canvas.event_generate('<ButtonRelease-1>',x=round((x+30)*front.scale),y=round((y+25)*front.scale))
        wait(.07)
        assert not front.down
    def key(s):
        front.keypress(SimpleNamespace(keysym=s,state=0));wait(.06);front.release(s);wait(.055)
    def page(n,save=''):
        until(lambda:front.host.state.scene==n and front.host.state.y==[190,250,0,640,0,0,0][n])
        wait(.22)
        if save:front.rendered.save(where/(save+'.png'))
    until(lambda:front.boot and front.boot.elapsed()>1.20)
    front.rendered.save(where/'boot.png')
    key('3')
    assert front.boot
    until(lambda:front.host and front.host.state.ready)
    until(lambda:front.boot and front.boot.elapsed()>3.4)
    front.rendered.save(where/'console.png')
    assert not front.data.issues and not front.data.warning
    until(lambda:not front.boot)
    assert not front.host.held
    wait(.32)
    page(3)
    assert not front.media.error
    # The fifth physical switch is wired to boot mode, never to LVGL.
    x,y=panel.xy(6)
    assert panel.hit(x+32,y+42)==6
    front.canvas.event_generate('<ButtonPress-1>',x=round((x+32)*front.scale),y=round((y+42)*front.scale))
    wait(.06)
    front.canvas.event_generate('<ButtonRelease-1>',x=round((x+32)*front.scale),y=round((y+42)*front.scale))
    assert not front.down and front.host.state.scene==3 and not front.host.held
    press(5);page(0,'menu')
    press(4);page(1,'list')
    press(3);wait(.2)
    press(4);page(3)
    assert front.host.state.index==1
    wait(.85)
    assert front.media.number==1 and not front.media.error
    key('Up');page(1)
    key('1');wait(.2);key('Return');page(3)
    assert front.host.state.index==0
    key('3');page(4,'gallery')
    key('4');page(3)
    key('Escape');page(0)
    key('Down');wait(.16);key('Return');page(6)
    key('Up');key('Up');wait(.2);key('Return')
    until(lambda:front.host.state.eco)
    page(6,'eco')
    key('Escape');page(0)
    key('Down');key('Return');page(2)
    key('Escape');page(0)
    key('Down');key('Return');page(5)
    key('Return');key('Return');wait(.12)
    assert front.host.state.scene==5
    if front.host.state.editing:key('Escape')
    key('Escape');page(0)
    key('Escape');page(3)
    key('2');page(1)
    front.keypress(SimpleNamespace(keysym='Down',state=0));wait(.76)
    front.focus_out(None)
    assert not front.down
    wait(.2)
    assert not front.host.held
    key('Escape');page(3)
    assert front.host.version==3 and not front.media.error
    report='PASS startup checks and key consumption, four left-side controls and short FEL tap ignored during playback, keyboard 1-4 and arrows/Enter/Esc, two operator changes, gallery, settings, Eco, info, virtual files, hold and focus loss.'
    (where/'pass.txt').write_text(report)
    print(report)
    front.quit()
if __name__=='__main__':
    setdpi()
    root=tk.Tk()
    root.attributes('-alpha',0)
    out=APP/'check'
    out.mkdir(exist_ok=True)
    with demo_home() as home:
        front=Front(root,True,home)
        try:verify(root,front,out)
        finally:front.quit()
