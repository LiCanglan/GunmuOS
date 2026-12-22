"""45 × 40 的 tty0。按 .profile 生成输出，不执行宿主机 shell 命令。"""
from chip import Chip
import time,re
from functools import lru_cache
from PIL import Image, ImageDraw
from glyphs import label,BOLD,MONO,NARROW
from terminal import BLUE,SOFT,TEXT,EDGE,GOLD,mark,hatch
from device import RES
from sim import RAM_KIB

ROM=RES/'rom'
WHITE='#c5d2db'
RED='#ff8568'
GREEN='#68dcf6'
FONT=(ROM/'vga8x16.bin').read_bytes()
COLS,ROWS=45,40

@lru_cache(maxsize=512)
def glyph(c,color):
    offset=ord(c)*16
    mask=Image.frombytes('1',(8,16),FONT[offset:offset+16])
    return Image.composite(Image.new('RGB',mask.size,color),Image.new('RGB',mask.size,'#080f15'),mask)

@lru_cache(maxsize=1)
def firmware_text():
    profile=(ROM/'profile').read_text(encoding='utf-8')
    art,title,warning,rule=re.findall(r'cat << EOF\n(.*?)\nEOF',profile,re.S)[1:]
    greeting=re.findall(r'^echo "(.+)"$',profile.split('sleep 1\necho -n -e')[1].split('chmod')[0],re.M)
    elf=(RES/'eco.elf').read_bytes()
    version,fmt,stamp,fmt2,logo=elf[0xa55ee:0xa57ef].split(b'\0')[:5]
    build=(fmt%version+fmt2%stamp).decode('ascii')
    return art,title,warning,rule,'\n'.join(greeting).replace('$(tty)','/dev/tty0'),build,logo.decode('ascii')

def memcheck(kib):
    # Same kB / 1000 conversion and 46080 kB boundary as /bin/memcheck.
    script=(ROM/'memcheck').read_text(encoding='utf-8')
    result=[f'Memory: {kib/1000:.2f} MB']
    limit=int(re.search(r'-lt (\d+)',script)[1])
    if kib<limit:
        section=script.split('then  #',1)[1].split('sleep 10')[0]
        result.extend(re.findall(r'echo "([^"]*)"',section))
    return '\n'.join(result),10 if kib<limit else 0

class Boot:
    def __init__(self,sd=False,previous=None,chip=Chip.F1C200S):
        self.chip=chip
        self.start=time.monotonic()
        self.sd=sd
        self.summary=None
        self.panel=None
        self.reboot=bool(previous)
        self.last_tick=-1
        self.failed=False
        self.done=False
        self.lines=[]
        self.index=-1
        self.cursor=-1
        self.scheduled=0.
        self.canvas=Image.new('RGB',(360,640))
        art,title,warning,rule,hello,build,logo=firmware_text()
        if previous:
            # Exit status 1 jumps to the top of the application loop. It
            # does not rerun memcheck, the SD mount or the login sequence.
            self.lines=previous.lines[-39:]
            self.scheduled=0.
            self.add('Restarting...')
            self.scheduled+=2
        else:
            self.add((ROM/'console.txt').read_text().rstrip(),delay=.051)
            self.add((ROM/'issue').read_text().rstrip())
            self.add(f'DDR   {self.chip.name}   /   {self.chip.value} MiB')
            self.add(art,delay=.012)
            self.add(title)
            self.add(warning,RED)
            self.add(rule)
            self.scheduled+=1.
            self.add(hello+'\n',GREEN)
            self.add(build.rstrip())
            self.add((ROM/'os-release').read_text().rstrip(),delay=.025)
            self.add('SD Card Mounted!' if sd else 'No SD Card Found.')
            self.scheduled+=.16
        self.add(logo.rstrip('\n'),delay=.009)
        self.scheduled+=3.0   # main() sleeps 3000000 us after printing its banner.
        self.schedule_end=len(self.lines)
    def add(self,text,color=WHITE,delay=0.):
        for line in text.split('\n'):
            for i in range(0,max(1,len(line)),COLS):
                self.lines.append((self.scheduled,line[i:i+COLS],color))
            self.scheduled+=delay
    def finish(self,error='',data=None):
        self.done=True
        self.panel=None
        if data is not None:
            self.summary=(0 if data.warning==5 else len(data.items),len(data.issues))
        if error:
            self.failed=True
            self.add('Failed to start epass_drm_app',RED)
            self.add(error.encode('ascii','replace').decode('ascii'))
    def elapsed(self):return time.monotonic()-self.start
    def complete(self):
        return self.done and not self.failed and self.elapsed()>=self.scheduled
    def draw(self,at=None):
        t=self.elapsed() if at is None else at
        # Preserve the native terminal, warning and RAM check. The three
        # seconds previously spent sleeping on the last banner now present
        # the parsed device information and the live ARM load result.
        if t>=self.scheduled-3 and not self.failed:
            return self.authorize(t)
        visible=sum(when<=t for when,_,_ in self.lines)
        blink=int(t*2)%2
        if self.index!=visible:
            self.canvas=Image.new('RGB',(360,640),'#080f15')
            subset=self.lines[:visible][-36:]
            for row,(_,line,color) in enumerate(subset):
                for i,c in enumerate(line):
                    if c!=' ':self.canvas.paste(glyph(c,color),(8*i,39+row*16))
            self.index=visible
            d=ImageDraw.Draw(self.canvas)
            label(d,11,18,'P R T S   /   BOOT CONSOLE',13,BLUE,MONO)
            label(d,350,18,'tty0',13,TEXT,MONO,align='r')
            d.line((0,34,359,34),EDGE)
        self.cursor=blink
        tick=int(t*60)
        if self.last_tick==tick:return
        self.last_tick=tick
        frame=self.canvas.copy()
        if blink:
            y=min(visible,36)*16+53
            frame.paste(WHITE,(0,y,8,y+2))
        if not self.failed:frame.paste(BLUE,(0,636,min(360,int(360*t/self.scheduled)),640))
        return frame
    def authorize(self,t):
        if self.panel is None:
            im=self.panel=Image.new('RGB',(360,640),'#0b1219')
            d=ImageDraw.Draw(im)
            for x in range(0,361,24):d.line((x,0,x,369),'#131f29')
            for y in range(0,370,24):d.line((0,y,359,y),'#131f29')
            d.rectangle((0,0,359,42),'#14232d')
            label(d,16,21,'P R T S',18,TEXT,MONO)
            label(d,343,22,'RHODES ISLAND   /   01',12,BLUE,MONO,align='r')
            for i in range(4):
                x,y=[(59,69),(301,69),(59,296),(301,296)][i]
                d.line((x+(12 if i%2==0 else -12),y,x,y,x,y+(12 if i<2 else -12)),SOFT,1)
            d.bitmap((59,61),mark(242),fill=TEXT)
            label(d,180,327,'罗德岛通行认证终端',24,TEXT,BOLD,align='c')
            label(d,180,358,'R H O D E S   /   AUTHORIZATION PASS',12,BLUE,MONO,align='c')
            d.line((18,384,341,384),EDGE)
            count,errors=self.summary or (0,0)
            result=('无干员素材' if not count else f'{count} 份档案') if self.done else '读取中'
            if errors:result+=f'   /   {errors} 条提示'
            for i,(k,v) in enumerate((('PROCESSOR',f'ARM926   /   {self.chip.name}'),('MEMORY',f'{self.chip.value} MiB'),
                          ('APP VERSION',firmware_text()[5].splitlines()[0].split()[-1]),
                          ('STORAGE','FLASH + SD' if self.sd else 'FLASH'),('干员档案',result))):
                yy=405+28*i
                label(d,20,yy,k,13,SOFT,MONO if i<4 else BOLD)
                label(d,340,yy,v,14,TEXT if i!=4 else (GOLD if errors or not count else BLUE),MONO if i<4 else BOLD,align='r')
            d.line((18,544,341,544),EDGE)
            label(d,19,572,'Welcome to Rhodes Island!' if self.done else 'Initializing...',16,TEXT,MONO)
            hatch(d,287,568,9,BLUE)
            label(d,19,616,'ACCESS LEVEL   /   OPERATOR',12,SOFT,MONO)
        tick=int(t*60)
        if tick==self.last_tick:return
        self.last_tick=tick
        im=self.panel.copy()
        d=ImageDraw.Draw(im)
        phase=min(1,max(0,(t-self.scheduled+3)/1.45))
        if phase<1:
            y=69+int(226*phase)
            d.line((60,y,300,y),BLUE)
            d.rectangle((55,y-2,61,y+2),BLUE)
            d.rectangle((299,y-2,305,y+2),BLUE)
        ratio=min(.995 if self.done else .90,t/self.scheduled)
        d.rectangle((19,593,341,596),EDGE)
        d.rectangle((19,593,19+round(322*ratio),596),BLUE)
        label(d,340,616,str(round(ratio*100))+'%',13,BLUE,MONO,align='r')
        return im
