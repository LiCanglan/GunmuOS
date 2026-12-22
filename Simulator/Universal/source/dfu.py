"""V3 FEL boot hand-off and three real DFU alternate settings for 360p NAND."""
import hashlib,struct,time
from firmware import device_tree,partitions
from fel_device import require
from usb_fel import Peripheral,DEV,DESC,STRINGS,string

STAGES=('uboot','boot','rootfs')
OFFSETS=(0,0x100000,0x700000)
END=(0xe0000,0x700000,0x8000000)
FUNCTION=bytes.fromhex('09 21 05 00 00 00 08 10 01')
IFACES=b''.join(bytes([9,4,0,i,0,0xfe,1,2,4+i]) for i in range(3))
CONFIG=bytes([9,2,9+len(IFACES)+len(FUNCTION),0,1,1,0,128,50])+IFACES+FUNCTION
def sha(buf):return hashlib.sha256(buf).hexdigest()

class Download:
    def __init__(self,fel):
        self.fel=fel
        self.flash=fel.flash
        self.stage=0
        self.size=0
        self.lengths=[]
        self.started=time.monotonic()
        self.complete=False
        self.last_io=0.
        self.limit=END[-1]
        self.digest=hashlib.sha256()
        self.error=''
        self.received=0

    def begin(self):
        f=self.fel
        require(f.dfu_ready,'请先完成 FEL 初始化')
        require(f.env['screen']=='hsd','请为本机选择瀚彩 HSD 屏幕')
        self.flash.disk[0xe0000:0x100000]=b'\xff'*0x20000
        env=b'device_rev=0.3\0screen=hsd\0\0'.ljust(0x20000-4,b'\0')
        import zlib
        self.flash.disk[0xe0000:0x100000]=struct.pack('<I',zlib.crc32(env))+env
        self.flash.dirty=True

    def chunk(self,idx,data):
        require(idx==self.stage and idx<3,'DFU 分区顺序异常')
        base=OFFSETS[idx]
        end=base+self.size+len(data)
        limit=self.limit if idx==2 else END[idx]
        require(end<=limit,'分区超出板载存储容量')
        if not self.size:
            self.digest=hashlib.sha256()
            for pos in range(base,limit,0x20000):
                self.flash.disk[pos:pos+0x20000]=b'\xff'*0x20000
        self.flash.disk[base+self.size:end]=data
        self.digest.update(data)
        self.size+=len(data)
        self.last_io=time.monotonic()
        self.received+=len(data)

    def finish(self):
        idx=self.stage
        require(self.size>0,'未收到固件数据')
        self.lengths.append((self.size,self.digest.hexdigest()))
        if idx==1:
            # Honour a separate user-data partition when described by the tree.
            try:
                tree,_=device_tree(self.flash.disk[OFFSETS[1]:OFFSETS[1]+self.size])
                start,length=partitions(tree).get('rootfs',(0,0))
                if start==OFFSETS[2] and length and length%0x20000==0:self.limit=start+length
            except (ValueError,KeyError,IndexError,struct.error):pass
        self.stage+=1
        self.size=0
        self.complete=self.stage==len(STAGES)

class DFU(Peripheral):
    descriptor=DESC[:10]+b'\x10\x10'+DESC[12:]
    exported=DEV[:302]+b'\x10\x10'+DEV[304:]
    config_descriptor=CONFIG
    other=CONFIG[:1]+b'\x07'+CONFIG[2:]
    strings={**STRINGS,2:string('EPASS F1C200S DFU (Virtual USB)'),
             **{k+4:string(name) for k,name in enumerate(STAGES)}}
    def __init__(self,download):
        super().__init__(download.fel)
        self.dl=download
        self.alt=0
        self.state=2
        self.ordinal=0
        self.finished=0
        self.sealed=False

    def control(self,setup,payload=b''):
        typ,req,val,idx,n=struct.unpack('<BBHHH',setup)
        if (typ,req)==(1,11):
            if val>=3 or idx:return None
            self.alt=val
            return b''
        if (typ,req)==(0x81,10):return bytes([self.alt])
        if typ==0x81 and req==6 and val==0x2100:return FUNCTION[:n]
        if typ==0x21 and req in (4,6):
            if not self.finished and not self.sealed:
                self.ordinal=0
                self.dl.size=0
                self.state=2
            return b''
        if typ==0x21 and req==1:
            try:
                if self.sealed:
                    # Standard DFU still sends a zero-length terminator.
                    require(n==0 and idx==0 and val==self.ordinal and not payload,'DFU 写入已结束')
                    self.state=6
                    self.ordinal=(self.ordinal+1)&0xffff
                    return b''
                require(self.state in (2,5) and idx==0 and val==self.ordinal and
                        len(payload)==n and n<=2048 and self.alt==self.dl.stage,'DFU 分块顺序异常')
                if n:
                    self.dl.chunk(self.alt,payload)
                    self.state=3
                else:
                    self.dl.finish()
                    self.sealed=True
                    self.state=6
                self.ordinal=(self.ordinal+1)&0xffff
            except ValueError as exc:
                self.state=10
                self.dl.error=str(exc)
            return b''
        if typ==0xa1 and req==3:
            if self.state==3:self.state=5
            if self.state==6:
                self.state=2
                self.finished=time.monotonic()
            return bytes([7 if self.state==10 else 0,0,0,0,self.state,0])[:n]
        if typ==0xa1 and req==5:return bytes([self.state])[:n]
        return super().control(setup,payload)
