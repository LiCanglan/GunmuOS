"""ePass Device Manager over WinUSB, with a scoped media and app store.

Separate bus IDs on one local USB/IP listener keep the WPD driver off interface 0.
No shell, command line, host path or NAND access is exported.
"""
import logging, os, shutil, struct, time, threading, zlib
from pathlib import Path
from collections import deque
from connect import Session
from chip import Chip
from mtp import Store, valid_name, link, ALL
from usb_fel import Peripheral, STRINGS, DESC, string, PENDING, PROPS, GUID, wide

VID,PID=0x1d6b,0x0203
ID=f'USB\\VID_{VID:04X}&PID_{PID:04X}'
SERIAL='EPASSWEB03101'
BUS='1-2'
INTERFACE='{87575C79-555D-4BA3-8728-E274DF4CBF8C}'
HEADER=struct.Struct('<4sHHIIII')
LIMIT=8<<20
HELLO,STATUS,ERROR=1,2,3
PUT,CHUNK,END,GET,LIST,DELETE,RENAME,MKDIR,STAT=range(10,19)
COMMAND,RESULT,INFO=20,21,30

def frame(kind,tid,data):
    return HEADER.pack(b'SAPE',1,kind,0,tid,len(data),zlib.crc32(data))+data

def kv(fields):
    out=bytearray(struct.pack('<H',len(fields)))
    for k,v in fields.items():
        a=k.encode();b=str(v).encode()
        if len(a)>65535 or len(b)>65535:raise ValueError('目录过大')
        out.extend(struct.pack('<HH',len(a),len(b))+a+b)
    return bytes(out)

def decode(buf):
    n=struct.unpack_from('<H',buf)[0]
    values={}
    pos=2
    for _ in range(n):
        nk,nv=struct.unpack_from('<HH',buf,pos)
        pos+=4
        if not nk or pos+nk+nv>len(buf):raise ValueError()
        k=buf[pos:pos+nk].decode()
        pos+=nk
        values[k]=buf[pos:pos+nv].decode()
        pos+=nv
    if pos!=len(buf):raise ValueError()
    return values

import pcb_storage as capacity
from pcb_storage import media_size

class Media:
    def __init__(self,home,chip=Chip.F1C200S):
        self.store=Store(home)
        self.root=self.store.root
        self.transfer=None
        self.reload=threading.Event()
        self.app_bridge=None
        self.app_changes=set()
        self.kernel=''
        self.model=chip.name+' / 0.3.1 HSD'
    def clear(self):
        self.store.clear()
        self.transfer=None

    def info(self):
        self.store.check(self.root)
        total,free=capacity.space(self.root)
        disk=shutil.disk_usage(self.root)
        sd=self.root/'sd'
        mounted=sd.is_dir() and not link(sd)
        data=dict(model=self.model+' (Simulator)',nand_total_bytes=total,
                  nand_free_bytes=free,sd_mounted=int(mounted))
        if self.kernel:data['kernel']=self.kernel
        if mounted:
            data.update(sd_total_bytes=disk.total,sd_free_bytes=disk.free)
        return data

    def resolve(self,name,create=False,parents=False):
        parts=name.strip('/').split('/') if name.strip('/') else []
        if len(parts)>64 or any(not valid_name(x) for x in parts):raise PermissionError()
        # The website calls the gallery "dispimg". MTP uses app/dispimg.
        if parts and parts[0]=='dispimg':parts[:1]=['app','dispimg']
        if parts and parts[0] not in ('assets','app','sd'):raise PermissionError()
        p=self.store.check(self.root)
        for i,x in enumerate(parts):
            p=p/x
            if not os.path.lexists(p):
                if i==0:raise FileNotFoundError()
                if create and i==len(parts)-1:return p
                if parents:p.mkdir()
                else:raise FileNotFoundError()
            if link(p):raise PermissionError()
        return self.store.check(p)

    def editable(self,p):
        if p==self.root or p.parent==self.root or p==self.root/'app'/'dispimg':raise PermissionError()

    def note_change(self,p):
        parts=p.relative_to(self.root).parts
        slot=1 if parts[0]=='sd' else 0
        if len(parts)>slot+1 and parts[slot]=='app' and parts[slot+1].lower()!='dispimg':
            self.app_changes.add(self.root.joinpath(*parts[:slot+2]))

    def notify(self,command):
        # These are exact wire tokens, never commands passed to a shell.
        if command==b'epassctl app reload_list':
            if self.transfer is not None:return 16,'文件仍在传输，请稍后重试'
            if self.app_bridge is False:return 95,'当前固件不支持模拟器的外部应用目录'
            if not self.app_changes:return 0,''
            from app_card import validate_changes
            error=validate_changes(self.root,self.app_changes)
            self.app_changes.clear()
            if error:return 22,error
            self.reload.set()
        elif command==b'epassctl prts reload_assets':
            if self.store.changed:
                self.store.changed=False
                self.reload.set()
        else:return 126,'模拟器仅支持刷新素材和应用列表，未开放终端命令'
        return 0,''

    def handle(self,op,tid,data):
        s=self.store
        if op==HELLO:
            self.clear()
            return STATUS,kv(dict(status='ok',model='EPASS',protocol=1))
        if op==INFO:return INFO,kv(self.info())
        if op==COMMAND:
            size=struct.unpack_from('<I',data,12)[0]
            if size!=len(data)-16:raise ValueError()
            code,message=self.notify(data[16:])
            msg=message.encode()
            return RESULT,struct.pack('<iB3xIII',code,0,0,0,len(msg))+msg
        if op in (CHUNK,END):
            if not s.handle or self.transfer!=tid or struct.unpack_from('<I',data)[0]!=tid:
                raise ValueError('上传会话已结束')
            if op==CHUNK:
                if s.handle.tell()+len(data)-4>ALL:raise ValueError('文件过大')
                capacity.write(s,data[4:])
            else:
                dest=s.pending[0]
                s.check(dest.parent)
                if os.path.lexists(dest):
                    s.check(dest)
                    if not dest.is_file():raise PermissionError()
                    # Keep the previous file until the entire replacement arrived.
                    s.handle.close()
                    s.handle=None
                    with capacity.commit_lock:
                        if s.temp.stat().st_size>capacity.remaining(s.root,dest):raise OSError('虚拟 NAND 可用空间不足')
                        os.replace(s.temp,dest)
                    s.pending=s.temp=None
                    s.changed=True
                else:s.finish()
                self.note_change(dest)
                self.transfer=None
            return STATUS,kv({})
        args=decode(data)
        if op==RENAME:
            p=self.resolve(args['from'])
            other=self.resolve(args['to'],create=True)
            self.editable(p);self.editable(other)
            if other!=p and os.path.lexists(other):raise FileExistsError()
            p.rename(other)
            self.note_change(p)
            self.note_change(other)
            s.changed=True
            return STATUS,kv({})
        if op not in (LIST,STAT,GET,PUT,DELETE,MKDIR):raise ValueError('不支持此操作')
        p=self.resolve(args['path'],create=op in (MKDIR,PUT),parents=op==MKDIR and args.get('parents')=='1')
        if op==LIST:
            if p==self.root:
                dirs=['assets','app','dispimg']
                if (p/'sd').is_dir() and not link(p/'sd'):dirs.append('sd')
                files=[]
            else:
                dirs=[];files=[]
                for f in sorted(p.iterdir()):
                    if valid_name(f.name) and not link(f):
                        (dirs if f.is_dir() else files).append(f.name)
            return STATUS,kv(dict(files='\n'.join(files),dirs='\n'.join(dirs)))
        if op==STAT:
            isdir=p.is_dir()
            return STATUS,kv(dict(size=0 if isdir else p.stat().st_size,type='dir' if isdir else 'file',
                                  perm='0755' if isdir else '0644',owner='root'))
        if op==GET:
            off=int(args.get('offset','0'))
            length=int(args.get('length',p.stat().st_size))
            if off<0 or off>ALL or not 0<=length<=LIMIT:raise ValueError('读取范围无效')
            with p.open('rb') as f:
                f.seek(off)
                return GET,f.read(length)
        if op==MKDIR:
            p.mkdir(exist_ok=args.get('parents')=='1')
            return STATUS,kv({})
        self.editable(p)
        if op==DELETE:
            s.change(s.bind(p))
            self.note_change(p)
        elif op==PUT:
            self.clear()
            if p.is_dir():raise PermissionError()
            s.pending=(p,ALL)
            s.start(ALL)
            self.transfer=tid
        return STATUS,kv({})

class WebDevice(Peripheral):
    descriptor=DESC[:8]+struct.pack('<HHH',VID,PID,0x101)+DESC[14:]
    exported=struct.pack('!256s32sIIIHHH6B',b'/sys/devices/virtual/usb1/1-2',BUS.encode(),
                          1,3,3,VID,PID,0x101,0,0,0,1,1,1)
    strings={**STRINGS,2:string('ePass WebUSB (Simulator)'),3:string(SERIAL)}
    config_descriptor=bytes.fromhex('09 02 20 00 01 01 00 80 32 09 04 00 00 02 ff 00 00 00 '
                                    '07 05 81 02 00 02 00 07 05 02 02 00 02 00')
    other=b'\x09\x07'+config_descriptor[2:].replace(b'\x02\x00\x02\x00',b'\x02\x40\x00\x00')
    def __init__(self,home,chip=Chip.F1C200S):
        super().__init__(self)
        self.media=Media(home,chip)
        self.output=deque()
        self.rx=bytearray()
        self.exchanges=0
    def clear(self):
        self.media.clear()
        self.output.clear()
        self.rx.clear()
    def control(self,setup,payload=b''):
        typ,req,value,idx,n=struct.unpack('<BBHHH',setup)
        if typ in (0xc0,0xc1) and req==0x21 and idx==5:
            return PROPS.replace(GUID,wide(INTERFACE+'\0\0'))[:n]
        if not typ and req==9:self.clear()
        return super().control(setup,payload)
    def process(self,op,tid,buf,crc):
        try:
            if zlib.crc32(buf)!=crc:raise ValueError('校验失败')
            if op==HELLO:self.output.clear()
            kind,body=self.media.handle(op,tid,buf)
            self.exchanges+=1
        except (OSError,ValueError,KeyError,OverflowError,struct.error) as exc:
            if op in (PUT,CHUNK,END):self.media.clear()
            msg='文件操作失败'
            if isinstance(exc,FileNotFoundError):msg='文件或目录不存在'
            elif isinstance(exc,FileExistsError):msg='目标已存在'
            elif isinstance(exc,PermissionError):msg='只能访问模拟器媒体目录'
            elif isinstance(exc,ValueError):msg='无效请求'
            kind,body=ERROR,kv(dict(message=msg))
        return frame(kind,tid,body)
    def transfer(self,ep,direction,setup,payload,n):
        if ep==0:return self.control(setup,payload)
        if ep==1 and direction:
            if not self.output:return PENDING
            reply=self.output[0]
            part=reply[:n]
            if len(reply)>n:self.output[0]=reply[n:]
            elif n and len(reply)==n and n%512==0:self.output[0]=b''
            else:self.output.popleft()
            return bytes(part)
        if ep!=2 or direction:return None
        self.rx.extend(payload)
        while len(self.rx)>=HEADER.size:
            magic,version,op,flags,tid,size,crc=HEADER.unpack_from(self.rx)
            if magic!=b'SAPE' or version!=1 or size>LIMIT or len(self.output)>8:
                self.clear()
                return None
            end=HEADER.size+size
            if len(self.rx)<end:break
            data=bytes(self.rx[HEADER.size:end])
            del self.rx[:end]
            self.output.append(memoryview(self.process(op,tid,data,crc)))
        return b''

class WebSession(Session):
    def __init__(self,home,chip=Chip.F1C200S):
        super().__init__(home,chip)
        self.device=None
    def set_chip(self,chip):
        self.chip=chip
        if self.device:
            self.device.media.model=chip.name+' / 0.3.1 HSD'
            self.device.media.kernel='' 
    @property
    def busy(self):
        if not self.device:return False
        store=self.device.media.store
        return store.handle and time.monotonic()-store.last_io<5
    @property
    def mounted(self):
        srv=self.server
        return bool(self.active and srv and srv.connected.is_set())
    def run(self):
        try:
            self.status='正在连接 WebUSB'
            self.device=WebDevice(self.folder,self.chip)
            self.set_chip(self.chip)
            srv=self.attach(self.device,ID,SERIAL,bus=BUS)
            self.status='WebUSB 就绪'
            while not self.cancel.wait(.15):
                if srv.failure or not srv.connected.is_set():raise ValueError(srv.failure or 'WebUSB 已断开')
        except InterruptedError:pass
        except Exception as exc:
            if not self.cancel.is_set():
                self.error=str(exc)
                logging.exception('WebUSB')
        finally:
            self.disconnect()
            if self.device:self.device.clear()
