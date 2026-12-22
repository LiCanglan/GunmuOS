"""MTP and restart regression test. Uses isolated copies of the supplied package."""
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil,time,json
import tkinter as tk
from library import DEMO,MTP,discover
from boot import memcheck
from device import RES
def resources():
    return sorted(p for p in (DEMO/'素材').iterdir() if p.is_dir())

def verify_import(home,out):
    from main import Front
    a,b,c=resources()
    mtp=home/MTP
    storage=mtp/'assets'
    storage.mkdir(parents=True)
    shutil.copyfile(a/'intro.mp4',storage/'intro.mp4')
    root=tk.Tk()
    root.attributes('-alpha',0)
    f=Front(root,True,home)
    def wait(dt):
        end=time.monotonic()+dt
        while time.monotonic()<end:
            root.update()
            time.sleep(.005)
    def until(pred,limit=18):
        end=time.monotonic()+limit
        while not pred():
            assert time.monotonic()<end,(f.host.state if f.host else None,f.data and f.data.issues)
            wait(.025)
    def tap(k):
        f.press(k,'test');wait(.07);f.release('test');wait(.18)
    def page(n):
        until(lambda:f.host and f.host.state.scene==n and f.host.state.y==[190,250,0,640,0,0,0,565][n])
        wait(.2)
    try:
        until(lambda:f.host and not f.boot)
        assert f.data.warning==5 and f.data.items[0]['folder'].name=='fallback'
        page(7)
        f.rendered.save(out/'empty.png')
        tap(5);page(3)
        shutil.copytree(a,storage/'01')
        shutil.copytree(c,storage/'02')
        wait(1.1)
        assert len(f.data.items)==1
        tap(5);page(0)
        for i in range(6):tap(3)
        tap(4)
        until(lambda:f.boot is not None)
        assert any(line=='Restarting...' for t,line,col in f.boot.lines)
        until(lambda:f.host and not f.boot)
        assert len(f.data.items)==2 and not f.data.warning and not f.data.issues
        page(3)
        tap(2);page(1)
        f.rendered.save(out/'import.png')
        tap(3);tap(4);page(3)
        assert f.media.number==1 and not f.media.error
        assert (storage/'01'/'intro.mp4').read_bytes()==(a/'intro.mp4').read_bytes()
    finally:f.quit()
    shutil.copytree(b,mtp/'sd'/'assets'/'03')
    shutil.copytree(c,storage/'invalid')
    (storage/'invalid'/'epconfig.json').write_text('{}')
    result=discover(home,True)
    assert result.warning==2 and len(result.items)==3 and result.items[-1]['mount']=='/sd/assets/'
    assert 'version' in (mtp/'app'/'asset.log').read_text(encoding='utf-8')
    assert memcheck(32000)[1]==10 and memcheck(65536)[1]==0

def verify_overlay(home,out):
    from host import State
    from media import Player
    from PIL import Image
    import panel
    a,b,c=resources()
    storage=home/MTP/'assets'
    shutil.copytree(a,storage/'01')
    shutil.copytree(b,storage/'02')
    shutil.copytree(c,storage/'03')
    config=storage/'02'/'epconfig.json'
    data=json.loads(config.read_text(encoding='utf-8-sig'))
    data['overlay']={'type':'image','options':{'image':'ak_bar.png','duration':500000,'appear_time':500000}}
    shutil.copyfile(RES/'rom'/'res'/'ak_bar.png',config.parent/'ak_bar.png')
    config.write_text(json.dumps(data),encoding='utf-8')
    library=discover(home,False)
    assert not library.issues and len(library.items)==3
    p=Player(library.items)
    try:
        state=State(index=0,version=1,flags=3)
        p.show(0,state)
        assert not p.info_ready
        for i in range(1,116):frame=p.show(i/20,state)
        assert p.info_ready and p.renderer.kind==1
        assert p.renderer.motion[-1]==0 and p.renderer.motion[0]==640
        layer=p.renderer.layer_image
        for bounds in [(0,430,50,638),(70,415,230,455),(70,530,120,570),(248,592,350,630)]:
            assert layer.crop(bounds).getbbox(),bounds
        panel.frame(frame,'全屏播放').save(out/'overlay.png')
        started=p.info_start
        p.video.finished=True
        p.show(6,state)
        assert p.info_start==started and p.info_ready
        state=State(index=1,version=2,eco=True)
        p.show(7,state)
        assert not p.info_ready
        for i in range(1,50):p.show(7+i/10,state)
        assert p.info_ready and p.renderer.kind==0 and len(p.renderer.motion)==25
        expected=Image.new('RGBA',(360,640))
        with Image.open(config.parent/'ak_bar.png') as im:expected.paste(im.convert('RGBA'))
        assert expected.tobytes()==p.renderer.layer_image.tobytes()
        state=State(index=2,version=3)
        p.show(13,state)
        p.show(16,state)
        assert p.info_start is None and not p.info_ready
        assert not p.error
    finally:p.close()

def run_check(out):
    out.mkdir(exist_ok=True)
    with TemporaryDirectory() as where:verify_import(Path(where),out)
    with TemporaryDirectory() as where:verify_overlay(Path(where),out)
    report='PASS ARM overlay, custom image, loop continuity, clean switch, original empty warning, loose MP4 ignored, copy package, menu restart, 2 operators, SD, invalid config, asset.log, memcheck.'
    (out/'media-pass.txt').write_text(report)
    print(report)
if __name__=='__main__':
    from main import setdpi
    setdpi()
    run_check(RES/'check')
