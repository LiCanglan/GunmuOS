"""Picture settings for the four-key front end. The factory transform is identity."""
from functools import lru_cache
import json,logging,os
from PIL import Image,ImageFilter

NAMES=('屏幕锐度','对比度','白平衡')
DEFAULT=(0,0,0)
LIMIT=(5,10,6)
def display_value(n,v):
    if n==0:return '原始' if not v else ('柔化 ' if v<0 else '锐化 ')+str(abs(v))
    if n==1:return f'{100+v*4}%'
    return '中性' if v==0 else ('偏冷 ' if v<0 else '偏暖 ')+str(abs(v))

class Calibration:
    def __init__(self,path):
        self.path=path
        self.value=DEFAULT
        self.page=False
        self.anchor=None
        self.row=0
        self.editing=False
        self.draft=DEFAULT
        try:
            record=json.loads(path.read_text(encoding='utf-8'))
            if record.get('version')==1:
                values=tuple(record[k] for k in ('sharpness','contrast','balance'))
                if all(type(v) is int and -m<=v<=m for v,m in zip(values,LIMIT)):
                    self.value=values
        except (OSError,ValueError,KeyError,TypeError,AttributeError):pass
    @property
    def current(self):return self.draft if self.editing else self.value
    def commit(self,values):
        data=dict(zip(('sharpness','contrast','balance'),values),version=1)
        tmp=self.path.with_suffix(f'.{os.getpid()}.tmp')
        try:
            tmp.write_text(json.dumps(data,indent=2),encoding='utf-8')
            tmp.replace(self.path)
        except OSError:
            logging.exception('Picture settings')
            return '保存失败，请检查目录'
        self.value=values
        return '已保存'
    def leave(self):
        self.editing=False
        self.page=False
        self.anchor=None
    def adjust(self,key):
        if key==5:
            if self.editing:self.editing=False
            else:self.page=False
        elif key in (2,3):
            delta=1 if key==3 else -1
            if not self.editing:self.row=(self.row+delta)%5
            else:
                vals=list(self.draft)
                i=self.row
                vals[i]=max(-LIMIT[i],min(LIMIT[i],vals[i]+delta))
                self.draft=tuple(vals)
        elif key==4:
            if self.row==4:self.page=False
            elif self.row==3:return self.commit(DEFAULT)
            elif self.editing:
                self.editing=False
                return self.commit(self.draft)
            else:
                self.draft=self.value
                self.editing=True
    def route(self,d,key,slot,editing):
        # Slot 6 sits between USB mode and the Eco switch. The firmware
        # retains focus at the slot used to enter the extra row.
        if self.page:
            d.notice=self.adjust(key)
            return True
        if self.anchor is not None:
            if key in (2,3):
                stay=(key==2 and self.anchor==5) or (key==3 and self.anchor==7)
                self.anchor=None
                return stay
            if key==4:
                self.page=True
                self.row=0
                return True
            self.leave()
            return False
        if not editing and ((slot==5 and key==3) or (slot==7 and key==2)):
            self.anchor=slot
            return True
        return False

@lru_cache(maxsize=32)
def levels(level,contrast,balance):
    gain=(40,52,66,82,100,104,108,112,116,120)[min(9,max(0,level))]
    gains=(100+min(balance,0)*3,100-abs(balance),100-max(balance,0)*3)
    table=[]
    for g in gains:
        for v in range(256):
            value=((v-128)*(100+contrast*4)+12800)*g*gain
            table.append(min(255,max(0,(value+500000)//1000000)))
    return table

@lru_cache(maxsize=10)
def kernel(k):
    return ImageFilter.Kernel((3,3),(0,-k,0,-k,20+4*k,-k,0,-k,0),20)
class Picture:
    def __init__(self):
        self.prev=self.last=None
        self.sharp=0
    def detail(self,src,value):
        if not value:return src
        if self.prev is not src or self.sharp!=value:
            self.last=src.filter(kernel(value))
            self.prev=src
            self.sharp=value
        return self.last
    def grade(self,src,state):
        _,contrast,balance=state.picture
        if state.level==4 and not contrast and not balance:return src
        return src.point(levels(state.level,contrast,balance))
