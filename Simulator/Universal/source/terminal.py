"""PRTS front panel for the 360 x 640 display. Render cached tiles, then move them."""
from chip import Chip
import math,re,ctypes
from collections import OrderedDict
from functools import lru_cache
from PIL import Image,ImageDraw,ImageOps
from device import RES,asset
from display import NAMES,LIMIT,display_value
from glyphs import label,REG,BOLD,MONO,NARROW

BG='#10161c'
CELL='#222b34'
EDGE='#37434c'
TEXT='#f1f5f7'
SOFT='#a9bac6'
BLUE='#62dafa'
INK='#0d1c25'
PAPER='#e7eff2'
GOLD='#f5bd53'
ALERT='#ff8267'
OPTIONS=(('顺序播放','随机播放','手动切换'),('1 分钟','5 分钟','10 分钟','30 分钟'),('文件 MTP','串口 Shell','网络 RNDIS','仅充电'))
SLOTS=('低电量自动关机','跳过入场动画','隐藏干员信息层','切换模式','自动切换间隔','USB 模式','屏幕校准','省电模式','返回')
HEIGHT=(450,390,640,0,640,640,640,104,348)
def caption(value):
    s=str(value or '').replace('\u3000',' ').replace('白银','')
    return re.sub(r'(?i)(?:https?://|www\.)\S+','',s).strip()

def ease(t):
    t=min(1,max(0,t))
    return t*t*(3-2*t)

@lru_cache(maxsize=6)
def mark(size):
    # The boot-ROM artwork is stored in LCD column order.
    raw=(RES/'rom/rhodes.argb').read_bytes()
    a=Image.frombytes('RGBA',(256,256),raw,'raw','BGRA')
    return ImageOps.invert(a.getchannel('R').transpose(Image.Transpose.FLIP_LEFT_RIGHT)).resize((size,size),Image.Resampling.LANCZOS)

def hatch(d,x,y,n,col=EDGE,h=6):
    for j in range(n):
        a=x+j*6
        d.line((a,y+h,a+4,y),col,2)

def arrow(d,x,y,color,side=1):
    d.line([(x,y-5),(x+side*5,y),(x,y+5)],color,2)

# 88 x 15 native pixels shared with the LVGL indicator. Interpolate only
# the half-pixel edges of the slashes. The bolt is independent of font coverage.
POWER_ON='#74ff52'
POWER_OFF='#41535e'
BOLT=((6,5),(5,5),(5,4),(4,5),(3,5),(3,4),(2,9),(1,9),(0,9),
      (4,4),(4,3),(3,3),(3,2),(2,2),(2,1))

def power_level(percent,flags):
    if flags!=255 and flags&128:return (-1,False)
    charging=flags!=255 and bool(flags&8)
    return ((percent+9)//10 if 0<=percent<=100 else -1,charging)

def battery_state():
    try:
        state=(ctypes.c_ubyte*12)()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(state)):
            return power_level(state[2],state[1])
    except (AttributeError,OSError):pass
    return (-1,False)

@lru_cache(maxsize=6)
def power_meter(level,charging):
    strip=Image.new('RGBA',(88,15))
    d=ImageDraw.Draw(strip)
    for i in range(10):
        c=POWER_ON if i<level else POWER_OFF
        for y in range(11):
            x=i*7+(10-y)//2
            d.line((x,y+2,x+3,y+2),c)
            if y&1:
                d.point((x,y+2),c+'80')
                d.point((x+4,y+2),c+'80')
    bolt=POWER_ON if charging else POWER_OFF if level<0 else TEXT
    for y,(x,w) in enumerate(BOLT):
        d.rectangle((77+x,y,76+x+w,y),bolt)
    return strip

def draw_battery(im,cell):
    strip=power_meter(*cell)
    im.paste(strip,(257,13),strip)

def header(im,title,sub,code):
    d=ImageDraw.Draw(im)
    d.rectangle((0,0,359,2),BLUE)
    d.bitmap((10,12),mark(44),fill=TEXT)
    label(d,63,26,title,21,TEXT,BOLD)
    label(d,64,48,sub,11,BLUE,MONO)
    label(d,343,44,code,14,SOFT,MONO,align='r')
    d.line((15,65,344,65),EDGE)
    return d

def hint(d,y,a='1 / 2  选择',b='3  确认',c='4  返回'):
    d.line((16,y-18,343,y-18),EDGE)
    for x,s,anchor in ((17,a,'l'),(182,b,'c'),(343,c,'r')):
        label(d,x,y,s,12,SOFT,REG,align=anchor)

@lru_cache(maxsize=20)
def icon(i,fg):
    im=Image.new('RGBA',(108,108))
    d=ImageDraw.Draw(im)
    def line(*v):d.line(tuple(j*3 for j in v),fg,6,joint='curve')
    def rect(x,y,a,b):d.rectangle((x*3,y*3,a*3,b*3),outline=fg,width=6)
    if i==0:
        d.ellipse((35,10,73,48),outline=fg,width=7)
        line(3,32,7,23,15,20,21,20,29,23,33,32,3,32)
    elif i==1:
        for y,x in [(7,9),(18,24),(29,15)]:
            line(2,y,x-4,y);line(x+4,y,34,y)
            d.ellipse(((x-4)*3,(y-4)*3,(x+4)*3,(y+4)*3),outline=fg,width=6)
    elif i==2:
        rect(3,3,33,26);line(18,26,18,32);line(10,32,26,32);line(9,20,14,15,18,18,26,10)
    elif i==3:
        line(2,29,2,6,14,6,18,10,33,10,33,29,2,29)
        line(3,15,32,15)
    elif i==4:
        rect(2,4,34,31);line(3,27,14,16,20,22,25,17,34,26)
        d.ellipse((65,26,82,43),fill=fg)
    elif i==5:
        d.ellipse((25,25,83,83),outline=fg,width=6)
        for j in range(8):
            a=j*math.pi/4
            d.line((54+37*math.sin(a),54+37*math.cos(a),54+49*math.sin(a),54+49*math.cos(a)),fg,6)
    elif i==6:
        d.arc((13,13,95,95),-130,170,fg,7)
        line(2,18,4,25,11,23)
    elif i==7:
        d.arc((12,13,96,97),-56,236,fg,7)
        line(18,0,18,19)
    return im.resize((30,30),Image.Resampling.LANCZOS)

def menu(state):
    im=Image.new('RGB',(360,450),BG)
    d=header(im,'主菜单','TERMINAL   /   HOME','SYS. 01')
    for i,(title,sub) in enumerate(zip(('干员','设置','设备','文件','扩列图','亮度'),('OPERATOR','SYSTEM','DEVICE','FILES','GALLERY','LIGHT'))):
        row,col=divmod(i,3)
        x=15+col*112;y=78+row*110
        active=state.focus==i
        color=INK if active else TEXT
        d.rectangle((x,y,x+104,y+102),PAPER if active else CELL)
        d.rectangle((x,y,x+104,y+3),BLUE if active else EDGE)
        label(d,x+94,y+16,'%02d'%(i+1),11,'#527181' if active else SOFT,MONO,align='r')
        a=icon(i,color)
        im.paste(a,(x+10,y+13),a)
        label(d,x+11,y+63,title,18,color,BOLD)
        label(d,x+12,y+86,sub,11,'#265366' if active else SOFT,MONO)
        if active:d.polygon([(x+92,y+102),(x+104,y+102),(x+104,y+90)],'#089aca')
    bright=state.options[0]
    d.rectangle((15,298,344,337),CELL)
    label(d,25,317,'亮度',14,TEXT,BOLD)
    for i in range(9):
        d.rectangle((68+i*25,311,89+i*25,323),BLUE if i<bright else EDGE)
    label(d,333,317,str(bright)+'/9',14,GOLD if state.editing else TEXT,MONO,align='r')
    for j,txt in enumerate(('重启程序','关机')):
        x=15+168*j
        active=state.focus==j+6
        d.rectangle((x,349,x+161,398),(ALERT if j else PAPER) if active else CELL)
        a=icon(j+6,INK if active else (ALERT if j else TEXT)).resize((21,21),Image.Resampling.LANCZOS)
        im.paste(a,(x+17,363),a)
        label(d,x+51,373,txt,16,INK if active else (ALERT if j else TEXT),BOLD)
    if state.editing:hint(d,428,'1 / 2  调亮度','编辑中','4  退出')
    else:hint(d,428)
    return im

def settings(s):
    im=Image.new('RGB',(360,640),BG)
    d=header(im,'设备设置','SYSTEM   /   PREFERENCES','SYS. 02')
    values=(s.options[2],s.options[1],s.options[3])
    for i,title in enumerate(SLOTS):
        y=78+i*52+(8 if i>=3 else 0)+(8 if i>=6 else 0)+(42 if i==8 else 0)
        active=i==s.focus
        ink=INK if active else TEXT
        d.rectangle((14,y,345,y+46),PAPER if active else CELL)
        if active:d.rectangle((14,y,18,y+46),'#03bfe9')
        label(d,28,y+22,title,16,ink,BOLD if active else REG)
        if i in (0,1,2,7):
            on=bool(s.flags&(1<<i)) if i<3 else s.eco
            c=('#046689' if active else BLUE) if on else ('#59707d' if active else SOFT)
            label(d,282,y+23,'开启' if on else '关闭',13,c,BOLD,align='r')
            d.rectangle((296,y+15,330,y+30),c)
            a=315 if on else 298
            d.rectangle((a,y+17,a+13,y+28),PAPER if active else INK)
        elif 3<=i<=5:
            opts=OPTIONS[i-3]
            v=s.choice if active and s.editing else values[i-3]
            label(d,315,y+22,opts[min(v,len(opts)-1)],15,ink,REG,align='r')
            arrow(d,324,y+23,ink)
        elif i==6:
            label(d,313,y+23,'锐度 · 对比度 · 白平衡',12,'#275468' if active else SOFT,align='r')
            arrow(d,324,y+23,ink)
        else:arrow(d,326,y+23,ink,-1)
    label(d,22,531,'省电模式下视频最高 15 FPS，亮度最高 4 档。',13,SOFT)
    hint(d,619)
    if s.editing and s.focus in (3,4,5):
        opts=OPTIONS[s.focus-3]
        y=308-len(opts)*22
        d.rectangle((35,y-41,324,y+len(opts)*44+44),BG,outline=BLUE,width=2)
        label(d,52,y-19,SLOTS[s.focus],15,BLUE,BOLD)
        for j,txt in enumerate(opts):
            yy=y+j*44
            d.rectangle((44,yy,315,yy+40),PAPER if j==s.choice else CELL)
            label(d,59,yy+21,txt,15,INK if j==s.choice else TEXT)
            if j==s.choice:arrow(d,293,yy+21,INK)
        label(d,53,y+len(opts)*44+21,'3  确认选择             4  取消',13,SOFT)
    return im

def calibrate(s):
    im=Image.new('RGB',(360,348),BG)
    d=header(im,'屏幕校准','DISPLAY   /   LIVE PREVIEW','RGB')
    for i,title in enumerate(NAMES):
        y=77+i*58
        focus=s.focus==i
        editing=focus and s.editing
        color=INK if focus else TEXT
        d.rectangle((14,y,345,y+52),PAPER if focus else CELL)
        if focus:d.rectangle((14,y,18,y+52),GOLD if editing else BLUE)
        label(d,27,y+16,title,15,color,BOLD)
        label(d,332,y+16,display_value(i,s.picture[i]),14,color,BOLD,align='r')
        for j in range(-LIMIT[i],LIMIT[i]+1):
            x=28+round(302*(j+LIMIT[i])/(2*LIMIT[i]))
            h=6 if not j else 3
            d.line((x,y+39-h,x,y+39+h),'#788a98',1)
        x=round(179+151*s.picture[i]/LIMIT[i])
        c='#087c9d' if focus else BLUE
        d.line((179,y+39,x,y+39),c,3)
        d.rectangle((x-3,y+32,x+3,y+46),c)
    for j,txt in enumerate(('恢复默认','返回')):
        x=14+169*j
        on=s.focus==j+3
        d.rectangle((x,256,x+162,297),PAPER if on else CELL)
        label(d,x+81,276,txt,15,INK if on else TEXT,BOLD,align='c')
    if s.editing:hint(d,327,'1 / 2  调节','3  保存','4  撤销')
    else:hint(d,327,'1 / 2  选择','3  调节','4  返回')
    return im


def device_page(s,chip=Chip.F1C200S):
    im=Image.new('RGB',(360,640),BG)
    d=header(im,'设备信息','SYSTEM   /   DIAGNOSTICS','SYS. 03')
    d.bitmap((192,82),mark(144),fill='#24313b')
    label(d,18,110,'EPASS',34,TEXT,NARROW)
    label(d,20,149,chip.name,24,BLUE,MONO)
    label(d,20,188,'电脑模拟环境',14,SOFT)
    rows=(('处理器','ARM926EJ-S'),('显示尺寸','360 × 640'),('应用版本','a2.1_d8b0d53'),
          ('校验码','668DB5CC'),('存储卡','已挂载' if s.sd else '未插入'),('显示模式','省电' if s.eco else '标准'))
    for n,(title,value) in enumerate(rows):
        y=246+n*45
        d.line((18,y-22,341,y-22),EDGE)
        label(d,21,y,title,15,SOFT)
        label(d,340,y,value,16,TEXT,MONO if n<4 else BOLD,align='r')
    label(d,18,520,'模拟器仅供预览，不会格式化真实存储卡。',13,SOFT)
    for j,txt in enumerate(('格式化 SD 卡','返回')):
        x=14+169*j
        on=s.focus==j
        d.rectangle((x,547,x+162,591),(PAPER if j else ALERT) if on else CELL)
        label(d,x+81,568,txt,15,INK if on else TEXT,BOLD,align='c')
    hint(d,619)
    return im

def file_page(s):
    path,start,count,cells=s.files or ('',0,0,())
    im=Image.new('RGB',(360,640),BG)
    d=header(im,'文件浏览','STORAGE   /   FILES',f'{max(s.focus+1,0):02} / {count:02}')
    label(d,18,91,path,15,BLUE,MONO,324)
    for j,filename in enumerate(cells):
        file=filename[3:]
        i=start+j
        y=113+j*51
        on=s.focus==i
        d.rectangle((15,y,344,y+46),PAPER if on else CELL)
        kind='DIR' if filename.startswith('\uf07b') else 'FILE'
        label(d,27,y+22,'UP' if i==0 else kind,12,'#087997' if on else BLUE,MONO)
        label(d,76,y+22,'返回上级' if i==0 else file,15,INK if on else TEXT,REG,249)
    if s.editing:hint(d,619,'1 / 2  移动','3  打开','4  退出选择')
    else:hint(d,619,'只读浏览','3  开始选择','4  返回')
    return im

def empty_gallery():
    im=Image.new('RGB',(360,640),BG)
    d=header(im,'扩列图','MEDIA   /   GALLERY','00')
    d.bitmap((100,136),mark(160),fill=EDGE)
    label(d,180,354,'暂无扩列图',22,TEXT,BOLD,align='c')
    label(d,180,398,'将图片放在 app/dispimg 中',15,SOFT,align='c')
    label(d,180,423,'重启程序后即可查看',15,SOFT,align='c')
    hint(d,619,'','','4  返回')
    return im

def warning(s):
    im=Image.new('RGB',(360,104),BG)
    d=ImageDraw.Draw(im)
    d.rectangle((0,0,5,103),GOLD)
    title,desc=s.warning or ('设备提示','')
    label(d,18,22,title,18,GOLD,BOLD,238)
    label(d,342,22,'4  返回',13,SOFT,REG,align='r')
    lines=[desc]
    if len(desc)>21:lines=[desc[:21],desc[21:]]
    for j,line in enumerate(lines):label(d,18,55+j*21,line,14,TEXT,REG,324)
    return im

class Terminal:
    def __init__(self,items,chip=Chip.F1C200S):
        self.chip=chip
        self.items=items
        self.thumbs=OrderedDict()
        self.rows=OrderedDict()
        self.last_key=None
        self.sheet=self.old=None
        self.scene=3
        self.change=0.
        self.effect='open'
        self.from_page=0
        self.duration=0.
        self.start_y=self.dest_y=self.y=640
        self.focus=0
        self.page=0
        self.row_start=self.row_end=self.row_y=79
        self.row_time=-2.
        self.fallback=None
        self.last_stamp=None
        self.last_frame=None
        self.motion=False
        self.cell=(-1,False)
        self.battery_due=0
    def card(self,n,on,playing):
        key=(n,on,playing)
        if key in self.rows:
            self.rows.move_to_end(key)
            return self.rows[key]
        e=self.items[n]
        overlay=e.get('overlay')
        info=overlay.get('options') if isinstance(overlay,dict) else {}
        if not isinstance(info,dict):info={}
        im=Image.new('RGB',(322,74),PAPER if on else CELL)
        d=ImageDraw.Draw(im)
        c=INK if on else TEXT
        accent='#03678a' if on else BLUE
        muted='#435865' if on else SOFT
        try:
            if n in self.thumbs:
                im.paste(self.thumbs[n],(0,-2),self.mask)
            else:
                a=asset(e['folder'],e.get('icon'))
                if not a:raise ValueError()
                self.load_thumb(im,a,n)
        except (ValueError,OSError,Image.DecompressionBombError):
            d.rectangle((0,0,67,74),'#323f4b')
            d.bitmap((5,7),mark(58),fill=SOFT)
        label(d,84,16,caption(e['name']) or ('干员 %03d'%(n+1)),18,c,BOLD,164)
        title=caption(info.get('operator_name'))
        code=caption(info.get('operator_code'))
        if title and code.startswith('ARKNIGHTS - '):code=code[12:]
        line='   /   '.join(filter(None,(title,code))) or ('OPERATOR    %03d'%(n+1))
        label(d,84,39,line,12,accent,MONO,224)
        desc=caption(e.get('description')).split('\n')[0]
        if not desc or desc.startswith('(1.4转换)'):
            desc=('入场动画  ·  ' if e.get('start') else '')+'循环播放'
            if overlay:desc+='  ·  干员信息层'
        label(d,84,59,desc,12,muted,REG,222)
        if playing:
            for x,h in ((0,4),(4,9),(8,6)):d.rectangle((256+x,21-h,257+x,21),accent)
            label(d,272,16,'播放中',11,accent,BOLD)
        else:label(d,306,16,'%03d'%(n+1),12,muted,MONO,align='r')
        self.rows[key]=im
        if len(self.rows)>12:self.rows.popitem(last=False)
        return im
    def load_thumb(self,im,a,n):
        with Image.open(a) as src:
            src.draft('RGB',(96,96))
            pic=ImageOps.fit(src.convert('RGBA'),(78,78),Image.Resampling.BILINEAR)
            mask=Image.new('L',pic.size)
            ImageDraw.Draw(mask).polygon([(0,0),(77,0),(66,77),(0,77)],255)
            back=Image.new('RGB',pic.size,'#364454')
            back.paste(pic,(0,0),pic)
            im.paste(back,(0,-2),mask)
            self.mask=mask
            self.thumbs[n]=back
            if len(self.thumbs)>9:self.thumbs.popitem(last=False)
    def roster(self,s,page):
        count=len(self.items)
        im=Image.new('RGB',(360,390),BG)
        d=header(im,'干员档案','PERSONNEL   /   ROSTER',f'{page+1:02} / {(count+2)//3:02}')
        for j in range(3):
            n=page*3+j
            y=76+80*j
            if n>=count:
                d.rectangle((18,y,339,y+73),'#171e25')
                hatch(d,26,y+8,5)
                continue
            im.paste(self.card(n,s.focus==n,s.index==n),(21,y))
        active=s.focus==count
        d.rectangle((21,318,342,352),PAPER if active else CELL)
        label(d,34,335,'主菜单',15,INK if active else TEXT,BOLD)
        label(d,300,335,'HOME',12,'#087997' if active else SOFT,MONO,align='r')
        arrow(d,321,335,INK if active else TEXT,-1)
        hint(d,374,'1 / 2  选择','3  确认','4  返回')
        return im
    def screen(self,s,scene,page,pic):
        if scene==0:return menu(s)
        if scene==1:return self.roster(s,page)
        if scene==2:return device_page(s,self.chip)
        if scene==3:return None
        if scene==4:return pic if pic is not None else empty_gallery()
        if scene==5:return file_page(s)
        if scene==6:return settings(s)
        if scene==7:return warning(s)
        return calibrate(s)
    def composite(self,video,s,now,pic=None):
        scene=8 if s.calibrate else s.scene
        has_header=scene in (0,1,2,5,6,8) or (scene==4 and pic is None)
        if has_header and now>=self.battery_due:
            self.cell=battery_state()
            self.battery_due=now+5
        page=self.page
        if scene==1 and s.focus<len(self.items):page=s.focus//3
        key=(scene,s.focus,s.editing,s.choice,s.options,s.picture,s.eco,s.flags,s.index,s.files,s.warning,id(pic),s.sd,self.cell if has_header else None)
        if key!=self.last_key:
            going=scene!=self.scene
            flip=scene==1 and page!=self.page
            if going or flip:
                self.old=self.sheet
                self.from_page=self.page
                self.start_y=self.y
                self.dest_y=640-HEIGHT[scene]
                self.change=now
                self.effect='page' if flip and not going else 'open' if self.scene==3 else 'close' if scene==3 else 'slide'
                self.duration=0 if s.eco else (.14 if self.effect=='page' else .192)
                if scene in (4,7) or self.scene==7:self.duration=0
            if scene==1 and (going or self.focus!=s.focus):
                self.row_end=335 if s.focus==len(self.items) else 113+80*(s.focus%3)
                self.row_time=now if not (s.eco or going or flip) else now-1
                self.row_start=self.row_y
            self.focus=s.focus
            self.page=page
            self.scene=scene
            self.sheet=self.screen(s,scene,page,pic)
            if has_header:draw_battery(self.sheet,self.cell)
            self.last_key=key
        t=1 if not self.duration else ease((now-self.change)/self.duration)
        self.y=round(self.start_y+(self.dest_y-self.start_y)*t)
        rt=1 if scene!=1 else ease((now-self.row_time)/.155)
        self.row_y=round(self.row_start+(self.row_end-self.row_start)*rt)
        self.motion=t<1 or rt<1
        if t>=1:self.old=None
        sheet=self.sheet
        if scene==3 and self.old is None:return video
        stamp=(id(video) if self.y or self.motion else 0,key,self.y,self.row_y,round(360*t),round(155*rt))
        if stamp==self.last_stamp:return self.last_frame
        self.last_stamp=stamp
        self.video_ref=video
        if scene==1:
            sheet=sheet.copy()
            r=ImageDraw.Draw(sheet)
            y=self.row_y
            size=15 if self.focus==len(self.items) else 31
            r.rectangle((11,y-size,15,y+size),BLUE)
            r.polygon(((15,y-5),(20,y),(15,y+5)),fill=BLUE)
            if self.focus<len(self.items):
                j=self.focus%3
                row=76+j*80
                if rt<1:
                    card=self.card(self.focus,True,s.index==self.focus)
                    shift=round(10*(1-rt))
                    r.rectangle((21,row,342,row+73),CELL)
                    sheet.paste(card,(21+shift,row))
                r.line((21,row+73,21+round(321*rt),row+73),BLUE,2)
        if t>=1 and self.y==0:
            frame=sheet
        else:
            frame=video.copy()
            if t<1 and self.old is not None:
                if self.effect=='close':frame.paste(self.old,(0,self.y))
                elif self.effect=='page':
                    direction=1 if page>self.from_page else -1
                    frame.paste(sheet,(0,self.y))
                    delta=round(360*t)
                    frame.paste(self.old.crop((0,73,360,314)),(-direction*delta,self.y+73))
                    frame.paste(sheet.crop((0,73,360,314)),(direction*(360-delta),self.y+73))
                elif self.effect=='slide':
                    frame.paste(self.old,(round(-360*t),640-self.old.height))
                    frame.paste(sheet,(round(360*(1-t)),self.dest_y))
            elif sheet is not None:frame.paste(sheet,(0,self.y))
        self.last_frame=frame
        return frame

