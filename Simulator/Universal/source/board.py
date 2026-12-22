"""Wall-clock model of the Eco 6.1 display pipeline. No host affinity or busy loops."""
from chip import Chip
from collections import deque

# SPL programs 0x80001800 after memory setup. This is a boot setting, not a
# live clock measurement. CPI and available CPU share are calibration assumptions.
CPU_HZ=600_000_000
CPI=2.25
CPU_SHARE=.75
IPS=CPU_HZ*CPU_SHARE/CPI
PANEL_HZ=60
ECO_UI_HZ=30
ECO_VIDEO_HZ=15
# Reference: H.264 1080p30, including the final padded macroblock row.
VE_BLOCKS=((1920+15)//16)*((1080+15)//16)*30
# Proxy only for GUI operations without a matching original ARM code path.
GUI_PIXELS=800*480*36

def decode_period(width,height,chip=Chip.F1C200S):
    # Preserve the existing 200S calibration. Model the 100S decoder
    # against its published 720p30 macroblock throughput.
    blocks=80*45*30 if chip is Chip.F1C100S else VE_BLOCKS
    return ((width+15)//16)*((height+15)//16)/blocks

def filter_instructions(picture):
    # Counts from Eco 6.1's actual NV12 program. Contrast shares the sharpness
    # luma pass. White balance is a separate chroma pass.
    sharp,contrast,balance=picture
    if not (sharp or contrast or balance):return 19
    if sharp and balance:return 3_872_015
    y=3_257_597 if sharp else 1_082_230 if contrast else 0
    return y+(634_222 if balance else 0)

def video_period(eco,picture,decode):
    # The VE and ARM work in parallel. Limit *published* video frames without
    # stalling media timestamps or treating every decoded reference as displayed.
    return max(1/(ECO_VIDEO_HZ if eco else PANEL_HZ),decode,filter_instructions(picture)/IPS)

def ui_seconds(scene,changed,opened,flipped,motion,effect):
    # Profiled with actual ARM926 firmware and synthetic inputs. A panel slide
    # uses a hardware layer move. A PC-only page wipe covers a larger area.
    if opened:
        if scene==3:return 3026/IPS
        if scene==1:return 5_515_623/IPS
        if scene==0:return 5_377_104/IPS
        if scene==6:return 3_640_798/IPS
        return (360*(348 if scene==8 else 640))/GUI_PIXELS
    if flipped:return 3_674_176/IPS
    if changed:
        if scene==1:return 2_299_829/IPS
        if scene==0:return 643_926/IPS
        if scene in (6,8):return 486_258/IPS
        if scene==4:return 360*640/GUI_PIXELS
        return 0 if scene==3 else 643_926/IPS
    if motion:
        if effect=='page':return 360*241/GUI_PIXELS
        return (148_265 if scene==1 else 3026)/IPS
    return 0

class BoardClock:
    """One CPU timeline shared by video processing and foreground LVGL work."""
    def __init__(self):
        self.video=None
        self.key=None
        self.page=0
        self.scene=3
        self.due=0.
    def charge(self,ui,video,state):
        scene=ui.scene
        moved=scene!=self.scene
        flipped=scene==1 and ui.page!=self.page
        seconds=ui_seconds(scene,ui.last_key!=self.key,moved,flipped,ui.motion,ui.effect)
        self.key,self.page,self.scene=ui.last_key,ui.page,scene
        if video is not self.video and (ui.y or ui.motion):
            seconds+=filter_instructions(state.picture)/IPS
            self.video=video
        return seconds
    def next_time(self,started,rate,work=0):
        # Work on a frame includes the time already spent drawing it on the PC.
        # Late wakeups never accumulate a backlog of credit for burst rendering.
        interval=max(1/rate,work)
        self.due=max(self.due,started-.002)+interval if self.due else started+interval
        return self.due

class SubmitMeter:
    """Trailing one-second count of successful screen uploads, sampled at 4 Hz."""
    def __init__(self,now):
        self.frames=deque()
        self.next_read=now+1
        self.value=None
    def record(self,now):
        self.frames.append(now)
        self.expire(now)
    def expire(self,now):
        while self.frames and self.frames[0]<=now-1:self.frames.popleft()
    def poll(self,now):
        if now<self.next_read:return False
        self.next_read=now+.25
        self.expire(now)
        changed=self.value!=len(self.frames)
        self.value=len(self.frames)
        return changed
