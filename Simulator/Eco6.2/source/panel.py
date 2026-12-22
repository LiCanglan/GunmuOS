"""Five physical left-side positions. FEL is not a runtime input."""
from media import font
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
def xy(i):return KX,KY+(i-2)*STEP
def hit(x,y):
    for k in range(2,6):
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
    disabled=k==6
    delta=3 if on else 0
    if disabled:
        box(6,10,63,78,8,'#192528','#465759')
        box(14,16,55,31,5,'#0f1819','#4b5a5e')
        box(18,19,51,27,2,'#414e51')
        label(34,45,'FEL','#b0c2c4',14,'consolab.ttf')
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
key=lru_cache(maxsize=14)(key_image)
@lru_cache(maxsize=1)
def body():
    im,d,box,line,label=painter(W,H,BG)
    box(2,2,W-3,H-3,18,'#172123','#4e6163')
    box(5,5,W-6,H-7,15,BODY,'#324346')
    box(X-13,Y-13,X+372,Y+652,10,'#0b1012','#526367',1)
    box(X-3,Y-3,X+362,Y+642,3,'#0c1012','#344348')
    line([(90,21),(90,40)],'#526569',1)
    label(100,31,'F1C200S','#c4d6da',14,'consolab.ttf','l')
    box(173,19,309,42,12,'#3e5053')
    box(174,18,308,40,11,'#10181a','#1e2a2d')
    box(178,22,304,36,8,'#070c0e')
    for x in (23,W-23):
        box(x-6,H-22,x+6,H-10,6,'#59696b','#151f22')
        line([(x-3,H-14),(x+3,H-18)],'#20292c',1.5)
    for j in range(4):
        y=KY+j*STEP+24
        box(4,y,10,y+35,2,'#8c9a96','#172225')
    line([(23,520),(69,520)],'#465759',1)
    im=im.resize((W,H),Image.Resampling.LANCZOS)
    im.paste(key(6,0),xy(6))
    return im
@lru_cache(maxsize=24)
def indicator(text,eco):
    im,d,box,line,label=painter(148,34,BODY)
    if eco:label(8,17,'省电','#94ebc4',12,'msyhbd.ttc','l')
    label(143,17,text,'#dde8eb',13,'msyh.ttc','r')
    return im.resize((148,34),Image.Resampling.LANCZOS)
@lru_cache(maxsize=3)
def surround(status,eco,hover,down):
    im=body().copy()
    im.paste(indicator(status,eco),(313,13))
    for k in range(2,6):im.paste(key(k,2 if down==k else 1 if hover==k else 0),xy(k))
    return im
@lru_cache(maxsize=12)
def frame_rate(value):
    im,d,box,line,label=painter(72,32,BODY)
    label(4,17,'FPS','#c4d6da',14,'consolab.ttf','l')
    label(65,16,'--' if value is None else str(value),'#83ff75',23,'consolab.ttf','r')
    return im.resize((72,32),Image.Resampling.LANCZOS)
def frame(screen,status,eco=False,hover=0,down=0,fps=None):
    im=surround(status,eco,hover,down).copy()
    im.paste(frame_rate(fps),(14,14))
    im.paste(screen,(X,Y))
    return im