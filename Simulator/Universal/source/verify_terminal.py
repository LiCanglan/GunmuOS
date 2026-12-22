"""Timed Tk render test with the ARM input path and real 384x640 video."""
import time,statistics,json,shutil
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from library import MTP,DEMO
from display import Calibration,Picture,levels
from glyphs import table,offset,shape,REG
from PIL import Image,ImageChops
from device import RES
from types import SimpleNamespace

def check_meter(out):
    from terminal import power_level,draw_battery,header,BG,POWER_ON,POWER_OFF,TEXT
    from PIL import ImageColor
    color=ImageColor.getrgb
    for percent in range(101):
        for flag in (0,8,255):
            bars,charging=power_level(percent,flag)
            assert bars*10>=percent and bars*10<percent+10 and charging==(flag==8)
    assert power_level(255,255)==power_level(80,128)==(-1,False)
    for bars in range(-1,11):
        for charging in (False,True):
            im=Image.new('RGB',(360,70),BG)
            header(im,'干员档案','PERSONNEL   /   ROSTER','02 / 02')
            draw_battery(im,(bars,charging))
            assert [im.getpixel((261+i*7,19)) for i in range(10)]==[
               color(POWER_ON if i<bars else POWER_OFF) for i in range(10)]
            assert im.getpixel((340,20))==color(POWER_ON if charging else POWER_OFF if bars<0 else TEXT)
            assert im.getpixel((317,13))==color(BG)
            if bars==7 and not charging:im.save(out/'meter-example.png')

def check_timing():
    from board import BoardClock,SubmitMeter,video_period,decode_period,filter_instructions,ui_seconds,IPS
    from panel import frame_rate
    raw=(0,0,0)
    tune=(2,2,2)
    assert video_period(False,raw,decode_period(384,640))==1/60
    assert video_period(False,raw,decode_period(1920,1080))==1/30
    assert video_period(True,tune,decode_period(384,640))==1/15
    assert video_period(False,tune,0)>video_period(False,raw,0)
    assert filter_instructions((2,2,0))==filter_instructions((1,0,0))
    assert ui_seconds(1,True,False,True,True,'page')>ui_seconds(1,False,False,False,True,'open')
    clock=BoardClock()
    assert clock.next_time(1,60,0)==1+1/60
    assert clock.next_time(1+1/60,60,0.040)>=1.056
    assert clock.next_time(4,60,0)>4.014
    meter=SubmitMeter(0)
    for index in range(30):meter.record(.01+index/30)
    assert meter.poll(1) and meter.value==30
    assert not meter.poll(1.01)
    assert meter.poll(2) and meter.value==0
    assert frame_rate(0).tobytes()!=frame_rate(30).tobytes()!=frame_rate(None).tobytes()
    print('PASS display cadence, filters, decode limit, late ticks, FPS window')

def check(out):
    from main import Front
    out.mkdir(exist_ok=True)
    check_meter(out)
    check_timing()
    with TemporaryDirectory() as temp:
        home=Path(temp)
        storage=home/MTP/'assets'
        src=sorted((DEMO/'素材').glob('*/epconfig.json'))[0].parent
        for i in range(6):
            folder=storage/str(i)
            shutil.copytree(src,folder)
            cfg=folder/'epconfig.json'
            item=json.loads(cfg.read_text(encoding='utf-8-sig'))
            item['intro']={'enabled':False}
            if i>0:item['name']=('干员记录 · '+str(i+1)) if i!=1 else '昔涟 · 煌 𠮷 㐀 龘'
            cfg.write_text(json.dumps(item,ensure_ascii=False),encoding='utf-8')
        root=tk.Tk()
        root.attributes('-alpha',0)
        front=Front(root,True,home)
        def wait(dt):
            end=time.perf_counter()+dt
            while time.perf_counter()<end:
                root.update()
                time.sleep(.0006)
        def until(pred,sec=20):
            end=time.monotonic()+sec
            while not pred():
                assert time.monotonic()<end and front.alive,(front.host.state if front.host else None)
                wait(.015)
        def tap(k):
            front.press(k,'bench');wait(.052)
            front.release('bench');wait(.102)
        def page(n):
            until(lambda:front.host and front.host.state.scene==n and not front.host.d.moving)
            wait(.24)
        def state():return front.host.state
        def capture(name):front.rendered.save(out/(name+'.png'))
        def benchmark():
            assert front.media.player.video and not front.media.paused
            front.press(3,'bench')
            wait(.52)
            front.samples=[]
            start=time.perf_counter()
            wait(5)
            end=time.perf_counter()
            samples=front.samples
            front.samples=None
            display=front.fps.value
            assert display is not None and 0<display<=62
            if state().picture==(0,0,0):capture('fps-roster')
            front.release('bench')
            wait(.22)
            assert state().scene==1 and not front.media.error
            times=[a for a,b,c,d in samples if b==1]
            delays=[(b-a)*1000 for a,b in zip(times,times[1:])]
            moves=len([1 for a,b in zip(samples,samples[1:]) if a[3]!=b[3]])
            seconds=end-start
            rate=len(times)/seconds
            bins=[sum(start+i<=a<start+i+1 for a in times) for i in range(5)]
            report={'frames':len(times),'seconds':round(seconds,3),'fps':round(rate,2),'one_second_bins':bins,
                    'motion_frames':sum(t[2] for t in samples),'p95_ms':round(statistics.quantiles(delays,n=100)[94],2),
                    'max_ms':round(max(delays),2),'selection_changes':moves,'video':'384x640 H.264',
                    'hud_last_second':display,'measurement':'F1C200S model on PC, Tk image uploads, hidden window, 5 s of holding key 2, normal mode'}
            print(report,flush=True)
            assert moves>=20 and report['motion_frames']>=moves
            assert not front.host.d.icon_cache
            return report
        try:
            until(lambda:front.host and front.host.state.ready and not front.boot)
            wait(.8)
            tap(3);page(1)
            tap(3);wait(.09)
            assert state().focus==1
            capture('glyphs')
            # Use normal four-key repeat, running the Tk event loop continuously.
            report=benchmark()
            tap(5);page(3)
            tap(5);page(0)
            tap(3);tap(4);page(6)
            for _ in range(6):tap(3)
            assert state().focus==6
            capture('settings')
            until(lambda:front.media.paused)
            wait(.08)
            snapshot=front.media.last
            wait(.17)
            assert front.media.last is snapshot
            wait(1.32)
            assert front.fps.value==0,front.fps.value
            for i in range(4):front.set_hover(i+2)
            front.set_hover(0)
            wait(.3)
            assert front.fps.value==0 and not front.fps.frames
            capture('still')
            report['static_settings']=front.fps.value
            tap(4);wait(.18)
            assert state().calibrate
            file=home/MTP/'app/display.json'
            for i in range(3):
                tap(4);tap(3);tap(3)
                assert state().editing and state().picture[i]==2
                if i==2:capture('calibration')
                tap(4)
                assert Calibration(file).current[i]==2
                tap(3)
            tap(2);tap(4);tap(2);tap(5)
            assert not state().editing and state().picture==(2,2,2)
            tap(5);tap(5);page(0)
            tap(5);page(3)
            tap(3);page(1)
            assert state().picture==(2,2,2)
            report['calibrated_2_2_2']=benchmark()
            report['cached_cards']=len(front.terminal_ui.rows)
            report['cached_avatars']=len(front.terminal_ui.thumbs)
            assert len(front.terminal_ui.rows)<=12 and len(front.terminal_ui.thumbs)<=9
            tap(5);page(3)
            tap(5);page(0)
            for _ in range(8):
                if state().focus==1:break
                tap(3)
            assert state().focus==1
            tap(4);page(6)
            for _ in range(9):
                if state().focus==6:break
                tap(3)
            assert state().focus==6
            tap(4)
            assert state().calibrate
            tap(2);tap(2)
            assert state().focus==3
            tap(4)
            assert state().picture==Calibration(file).current==(0,0,0)
            tap(5);tap(3);tap(4)
            assert state().eco
            tap(5);page(0)
            tap(5);page(3)
            assert not front.media.error
            wait(.5)
            front.samples=[]
            start=time.perf_counter()
            wait(2.2)
            rate=len(front.samples)/(time.perf_counter()-start)
            front.samples=None
            report['eco_playback_fps']=round(rate,2)
            report['eco_last_second']=front.fps.value
            assert 0<rate<=15.6 and 0<front.fps.value<=16,(rate,front.fps.value)
            capture('eco-playback')
            (out/'fps.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        finally:front.quit()
    pix=Image.new('RGB',(15,15),'#808080')
    pix.putpixel((7,7),(180,180,180))
    assert Picture().detail(pix,3).getpixel((7,7))[0]>180
    assert levels(4,0,4)[255]>levels(4,0,4)[767]
    assert levels(4,5,0)[180]>180
    assert all(offset(c) and table()[offset(c)] for c in [*range(0x3400,0x4dc0),*range(0x4e00,0xa000)])
    assert all('U+' not in piece for _,piece,_ in shape('龘 燚 㐀 凯尔希 昔涟',15,REG,0)[1])
    (out/'terminal-pass.txt').write_text('PASS board scheduler, FPS, idle screen, Eco video limit, ten slashes, charge indicator, 27584 CJK fallback codepoints, 3 picture transforms, save/reload/cancel/reset, Eco, 6 operators, long press and page turns.')
if __name__=='__main__':
    from main import setdpi
    setdpi()
    check(RES/'check')
