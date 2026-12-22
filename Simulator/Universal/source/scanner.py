"""Read-only MTP volumes for Eco 5's ARM prts_operator_scan_assets routine."""
from pathlib import Path
import math,struct,re,json
from device import Sim,RES,P,R,pack,UC_HOOK_CODE,BX,asset
from PIL import Image

def scanner_config(raw):
    """Present the shared v2 fields to the v1 ARM parser, only in memory."""
    try:
        doc=json.loads(raw.decode('utf-8-sig'))
        if isinstance(doc,dict) and type(doc.get('version')) is int and doc['version']==2:
            # The old parser only accepts schema 1. It still validates the UUID,
            # screen, required files and overlay, just as for a native v1 asset.
            doc['version']=1
            normalized=json.dumps(doc,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
            if len(normalized)<=256000:return normalized
    except (ValueError,RecursionError):
        pass
    return raw

class Scanner(Sim):
    def __init__(self):
        super().__init__((RES/'eco.elf').read_bytes())
        self.items=[]
        self.errors=[]
        self.warnings=[]
        self.dirent=self.alloc(320)
        self.chars=self.alloc(1024)
        table=self.chars+256
        flags=lambda i: (0x400 if chr(i).isascii() and chr(i).isalpha() else 0)|(0x1000 if chr(i) in '0123456789ABCDEFabcdef' else 0)
        self.w(self.chars,pack(table))
        self.w(table,b''.join(struct.pack('<H',flags(i)) for i in range(256)))
        self.lower=self.alloc(1600)
        self.w(self.lower,pack(self.lower+544))
        self.w(self.lower+544,pack(*(i+32 if 65<=i<=90 else i for i in range(256))))
        self.w(0x29b74,BX)
        self.m.hook_add(UC_HOOK_CODE,self.picture,begin=0x29b74,end=0x29b74)
        self.w(0x13f88,BX)
        self.m.hook_add(UC_HOOK_CODE,self.log,begin=0x13f88,end=0x13f88)
        self.w(P+0x3a008,pack(0,0))
    def picture(self,m,pc,size,data):
        path,w,h,c=[m.reg_read(x) for x in R[:4]]
        ret=0
        f=self.local(path)
        if f:
            try:
                with Image.open(f) as im:
                    im.verify()
                    for a,v in zip((w,h,c),(im.width,im.height,len(im.getbands()))):
                        if a:self.w(a,pack(v))
                    ret=self.alloc(16)
            except (ValueError,OSError,Image.DecompressionBombError):pass
        m.reg_write(R[0],ret)
    def log(self,m,pc,size,data):
        _,p,msg,warning=[m.reg_read(x) for x in R[:4]]
        which=self.warnings if warning else self.errors
        what='警告' if warning else '错误'
        which.append(f'在处理{self.text(p)}时发生{what}: {self.text(msg)}')
    def text(self,p):return self.string(p).decode('utf-8','replace')
    def local(self,ptr):
        v=self.text(ptr).removeprefix('A:')
        if not v.startswith(self.mount):return
        return asset(self.folder,v[len(self.mount):].lstrip('/'))
    def scan(self,folder,mount):
        self.folder=folder
        self.mount=mount
        self.children=iter(sorted((p for p in folder.iterdir() if p.is_dir() and not p.is_symlink() and not p.is_junction()),key=lambda p:p.name.casefold()))
        self.active=None
        self.w(0x470000,mount.encode()+b'\0')
        self.run(0x154f0,P,0x470000)
        self.accept()
    def accept(self):
        if self.active and self.u(P+0x3a008)>len(self.items):
            base=P+8+len(self.items)*0x740
            # The parsed opinfo block holds the original strings, colors and
            # defaults. It contains no live image pointers before playback.
            opinfo=bytes(self.read(base+0x2d0,0x340))
            self.items.append((self.active,self.text(base+4),self.text(base+60),self.mount,self.original,opinfo))
        self.active=None
    def external(self,m,pc,size,_):
        name=self.func[pc]
        a,b,c,d=[m.reg_read(x) for x in R[:4]]
        ret=0
        if name=='opendir':ret=20
        elif name=='readdir64':
            self.accept()
            self.active=next(self.children,None)
            if self.active:
                self.w(self.dirent,b'\0'*18+b'\4'+self.active.name.encode()[:255]+b'\0')
                ret=self.dirent
        elif name=='closedir':pass
        elif name=='fopen64':
            f=self.local(a)
            try:
                if f and f.name=='epconfig.json' and f.stat().st_size<=256000:
                    self.original=f.read_bytes()
                    self.config=scanner_config(self.original)
                    ret=21
            except OSError:pass
        elif name=='fseek':pass
        elif name=='ftell':ret=len(self.config)
        elif name=='fread':
            if d==21 and b*c==len(self.config):
                self.w(a,self.config)
                ret=c
        elif name=='access':ret=0 if self.local(a) else -1
        elif name=='__ctype_b_loc':ret=self.chars
        elif name=='__ctype_tolower_loc':ret=self.lower
        elif name=='strtod':
            tok=re.match(rb'[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?',self.string(a))
            if b:self.w(b,pack(a+(tok.end() if tok else 0)))
            val=float(tok[0]) if tok else 0.
            ret,hi=struct.unpack('<II',struct.pack('<d',val))
            m.reg_write(R[1],hi)
        elif name.startswith('__aeabi_d'):
            x,y=struct.unpack('<dd',pack(a,b,c,d))
            if name=='__aeabi_d2iz':ret=int(x)
            elif name=='__aeabi_dcmpge':ret=int(x>=y)
            elif name=='__aeabi_dcmple':ret=int(x<=y)
            elif name=='__aeabi_dcmpgt':ret=int(x>y)
            elif name=='__aeabi_dcmplt':ret=int(x<y)
            elif name=='__aeabi_dcmpeq':ret=int(x==y)
            else:raise ValueError(name)
        elif name=='__isoc99_sscanf':
            if self.text(b)=='%06x':
                self.w(c,pack(int(self.text(a),16)))
                ret=1
        elif name=='strtol':
            val=self.text(a)
            ret=int(val,c)
            if b:self.w(b,pack(a+len(val)))
        else:return super().external(m,pc,size,_)
        m.reg_write(R[0],ret&0xffffffff)
if __name__=='__main__':
    s=Scanner()
    s.scan(RES/'素材','/assets/')
    print([(name,desc) for p,name,desc,v,raw,info in s.items],s.errors,s.warnings)
