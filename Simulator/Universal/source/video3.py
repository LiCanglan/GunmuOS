"""V3/360 Linux media adapter. The real player still scans, parses, sorts,
selects and drives the menu. The PC supplies the read-only removable media
directory and replaces the unavailable Cedrus output plane.
"""
import json,posixpath,time
from dataclasses import replace
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_CPSR as PSR,UC_ARM_REG_LR as LR,
    UC_ARM_REG_PC as PC,UC_ARM_REG_SP as SP,UC_ARM_REG_R0 as R0,
    UC_ARM_REG_R1 as R1,UC_ARM_REG_R2 as R2)
from media_abi import bindings
from video21 import LinuxVideo,word
from library import MTP,discover,read_operator
from media import Stream
from device import RES
from host import State

class Video3(LinuxVideo):
    def __init__(self,cpu,home,app):
        super().__init__(cpu,home)
        self.lib,hooks=bindings(app)
        self.sites={}
        self.allocations={}
        self.dirs={}
        self.files={}
        self.movies={}
        self.groups={}
        self.ready=False
        for name,pc in hooks.items():
            self.sites[pc]=(name,app[pc-65536:pc-65536+16])
            self.m.hook_add(UC_HOOK_CODE,self.call,begin=pc,end=pc)

    def scan(self):
        # Refreshing the V3 list does not issue a second play command.
        # Keep the active plane until the replacement stream has a frame.
        old=self.stream
        previous=self.state or (old.state if old else None)
        current=self.entries[previous.index] if previous else None
        self.files.clear()
        self.movies.clear()
        self.groups={'/assets':[],'/sd/assets':[]}
        items=discover(self.home,(self.home/MTP/'sd').is_dir()).items
        self.entries=[]
        for e in items:
            volume=e['mount'].rstrip('/')
            if volume not in self.groups or len(self.entries)>=128:continue
            i=len(self.entries)
            alias='pc_%03d'%i
            folder=volume+'/'+alias
            self.groups[volume].append(alias.encode('ascii'))
            # The host handles intro, transitions, graphic overlays and file names.
            # Keep the firmware's UUID for saved selections and ordering.
            doc={k:e[k] for k in ('version','uuid','name','description','screen') if k in e}
            doc['loop']={'file':'loop.mp4'}
            self.files[folder+'/epconfig.json']=json.dumps(doc,ensure_ascii=False,separators=(',',':')).encode()+b'\0'
            self.movies[folder+'/loop.mp4']=i
            self.entries.append(e)
        count=len(self.entries)
        fallback=RES/'rom'/'fallback'
        raw=(fallback/'epconfig.json').read_bytes()
        config=json.loads(raw)
        self.movies['/root/res/fallback/loop_1.mp4']=count
        self.entries.append(read_operator(fallback,config['name'],config['description'],'/root/res/',raw))
        stream=Stream(self.entries,self.cpu.chip,self.cpu.board)
        if previous:
            # Web uploads use UUID folders, which can change every list index.
            # Match the same package before falling back to the first valid one.
            index=next((i for i,e in enumerate(self.entries[:count])
                        if e['folder']==current['folder']),None)
            if index is None:
                index=next((i for i,e in enumerate(self.entries[:count])
                            if current.get('uuid') and e.get('uuid')==current['uuid']),0)
            self.version+=1
            stream.last=old.last
            self.notice=None
            self.state=replace(previous,index=index,version=self.version)
        self.stream=stream
        if old:old.close()
        self.cpu.output('V3 / host media: %d entries + fallback'%count)
        self.ready=True

    def path(self,va):
        buf=b''
        while 0x10000<=va<0xc0000000 and len(buf)<256:
            phys=self.physical(va)
            if phys is None:return ''
            n=min(256-len(buf),4096-(va&4095))
            buf+=bytes(self.m.mem_read(phys,n))
            if b'\0' in buf:
                return posixpath.normpath(buf.split(b'\0')[0].decode('utf8','replace'))
            va+=n
        return ''

    def copy_to_user(self,va,data):
        if va<0x10000 or va+len(data)>0xc0000000:return False
        while data:
            p=self.physical(va,True)
            if p is None:return False
            n=min(len(data),4096-(va&4095))
            self.m.mem_write(p,data[:n])
            va+=n
            data=data[n:]
        return True

    def done(self,pc,value):
        self.m.reg_write(R0,value&0xffffffff)
        self.m.reg_write(LR,pc+4)
        self.m.reg_write(PC,pc+4)

    def reserve(self,token,buf,names=None,size_ptr=0):
        # Allocate in this guest's libc. memset brings lazy private pages in
        # before any data transfer. Calls can span IRQs and context switches.
        self.allocations[token]=(None,buf,names,size_ptr)
        self.m.reg_write(R0,len(buf))
        self.m.reg_write(LR,token[1])
        self.m.reg_write(PC,self.lib[0])

    def finish(self,token,r0):
        ptr,buf,names,size_ptr=self.allocations.pop(token)
        pc=token[1]
        if not r0:return self.done(pc,0)
        if ptr is None:
            self.allocations[token]=(r0,buf,names,size_ptr)
            self.m.reg_write(R1,0)
            self.m.reg_write(R2,len(buf))
            self.m.reg_write(LR,pc)
            self.m.reg_write(PC,self.lib[1])
            return
        if ptr!=r0 or not self.copy_to_user(ptr,buf):
            self.cpu.output('V3 / media buffer unavailable')
            return self.done(pc,0)
        if names is not None:self.dirs[self.base,ptr]=iter(names)
        if size_ptr:self.copy_to_user(size_ptr,word(len(buf)-1))
        self.done(pc,ptr)

    def call(self,m,pc,size,_):
        if m.reg_read(PSR)&31!=16:return
        self.base=m.cpr_read(15,0,2,0,0,0,0)&0xffffc000
        if not 0x80000000<=self.base<=self.ram_end-0x4000:return
        name,sig=self.sites[pc]
        p=self.physical(pc)
        if not p or m.mem_read(p,len(sig))!=sig:return
        r0=m.reg_read(R0)
        token=(self.base,pc,m.reg_read(SP))
        if token in self.allocations:
            return self.finish(token,r0)
        if name=='open':
            path=self.path(r0)
            if path=='/assets' or not self.ready:self.scan()
            names=self.groups.get(path)
            if names:return self.reserve(token,bytes(320),names)
        elif name=='next':
            it=self.dirs.get((self.base,r0))
            if it is None:return
            entry=next(it,None)
            ok=entry and self.copy_to_user(r0+19,entry+b'\0')
            return self.done(pc,r0 if ok else 0)
        elif name=='close':
            if self.dirs.pop((self.base,r0),None) is not None:
                m.reg_write(LR,pc+4)
                m.reg_write(PC,self.lib[2])
        elif name=='folder':
            if self.path(r0)+'/epconfig.json' in self.files:self.done(pc,1)
        elif name=='config':
            path=self.path(r0)
            if path in self.files:return self.reserve(token,self.files[path],size_ptr=m.reg_read(R1))
        elif name=='exists':
            if self.path(r0) in self.movies:self.done(pc,1)
        elif name=='stop':
            if self.state:
                self.stream.show(time.monotonic(),self.state,paused=True)
                self.state=None
                self.layer=None
        elif name=='play':
            if not self.ready:self.scan()
            path=self.path(r0+0x34)
            i=self.movies.get(path)
            if i is None:
                self.cpu.output('V3 / native media: unmapped path')
                return
            self.version+=1
            self.state=State(index=i,version=self.version,ready=True)
            self.cpu.output('V3 / host codec: '+path)
            m.reg_write(R0,0)
            m.reg_write(PC,m.reg_read(LR))
