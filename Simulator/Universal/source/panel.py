"""Four controls and a separate FEL key and power switch. FEL is handled by the power-on controller, never by LVGL."""
from media import font
from chip import Chip
from PIL import Image, ImageDraw
from functools import lru_cache
from glyphs import label as glyph_label
W,H=482,748
X,Y=99,72
KX,KY,KW,KH,STEP=12,89,69,88,110
SCALE=3
BG='#10171b'
BODY='#263337'
INK='#edf5f7'
AMBER='#ffb54c'
CHIP=9
CHIP_X,CHIP_Y,CHIP_W,CHIP_H=84,13,77,36
USB=8
USB_X,USB_Y,USB_W,USB_H=164,13,147,36
def xy(i):
    if i==CHIP:return CHIP_X,CHIP_Y
    return (USB_X,USB_Y) if i==USB else (KX,KY+(i-2)*STEP)
def hit(x,y):
    if CHIP_X<=x<CHIP_X+CHIP_W and CHIP_Y<=y<CHIP_Y+CHIP_H:return CHIP
    if USB_X<=x<USB_X+USB_W and USB_Y<=y<USB_Y+USB_H:return USB
    for k in range(2,8):
        a,b=xy(k)
        if a-5<=x<a+KW+4 and b-4<=y<b+KH+4:return k
    return 0
def painter(w,h,bg):
    s=SCALE
    im=Image.new('RGB',(w*s,h*s),bg)
    d=ImageDraw.Draw(im)
    def box(x,y,x2,y2,r,fill,edge=None,bw=1):
        d.rounded_rectangle(tuple(round(v*s) for v in (x,y,x2,y2)),round(r*s),fill,edge,max(1,round(bw*s)))
    def line(pts,c,width):
        d.line([(round(a*s),round(b*s)) for a,b in pts],c,round(width*s),joint='curve')
    def label(x,y,t,c,size,face='msyhbd.ttc',a='c'):
        glyph_label(d,round(x*s),round(y*s),t,round(size*s),c,face,align=a)
    return im,d,box,line,label
def key_image(k,mode):
    im,d,box,line,label=painter(KW,KH,BODY)
    on=mode==2
    hot=mode==1
    accent=k==4
    bootkey=k==6
    delta=3 if on else 0
    if k==7:
        idle=mode==3
        c='#8ff3c0' if hot or on else '#93aaa9' if idle else '#72e5ac'
        box(6,4,63,80,9,'#10191b','#5c7976' if hot else '#46595b')
        box(9,6+delta,60,75+delta,7,'#283c3f' if hot else '#1b2a2e','#537074' if hot or on else '#334448')
        y=26+delta
        d.arc(((34-10)*SCALE,(y-10)*SCALE,(34+10)*SCALE,(y+10)*SCALE),-54,234,fill=c,width=7)
        line([(34,y-13),(34,y-1)],c,2.6)
        label(34,49+delta,'电源',c,13)
        label(34,65+delta,'P','#a8bfc2',12,'consolab.ttf')
    elif bootkey:
        box(6,10,63,78,8,'#192528','#68defd' if hot or on else '#465759')
        box(14,16,55,31,5,'#0f1819','#4b5a5e')
        box(18,19,51,27,2,'#74ff86' if on else '#6cdaf0' if hot else '#516e78')
        label(34,45,'FEL','#76e2fc',14,'consolab.ttf')
        label(34,63,'烧录','#a7b7bb',12,'msyh.ttc')
    else:
        box(0,0,68,87,11,'#0d1518','#445458')
        box(3,3,65,83,9,'#815828' if accent else '#1b2327')
        c=('#e7a144' if on else '#ffca7d' if hot else AMBER) if accent else ('#314a52' if on else '#526972' if hot else '#3d4e56')
        edge='#ffdc9c' if accent else '#677e84' if not on else '#58ceec'
        box(3,3+delta,65,78+delta,8,c,edge)
        col='#28221a' if accent else INK
        y=22+delta
        if k in (2,3):
            v=1 if k==2 else -1
            line([(24,y+v*5),(34,y-v*5),(44,y+v*5)],col,2.7)
        if k==4:line([(24,y),(31,y+7),(45,y-7)],col,2.8)
        if k==5:
            line([(32,y-7),(25,y),(32,y+7)],col,2.6)
            line([(26,y),(42,y),(45,y-4),(45,y-9)],col,2.6)
        label(34,45+delta,('上一项','下一项','确认','返回')[k-2],col,14)
        label(34,65+delta,str(k-1),'#725027' if accent else '#c0d2d6',12,'consolab.ttf')
    return im.resize((KW,KH),Image.Resampling.LANCZOS)
key=lru_cache(maxsize=20)(key_image)
@lru_cache(maxsize=1)
def body():
    im,d,box,line,label=painter(W,H,BG)
    box(2,2,W-3,H-3,18,'#172123','#4e6163')
    box(5,5,W-6,H-7,15,BODY,'#324346')
    box(X-13,Y-13,X+372,Y+652,10,'#0b1012','#526367',1)
    box(X-3,Y-3,X+362,Y+642,3,'#0c1012','#344348')
    for x in (23,W-23):
        box(x-6,H-22,x+6,H-10,6,'#59696b','#151f22')
        line([(x-3,H-14),(x+3,H-18)],'#20292c',1.5)
    for j in range(4):
        y=KY+j*STEP+24
        box(4,y,10,y+35,2,'#8c9a96','#172225')
    line([(23,520),(69,520)],'#465759',1)
    im=im.resize((W,H),Image.Resampling.LANCZOS)
    return im
@lru_cache(maxsize=24)
def indicator(text,eco):
    im,d,box,line,label=painter(148,34,BODY)
    if eco:label(8,17,'省电','#94ebc4',12,'msyhbd.ttc','l')
    label(143,17,text,'#dde8eb',13,'msyh.ttc','r')
    return im.resize((148,34),Image.Resampling.LANCZOS)
@lru_cache(maxsize=28)
def usb_button(state,mode):
    im,d,box,line,label=painter(USB_W,USB_H,BODY)
    hot,down=mode==1,mode==2
    text,col={
        'open':('连接 USB','#9bd4e4'),
        'armed':('USB 已接线','#82d2ed'),
        'starting':('USB 连接中','#ecbd72'),
        'connected':('断开 USB','#73ecab'),
        'mtp':('断开 MTP','#73ecab'),
        'web':('断开网页','#73ecab'),
        'transfer':('USB 写入中','#ffbf61'),
        'closing':('USB 断开中','#a4b3b8'),
        'retry':('重连 USB','#ff9f87'),
        'saved':('重连 USB','#9bd4e4')
    }[state]
    y=19 if down else 17
    box(1,1,145,35,9,'#121c20','#3a4b50')
    box(2,y-15,144,y+15,8,'#1b292e' if down else '#30494e' if hot else '#19272b',
        col if hot or down or state in ('connected','mtp') else '#476168')
    # USB trident, label and shortcut stay outside the simulated LCD.
    line([(14,y),(33,y)],col,1.7)
    line([(19,y),(24,y-6),(29,y-6)],col,1.6)
    line([(21,y),(26,y+6),(30,y+6)],col,1.6)
    box(11,y-2.8,16.6,y+2.8,3,col)
    box(27,y-8,31,y-4,2,col)
    box(28,y+4,32,y+8,.3,col)
    d.polygon([(SCALE*x,SCALE*(y+dy)) for x,dy in ((32,-3),(37,0),(32,3))],fill=col)
    label(76,y,text,col,12)
    box(116,y-9,135,y+9,4,'#121d21','#496065')
    label(125.5,y,'U','#c5d4d6',12,'consolab.ttf')
    return im.resize((USB_W,USB_H),Image.Resampling.LANCZOS)

@lru_cache(maxsize=4)
def chip_button(chip,hot):
    im,d,box,line,label=painter(CHIP_W,CHIP_H,BODY)
    c='#82deef' if chip is Chip.F1C200S else '#ffcb7f'
    box(1,1,75,35,9,'#121c20','#3a4b50')
    box(2,2,74,32,8,'#30494e' if hot else '#19272b',c if hot else '#476168')
    label(32,18,chip.name,c,13,'consolab.ttf')
    line([(61,16),(65,20),(69,16)],c,1.65)
    return im.resize((CHIP_W,CHIP_H),Image.Resampling.LANCZOS)

@lru_cache(maxsize=8)
def surround(status,eco,hover,down,off,usb,chip=Chip.F1C200S):
    im=body().copy()
    im.paste(chip_button(chip,hover==CHIP),xy(CHIP))
    im.paste(usb_button(usb,2 if down==USB else 1 if hover==USB else 0),xy(USB))
    im.paste(indicator(status,eco),(313,13))
    for k in range(2,8):im.paste(key(k,2 if down==k else 1 if hover==k else 3 if k==7 and off else 0),xy(k))
    return im
@lru_cache(maxsize=12)
def frame_rate(value):
    im,d,box,line,label=painter(72,32,BODY)
    label(4,17,'FPS','#c4d6da',14,'consolab.ttf','l')
    label(65,16,'--' if value is None else str(value),'#83ff75',23,'consolab.ttf','r')
    return im.resize((72,32),Image.Resampling.LANCZOS)
def frame(screen,status,eco=False,hover=0,down=0,fps=None,off=False,usb="open",chip=Chip.F1C200S):
    im=surround(status,eco,hover,down,off,usb,chip).copy()
    if status:im.paste(frame_rate(fps),(10,14))
    im.paste(screen,(X,Y))
    return im