"""Offline a1.4 regression tests. Never attach USB or update the user's flash."""
import time,shutil,hashlib
from types import SimpleNamespace
from verify import demo_home
from fel_device import Flash,FEL,PAGE
from connect import Session
from legacy14 import PRTS,UI

def check_flash(folder):
    live=folder/'nand.bin'
    before=hashlib.sha256(live.read_bytes()).digest()
    flash=Flash(folder)
    try:
        session=Session(folder)
        session.fel=FEL(flash)
        flash.dirty=True
        flash.last_io=time.monotonic()-2
        assert not session.handoff()
        flash.written=PAGE
        flash.disk[0x680005]^=1
        assert not session.handoff()  # a quiet bus is not a completion signal
        session.fel.out.extend(b'AWUS')
        session.fel.reset_requested=True
        assert session.handoff()  # trailing status reads must not block reset
        session.verify_spi(flash)
        assert before==hashlib.sha256(live.read_bytes()).digest()
    finally:flash.close()

def check(root,Front,path,out):
    def wait(condition,limit=16):
        end=time.monotonic()+limit
        while not condition():
            root.update()
            if not front.alive:raise RuntimeError('window stopped')
            if front.host and front.host.failed:raise RuntimeError(front.host.failed)
            if time.monotonic()>end:raise TimeoutError('a1.4')
            time.sleep(.01)
    def key(n):
        front.keypress(SimpleNamespace(keysym=str(n),state=0))
        root.update()
        time.sleep(.035)
        front.release(str(n))
    def scene(n):
        wait(lambda:front.host.state.scene==n and front.source and front.source[-1]==n,5)
    with demo_home() as home:
        folder=home/'VirtualFlash'
        folder.mkdir()
        shutil.copyfile(path,folder/'nand.bin')
        check_flash(folder)
        front=Front(root,True,home)
        try:
            wait(lambda:front.legacy,70)
            wait(lambda:not front.boot and front.media and front.media.number>=0)
            assert not front.media.error
            wait(lambda:front.host.program.u(PRTS)==0)
            key(4)
            scene(0)
            front.rendered.save(out/'menu14.png')
            key(3)
            scene(1)
            old=front.host.program.u(UI+24)
            key(1)
            wait(lambda:front.host.program.u(UI+24)==old+1 and front.host.program.cfg.is_file())
            key(4)
            scene(0)
            key(4)
            scene(6)
            idx=front.host.state.index
            key(2)
            wait(lambda:front.host.state.index!=idx)
            front.restart()
            wait(lambda:not front.boot and front.media and front.media.number>=0)
            assert front.host.program.u(UI+24)==old+1
            (out/'pass14.txt').write_text('PASS a1.4 NAND verification, interrupted writes, ARM player, media, menu, keys, settings, reboot\n',encoding='utf8')
        finally:front.quit()
