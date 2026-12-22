"""Render CJK labels and user-provided names with a paged 16px bitmap fallback."""
from functools import lru_cache
from pathlib import Path
import mmap,os,struct,unicodedata
from PIL import Image,ImageFont
from device import RES

FOLDER=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
REG='msyh.ttc'
BOLD='msyhbd.ttc'
MONO='consolab.ttf'
NARROW='arialnb.ttf'
@lru_cache(maxsize=40)
def face(name,size):
    try:return ImageFont.truetype(str(FOLDER/name),size,layout_engine=ImageFont.Layout.BASIC)
    except OSError:return ImageFont.load_default(size)

@lru_cache(maxsize=12)
def covers(name):
    # Read only the Unicode mapping, without holding font outlines in Python.
    try:
        with (FOLDER/name).open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as data:
            u=lambda i:struct.unpack_from('>H',data,i)[0]
            v=lambda i:struct.unpack_from('>I',data,i)[0]
            base=v(12) if data[:4]==b'ttcf' else 0
            t=next(v(i+8) for i in range(base+12,base+12+u(base+4)*16,16) if data[i:i+4]==b'cmap')
            maps=[t+v(j+4) for j in range(t+4,t+4+8*u(t+2),8) if u(j)==0 or (u(j)==3 and u(j+2) in (1,10))]
            ranges=[]
            for sub in maps:
                if u(sub)==12:
                    ranges.extend((v(j),v(j+4)) for j in range(sub+16,sub+16+12*v(sub+12),12))
                elif u(sub)==4:
                    count=u(sub+6)//2
                    ranges.extend((u(sub+16+2*count+2*i),u(sub+14+2*i)) for i in range(count))
            return tuple(ranges)
    except (OSError,StopIteration,struct.error,ValueError):return ()

@lru_cache(maxsize=1)
def table():
    with (RES/'rom/font/terminal.fnt').open('rb') as f:
        return mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ)
def offset(code):
    t=table()
    block=struct.unpack_from('<I',t,code//256*4)[0]
    return block+33*(code%256) if block else 0

@lru_cache(maxsize=1024)
def has(name,ch):
    cp=ord(ch)
    if not any(a<=cp<=b for a,b in covers(name)):return False
    # Format 4 ranges can include unused code points.
    f=face(name,16)
    return cp<127 or bytes(f.getmask(ch))!=bytes(f.getmask('\U0010ffff'))

@lru_cache(maxsize=256)
def bitmap(cp,px):
    a=offset(cp)
    bits=table()
    w=bits[a] if a else 0
    if not w:return None
    image=Image.frombytes('1',(w,16),bits[a+1:a+1+w*2]).convert('L')
    if px!=16:image=image.resize((round(px*w/16),px),Image.Resampling.LANCZOS)
    return image

@lru_cache(maxsize=768)
def shape(text,px,name,limit):
    out=[]
    width=0
    for ch in text.replace('\n',' ').replace('\r',''):
        if ch in ('\ufe0f','\ufe0e','\u200d') or unicodedata.category(ch)=='Cc':continue
        if has(name,ch):
            f=name
            size=round(face(name,px).getlength(ch))
        elif name!=REG and has(REG,ch):
            f=REG
            size=round(face(REG,px).getlength(ch))
        elif ord(ch)>65535 and (found:=next((n for n in ('simsunb.ttf','SimsunExtG.ttf','mingliub.ttc','seguisym.ttf') if has(n,ch)),None)):
            f=found
            size=round(face(f,px).getlength(ch))
        else:
            f=None
            im=bitmap(ord(ch),px)
            if im is None:
                f=MONO
                ch=f'U+{ord(ch):04X}'
                size=round(face(f,px).getlength(ch))
            else:size=im.width
        if limit and width+size>limit:
            extra=round(face(REG,px).getlength('…'))
            while out and width+extra>limit:
                width-=out.pop()[2]
            out.append((REG,'…',extra))
            width+=extra
            break
        out.append((f,ch,size))
        width+=size
    runs=[]
    for f,ch,w in out:
        if f and runs and runs[-1][0]==f:
            a,b,c=runs[-1]
            runs[-1]=(f,b+ch,c+w)
        else:runs.append((f,ch,w))
    return width,runs

def label(draw,x,y,s,px=14,color='#edf0f2',name=REG,limit=0,align='l'):
    width,parts=shape(str(s)[:500],px,name,limit)
    x=round(x-(width if align=='r' else width*.5 if align=='c' else 0))
    for f,part,w in parts:
        if f:draw.text((x,y),part,font=face(f,px),anchor='lm',fill=color)
        else:draw.bitmap((x,y-px//2),bitmap(ord(part),px),fill=color)
        x+=w
    return width
