"""USB still-image transport and an MTP store for the simulated media volume."""
import logging, os, shutil, stat, struct, tempfile, time, uuid
from pathlib import Path
import pcb_storage as capacity
from collections import deque
from usb_fel import Peripheral, DEV, DESC, PENDING, string, wide
from connect import Session
from library import MTP

VID,PID=0x1f3a,0xe061
MTP_ID=f'USB\\VID_{VID:04X}&PID_{PID:04X}'
SERIAL='EPASSMTP03101'
STORAGE=0x10001
ALL=0xffffffff
OK=0x2001
DIR=0x3001
FILE=0x3000
OPS=[0x1001,0x1002,0x1003,0x1004,0x1005,0x1006,0x1007,0x1008,0x1009,
     0x100b,0x100c,0x100d,0x1014,0x1015,0x101b,0x9801,0x9802,0x9803,0x9804,0x9805]
FORMATS=[FILE,DIR,0x3004,0x3008,0x3009,0x3801,0x3807,0x380b,0xb982]
TYPES={0xdc01:6,0xdc02:4,0xdc03:4,0xdc04:8,0xdc07:65535,0xdc08:65535,0xdc09:65535,
       0xdc0b:6,0xdc41:10,0xdc44:65535}
def u16(i):return struct.pack('<H',i)
def u32(i):return struct.pack('<I',i)
def val(b,n=0):return struct.unpack_from('<I',b,n)[0]
def vector(a,t='H'):return u32(len(a))+struct.pack('<'+str(len(a))+t,*a)
def text(s):
    if not s:return b'\0'
    b=wide(s)[:506]
    if 0xd8<=b[-1]<=0xdb:b=b[:-2]
    return bytes([1+len(b)//2])+b+b'\0\0'
def readstr(b,n=0):
    end=n+1+2*b[n]
    if end>len(b) or end<=n+1:raise ValueError('invalid MTP name')
    return b[n+1:end-2].decode('utf-16le')
def device_info():
    return (struct.pack('<HIH',100,6,100)+text('microsoft.com: 1.0;')+u16(0)
            +vector(OPS)+vector([])+vector([0xd402])+vector([])+vector(FORMATS)
            +text('EPASS Simulator')+text('EPASS')+text('1.0')+text(SERIAL))
def storage_info(root):
    size,free=capacity.space(root)
    return (struct.pack('<HHHQQI',3,2,0,size,free,ALL)+text('Electric Pass')+text('EPASS'))
def fmt(p):
    if p.is_dir():return DIR
    return {'.jpg':0x3801,'.jpeg':0x3801,'.png':0x380b,'.gif':0x3807,'.mp4':0xb982,
            '.wav':0x3008,'.mp3':0x3009,'.txt':0x3004}.get(p.suffix.lower(),FILE)
def stamp(t):return text(time.strftime('%Y%m%dT%H%M%S',time.localtime(t)))
def valid_name(s):
    # No absolute paths, DOS aliases, alternate streams or hidden traversals.
    return (bool(s) and len(wide(s))<=506 and not s.endswith((' ','.')) and
            not any(c in '<>:"/\\|?*' or ord(c)<32 for c in s)
            and not Path(s).is_reserved() and not s.startswith('.epass-'))
def link(p):
    return bool(p.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)

class Store:
    def __init__(self,home):
        self.home=Path(home).resolve()
        self.root=self.home/MTP
        for p in [self.root,self.root/'assets',self.root/'app',self.root/'app'/'dispimg']:
            p.mkdir(exist_ok=True)
            if link(p) or not p.resolve().is_relative_to(self.home):raise ValueError('媒体目录不能是链接')
        self.paths={0:self.root}
        self.ids={self.root:0}
        self.pending=None
        self.temp=None
        self.handle=None
        self.changed=False
        self.last_io=0
    def clear(self):
        self.pending=None
        if self.handle:
            self.handle.close()
            self.handle=None
        if self.temp:
            self.temp.unlink(missing_ok=True)
            self.temp=None
    def check(self,p):
        rel=p.relative_to(self.root)
        if rel.parts and rel.parts[0] not in ('assets','app','sd'):raise PermissionError()
        cur=self.root
        if link(cur):raise PermissionError()
        for part in rel.parts:
            cur=cur/part
            if not valid_name(part) or link(cur):raise PermissionError()
        if not p.resolve().is_relative_to(self.root):raise PermissionError()
        return p
    def find(self,h):
        if h not in self.paths:raise KeyError(h)
        return self.check(self.paths[h])
    def bind(self,p):
        if p not in self.ids:
            h=len(self.paths)
            self.paths[h]=p
            self.ids[p]=h
        return self.ids[p]
    def list(self,parent,kind=0,recursive=False):
        ids=[]
        stack=[self.find(0 if parent==ALL else parent)]
        while stack:
            folder=stack.pop()
            for p in sorted(folder.iterdir()):
                if folder==self.root and p.name not in ('assets','app','sd'):continue
                if not valid_name(p.name) or link(p):continue
                if not kind or fmt(p)==kind:ids.append(self.bind(p))
                if recursive and p.is_dir():stack.append(p)
        return ids
    def info(self,h):
        p=self.find(h)
        st=p.stat()
        folder=p.is_dir()
        size=0 if folder else min(ALL,st.st_size)
        return (struct.pack('<IHHIHI6IHII',STORAGE,fmt(p),0,size,0,0,0,0,0,0,0,self.ids[p.parent],
                int(folder),0,0)+text(p.name)+stamp(st.st_ctime)+stamp(st.st_mtime)+text(''))
    def prop(self,h,code):
        p=self.find(h)
        if code==0xdc01:return u32(STORAGE)
        if code==0xdc02:return u16(fmt(p))
        if code==0xdc03:return u16(0)
        if code==0xdc04:return struct.pack('<Q',0 if p.is_dir() else p.stat().st_size)
        if code==0xdc08:return stamp(p.stat().st_ctime)
        if code==0xdc09:return stamp(p.stat().st_mtime)
        if code==0xdc0b:return u32(self.ids[p.parent])
        if code==0xdc41:return uuid.uuid5(uuid.NAMESPACE_OID,p.relative_to(self.root).as_posix()).bytes
        if code in (0xdc07,0xdc44):return text(p.name)
        raise KeyError(code)
    def desc(self,code):
        typ=TYPES[code]
        default=b'\0'*(1 if typ==65535 else 1<<((typ-2)//2))
        return struct.pack('<HHB',code,typ,int(code==0xdc07))+default+u32(0)+b'\0'
    def target(self,parent,name):
        if not valid_name(name):raise PermissionError()
        folder=self.find(parent)
        if not parent or not folder.is_dir():raise PermissionError()
        p=folder/name
        if os.path.lexists(p):raise FileExistsError()
        return p
    def offer(self,parent,b):
        self.clear()
        if parent in (0,ALL):parent=val(b,38)
        if parent==ALL:parent=0
        p=self.target(parent,readstr(b,52))
        folder=struct.unpack_from('<H',b,4)[0]==DIR
        size=val(b,8)
        if folder:
            p.mkdir()
            self.changed=True
        else:
            if size!=ALL and size>shutil.disk_usage(self.root).free:raise OSError('空间不足')
            self.pending=(p,size)
        return STORAGE,parent,self.bind(p)
    def start(self,size):
        if not self.pending:raise ValueError('missing object metadata')
        p,expected=self.pending
        if expected not in (ALL,0,size):raise ValueError('invalid transfer size')
        self.check(p.parent)
        self.allowance=capacity.remaining(self.root,p)
        if size!=ALL and size>self.allowance:raise OSError('虚拟 NAND 可用空间不足')
        self.hz=0 if p.relative_to(self.root).parts[0]=='sd' else capacity.volumes.get(capacity.key(self.root),(0,0))[1]
        self.pages=0
        self.ready=time.monotonic()
        self.handle=tempfile.NamedTemporaryFile(dir=self.root,prefix='.epass-',suffix='.part',delete=False)
        self.temp=Path(self.handle.name)
        self.last_io=time.monotonic()
    def finish(self):
        p,expected=self.pending
        self.handle.close()
        self.handle=None
        self.check(p.parent)
        if expected not in (ALL,0,self.temp.stat().st_size):raise ValueError('wrong file length')
        with capacity.commit_lock:
            if self.temp.stat().st_size>capacity.remaining(self.root,p):raise OSError('虚拟 NAND 可用空间不足')
            self.temp.rename(p)  # Windows fails if the destination has since appeared.
        self.pending=self.temp=None
        self.changed=True
    def change(self,h,name=None):
        if h in (0,ALL):raise PermissionError()
        p=self.find(h)
        if p.parent==self.root or p==self.root/'app'/'dispimg':raise PermissionError()
        if name==p.name:return
        if name is not None:
            dest=self.target(self.ids[p.parent],name)
        else:
            # Recoverable deletes, outside the volume. Never follow a junction.
            trash=self.home/'MTP回收站'
            trash.mkdir(exist_ok=True)
            if link(trash):raise PermissionError()
            dest=Path(tempfile.mkdtemp(dir=trash))/p.name
        p.rename(dest)
        for i,q in list(self.paths.items()):
            if q.is_relative_to(p):
                self.ids.pop(q,None)
                self.paths[i]=dest/q.relative_to(p)
                if name is not None:self.ids[self.paths[i]]=i
        self.changed=True

class Device(Peripheral):
    descriptor=DESC[:8]+struct.pack('<HHH',VID,PID,0x100)+DESC[14:]
    exported=DEV[:300]+struct.pack('!HHH',VID,PID,0x100)+DEV[306:]
    strings={0:b'\x04\x03\x09\x04',1:string('EPASS Simulator'),2:string('EPASS'),3:string(SERIAL),
             4:string('MTP'),0xee:b'\x12\x03'+wide('MSFT100')+b'\x21\x00'}
    config_descriptor=bytes.fromhex('09 02 27 00 01 01 00 80 32 09 04 00 00 03 06 01 01 04 '
        '07 05 01 02 00 02 00 07 05 82 02 00 02 00 07 05 83 03 1c 00 09')
    other=b'\x09\x07'+config_descriptor[2:].replace(b'\x02\x00\x02\x00',b'\x02\x40\x00\x00')
    def __init__(self,home):
        super().__init__(self)
        self.store=Store(home)
        self.responses=deque()
        self.transaction=0
        self.reading=None
        self.started=False
        self.session=0
        self.clear()
    def clear(self):
        self.store.clear()
        self.responses.clear()
        self.incoming=bytearray()
        self.remaining=0
        self.args=()
        self.op=0
        if self.reading:self.reading.close()
        self.reading=None
    def control(self,setup,payload=b''):
        kind,req,v,i,n=struct.unpack('<BBHHH',setup)
        if kind in (0xc0,0xc1) and req==0x21:
            if i==4:return struct.pack('<IHHB7xBB8s8s6x',40,0x100,4,1,0,1,b'MTP',b'')[:n]
            if i==5:return struct.pack('<IHHH',10,0x100,5,0)[:n]
            return None
        if kind==0x21 and req in (0x64,0x66):
            self.clear()
            if req==0x66:self.session=0
            return b''
        if kind==0xa1 and req==0x67:return struct.pack('<HH',4,OK)[:n]
        return super().control(setup,payload)
    def reply(self,code=OK,*args):
        if code!=OK:logging.debug('MTP error %04x op %04x',code,self.op)
        self.responses.append(struct.pack('<IHHI',12+len(args)*4,3,code,self.transaction)+b''.join(map(u32,args)))
    def send(self,b,*args):
        self.responses.append(struct.pack('<IHHI',12+len(b),2,self.op,self.transaction)+b)
        self.reply(OK,*args)
    def command(self):
        op=self.op
        a,b,c,d,e=(self.args+(0,)*5)[:5]
        s=self.store
        logging.debug('MTP %04x %s',op,self.args)
        if op==0x1001:
            # WPD defers the store query until Explorer opens a cached device.
            self.started=True
            self.send(device_info())
        elif op==0x1002:
            self.session=a
            self.reply()
        elif op==0x1003:
            self.session=0
            s.clear()
            self.reply()
        elif op==0x1004:
            self.started=True
            self.send(vector([STORAGE],'I'))
        elif op==0x1005:self.send(storage_info(s.root))
        elif op in (0x1006,0x1007):
            ids=s.list(c,b,c==0)
            if op==0x1006:self.reply(OK,len(ids))
            else:self.send(vector(ids,'I'))
        elif op==0x1008:self.send(s.info(a))
        elif op in (0x1009,0x101b):
            p=s.find(a)
            size=p.stat().st_size
            if op==0x101b:size=min(c,max(0,size-b))
            if size>ALL-12:return self.reply(0x2005)
            self.reading=p.open('rb')
            if op==0x101b:self.reading.seek(b)
            self.responses.append(struct.pack('<IHHI',12+size,2,op,self.transaction))
            self.read_left=size
            self.reply(OK,*([size] if op==0x101b else []))
        elif op==0x100b:
            s.change(a)
            self.reply()
        elif op in (0x100c,0x100d,0x9804):pass # host data phase
        elif op==0x1014 and a==0xd402:self.send(u16(a)+u16(65535)+b'\0'+text('EPASS')*2+b'\0')
        elif op==0x1015 and a==0xd402:self.send(text('EPASS'))
        elif op==0x9801:self.send(vector(TYPES))
        elif op==0x9802:self.send(s.desc(a))
        elif op==0x9803:self.send(s.prop(a,b))
        elif op==0x9805:
            if e not in (0,1,ALL):return self.reply(0xa808)
            if c not in TYPES and c not in (ALL,65535):return self.reply(0xa801)
            ids=[]
            if a not in (0,ALL):ids.append(a)
            if a==ALL or e and (not a or s.find(a).is_dir()):ids.extend(s.list(0 if a==ALL else a,b,a==ALL or e==ALL))
            result=bytearray(4)
            count=0
            for h in ids:
                if b and fmt(s.find(h))!=b:continue
                for code in (TYPES if c in (ALL,65535) else [c]):
                    result.extend(struct.pack('<IHH',h,code,TYPES[code])+s.prop(h,code))
                    count+=1
            struct.pack_into('<I',result,0,count)
            self.send(result)
        else:self.reply(0x2005)
    def out(self,b):
        if self.remaining:
            if len(b)>self.remaining:raise ValueError('MTP excess data')
        elif not b:return
        else:
            length,kind,op,tid=struct.unpack_from('<IHHI',b)
            if kind==1:
                self.transaction=tid
                self.op=op
                if not 12<=length<=32 or len(b)!=length:raise ValueError('bad MTP command')
                self.args=struct.unpack('<'+'I'*((length-12)//4),b[12:])
                return self.command()
            if kind!=2 or length<len(b) or op!=self.op or tid!=self.transaction:raise ValueError('bad MTP data')
            self.remaining=length-12
            b=b[12:]
            if self.op==0x100d:self.store.start(self.remaining)
            elif length>65536:raise ValueError('MTP metadata too large')
        if self.op==0x100d:
            capacity.write(self.store,b)
        else:self.incoming.extend(b)
        self.remaining-=len(b)
        if self.remaining:return
        data,self.incoming=self.incoming,bytearray()
        if self.op==0x100c:
            self.reply(OK,*self.store.offer(self.args[1],data))
        elif self.op==0x100d:
            self.store.finish()
            self.reply()
        elif self.op==0x9804 and self.args[1]==0xdc07:
            self.store.change(self.args[0],readstr(data))
            self.reply()
        else:self.reply(0x2005)
    def read(self,n):
        if not self.responses:return PENDING
        b=self.responses[0]
        data=b[:n]
        if len(b)>n:
            self.responses[0]=b[n:]
            return data
        if self.reading:
            chunk=self.reading.read(min(n-len(data),self.read_left))
            data+=chunk
            self.read_left-=len(chunk)
            if self.read_left and len(data)==n:
                self.responses[0]=b''
                return data
            self.reading.close()
            self.reading=None
        self.responses.popleft()
        if data and len(data)==n and n%512==0:self.responses.appendleft(b'')
        return data
    def transfer(self,ep,direction,setup,payload,n):
        if ep==0:return self.control(setup,payload)
        if ep==3 and direction:return PENDING
        if ep==2 and direction:return self.read(n)
        if ep==1 and not direction:
            try:self.out(payload)
            except (ValueError,KeyError,IndexError,struct.error,OSError) as exc:
                logging.debug('MTP operation failed',exc_info=True)
                self.clear()
                self.reply(0x2009 if isinstance(exc,(KeyError,FileNotFoundError)) else 0x200f if isinstance(exc,OSError) else 0x201d)
            return b''
        return None

class MediaSession(Session):
    def __init__(self,home):
        super().__init__(home)
        self.device=None
    @property
    def busy(self):
        return self.device and self.device.store.handle and time.monotonic()-self.device.store.last_io<5
    @property
    def mounted(self):
        srv=self.server
        return self.active and self.device and self.device.started and srv and srv.connected.is_set()
    def run(self):
        try:
            self.status='正在连接 MTP'
            self.device=Device(self.folder)
            srv=self.attach(self.device,MTP_ID,SERIAL)
            self.status='MTP 已连接'
            deadline=time.monotonic()+20
            while not self.cancel.wait(.2):
                if not self.device.started and time.monotonic()>=deadline:raise ValueError("Windows 未能装载 EPASS，请检查便携设备驱动后重连。")
                if srv.failure or not srv.connected.is_set():raise ValueError(srv.failure or 'USB 已断开')
        except InterruptedError:pass
        except Exception as exc:
            if not self.cancel.is_set():
                self.error=str(exc)
                logging.exception('MTP')
        finally:
            self.disconnect()
            if self.device:self.device.clear()
