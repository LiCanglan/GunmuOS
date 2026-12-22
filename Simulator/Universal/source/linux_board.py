"""F1C100S / F1C200S direct Linux boot and virtual peripherals for EPASS NAND images."""
from fdt import unpack,pack,s,be,u
from chip import Chip
from pathlib import Path
import pcb_storage
import time,struct,re,collections,zlib,threading,logging,os,mmap,hashlib
from PIL import Image
from firmware import media_layout,media_app,device_tree,partitions,dtb
from fel_device import SIZE,require
from board import PANEL_HZ
from pcb import Board, OSC as OSCILLATOR, lcd_ticks, battery_raw, TWI, RTP
VBLANK_TICKS=OSCILLATOR//PANEL_HZ
from unicorn import *
from unicorn.arm_const import *
import lz4.block
def kernel(blob):
    # The payload may sit inside a zImage stub, a FIT node or an appended
    # boot partition. Locate the compression header rather than a fixed build.
    if blob[36:40]==bytes.fromhex('18286f01'):stub=0
    else:stub=max(0,blob.find(bytes.fromhex('18286f01'))-36)
    if blob[stub+36:stub+40]==bytes.fromhex('18286f01'):blob=blob[stub:]
    for match in re.finditer(rb'\x02\x21\x4c\x18|\x1f\x8b\x08',blob):
        offset=match.start()
        try:
            if blob[offset]==31:
                raw=zlib.decompressobj(31).decompress(blob[offset:],32<<20)
            else:
                n=struct.unpack_from('<I',blob,offset+4)[0]
                if not 1000<n<=len(blob)-offset-8:continue
                raw=lz4.block.decompress(blob[offset+8:offset+8+n],32<<20)
            if b'Linux version ' in raw and len(raw)<32<<20:return raw
        except (zlib.error,struct.error,lz4.block.LZ4BlockError):pass
    if b'Linux version ' in blob and b'spi_mem_exec_op\0' in blob:return blob
    raise ValueError('没有找到可解压的 ARM Linux 内核（支持 gzip / LZ4）')

def boot_image(nand,chip=Chip.F1C200S):
    # Stock board location first, then any erase-block aligned boot tree.
    offsets=[0x100000]+[i for i in range(0,16<<20,131072) if i!=0x100000 and nand[i:i+4]==b'\xd0\r\xfe\xed']
    for offset in offsets:
        boot=nand[offset:offset+(8<<20)]
        try:tree,fit=device_tree(boot)
        except ValueError:continue
        if '/soc' in tree:break
    else:raise ValueError('没有找到 F1C 系列的设备树或 FIT，按 5 进入 FEL')
    parts=partitions(tree)
    root,size=parts.get('rootfs',(0x700000 if fit else 0x680000,0))
    if fit:
        image=None
        for k,v in dtb(boot).items():
            if k.startswith('/images/') and v.get('type')==b'kernel\0' and 'data' in v:
                image=kernel(v['data'])
                break
        if image is None:image=kernel(nand[offset:root] if root>offset else boot)
    else:
        start,n=parts.get('kernel',(offset+0x20000,0x600000))
        image=kernel(nand[start:start+min(n,16<<20)])
    args=tree.get('/chosen',{}).get('bootargs',b'').rstrip(b'\0').decode('ascii','ignore')
    # Shared board trees may carry the SPI NOR command line even when
    # an actual UBI volume has been flashed on the NAND side.
    ubi=any(nand[x:x+4]==b'UBI#' for x in range(root,min(SIZE,root+(2<<20)),131072))
    if 'root=' not in args or (ubi and ('root=/dev/mtdblock' in args or 'rootfstype=squashfs' in args)):
        args='root=ubi0:rootfs rootfstype=ubifs ubi.mtd=rootfs '
        if not fit:args+='console=tty0 fbcon=rotate:2 '
        args+=('ro ubi.mtd=data init=/preinit' if 'data' in parts and b'preinit' in nand[root:root+(24<<20)] else 'rw')
    tree.setdefault('/chosen',{})
    return image,configure(tree,args,chip),not fit,root,min(SIZE,root+(size or SIZE))

def configure(tree,args,chip=Chip.F1C200S):
    # The simulated bootloader describes one DDR bank. Never edit the
    # flashed tree or expose a second memory node from a previous boot.
    for k in list(tree):
        if k=='/memory' or k.startswith('/memory@'):
            del tree[k]
    tree['/memory@80000000']={'device_type':s('memory'),'reg':be(0x80000000,chip.ram)}
    tree['/chosen']['bootargs']=s('console=ttyS0,115200 earlycon=uart8250,mmio32,0x01c25000 panic=0 '+args)
    # Only advertise implemented peripheral blocks to Linux. The SPI memory
    # controller transfers directly into guest RAM without a separate DMA engine.
    for k,v in tree.items():
        if k.startswith('/soc/') and k.count('/')==2:
            if k==RTP or (k==TWI and TWI+"/lsm6ds3@6a" in tree):continue
            if not any(a in k for a in ('sram-controller','clk@','clock@','interrupt-controller','pinctrl','timer@','serial@1c25000','spi@1c05000','lcd-controller','display-','lradc','pwm')):
                v['status']=s('disabled')
        if 'spi@1c05000' in k:
            v.pop('dmas',None);v.pop('dma-names',None)
    return pack(tree)

PC=UC_ARM_REG_PC
PSR=UC_ARM_REG_CPSR
ERASED_BLOCK=b'\xff'*(128<<10)

class System:
 def __init__(self,image,dt,nand,console):
    self.output=console
    self.slicer=None
    self.quantum=350_000
    self.blocks=set()
    self.dirty=set()
    self.modified=False
    m=self.m=Uc(UC_ARCH_ARM,UC_MODE_ARM)
    m.ctl_set_cpu_model(UC_CPU_ARM_926)
    self.read=m.reg_read;self.write=m.reg_write
    tree=unpack(dt)
    self.board=Board(tree)
    bank=tree['/memory@80000000']['reg']
    require(len(bank)==8 and u(bank)==0x80000000,'DDR 地址无效')
    self.ram_bytes=u(bank,4)
    self.chip=Chip(self.ram_bytes>>20)
    require(self.chip.ram==self.ram_bytes,'DDR 大小无效')
    # The stock boot command loads the DTB at +12 MiB. Place it above
    # larger decompressed kernels in the same physical bank.
    dt_offset=max(0xc00000 if self.ram_bytes==32<<20 else 0x3000000,
                  (0x8000+len(image)+0xffff)&~0xffff)
    require(dt_offset+len(dt)<=self.ram_bytes,'内存不足以装入 Linux 和设备树')
    dt_addr=0x80000000+dt_offset
    m.mem_map(0x80000000,self.ram_bytes)
    m.mem_map(0,0x10000)
    self.reg=collections.defaultdict(int)
    self.timer=0
    self.vblank=0
    self.frames=0
    self.keys=collections.deque()
    self.nextkey=0
    self.expire=0
    self.irq=0
    self.spi=0
    self.nand=nand
    self.cache=bytearray(b'\xff'*2112)
    self.row=0
    self.feature={0xa0:0,0xb0:0x18}
    self.console=bytearray()
    # 24 MHz oscillator, CPU and peripheral PLLs and the AHB clock mux.
    self.reg[0x20000]=0x90001800
    self.reg[0x20028]=0x90000b00
    self.reg[0x20050]=0x20000
    self.reg[0x20054]=0x3100
    self.board.frequency(self.reg)
    self.reg[0x27010]=0xf8
    self.reg[0x27020]=0x3a
    self._frac=0
    self._running=False
    self._counted=0
    self._oob={}
    self._wel=False
    self.reg[0x20800+0xb8]=0xffffffff
    m.mmio_map(0x1c00000,0x400000,self.r,None,self.w,None)
    m.mem_write(0x80008000,image)
    m.mem_write(dt_addr,dt)
    self.write(PSR,0xd3)
    self.write(UC_ARM_REG_R1,0xffffffff)
    self.write(UC_ARM_REG_R2,dt_addr)
    self.write(PC,0x80008000)
    self.wfis={0xc0008004+m.start() for m in re.finditer(bytes.fromhex('900f07ee'),image)}
    idle=image.find(bytes.fromhex('00300fe18030c3e303f021e11080bde8'))
    # Interrupts can be masked across WFI. Stop at the first unmask on return.
    if idle>=0:
        wake=0xc0008000+idle+12
        m.hook_add(UC_HOOK_CODE,lambda m,pc,n,d:m.emu_stop() if self.irq else None,begin=wake,end=wake)
    m.hook_add(UC_HOOK_MEM_INVALID,self.invalid)
    m.hook_add(UC_HOOK_INTR,self.intr)
    base=0xc0008000
    # Linux 5.4 __ksymtab and the ARM EABI spi_mem_op layout. The guest
    # NAND, MTD, UBI and UBIFS drivers run unchanged above this boundary.
    require(b'spi_mem_exec_op\0' in image,'此内核没有导出 SPI NAND 接口 spi_mem_exec_op')
    name=base+image.index(b'spi_mem_exec_op\0')
    entry=image.find(struct.pack('<I',name))
    require(entry>=4,'内核 SPI 接口表布局不兼容')
    func=struct.unpack_from('<I',image,entry-4)[0]
    require(base<=func<base+len(image),'此内核的 SPI 函数地址布局不兼容')
    m.hook_add(UC_HOOK_CODE,self.memop,begin=func,end=func)
 def player_budget(self):
    self.output(self.board.describe())
    try:
        from arm_slice import ArmSlice
        self.slicer=ArmSlice(self.m)
    except (ImportError,AttributeError,OSError) as exc:
        self.output('ARM instruction counter fallback: '+str(exc))
        # Maintain elapsed time on hosts without the optimized DLL as well.
        from types import SimpleNamespace
        budget=SimpleNamespace(remaining=0)
        def basic(m,pc,n,d):
            if budget.remaining<=0:m.emu_stop()
            else:budget.remaining-=max(1,n>>(1 if self.read(PSR)&32 else 2))
        def start(entry,limit):
            budget.remaining=limit
            self.m.emu_start(entry,0xffffffff)
        self.m.hook_add(UC_HOOK_BLOCK,basic)
        self.slicer=SimpleNamespace(budget=budget,start=start)
    self.output('ARM926 ARM/Thumb TB timing / estimated CPI, Linux timer & panel IRQ')
 def _sync(self):
    if not self._running:return
    n=self.quantum-self.slicer.budget.remaining-self._counted
    if n<=0:return
    self._counted+=n
    b=self.board
    b.instructions+=n
    dt,self._frac=divmod(n*OSCILLATOR+self._frac,b.ips)
    b.cpu_ticks+=dt
    self.timer+=dt
 def _deadline(self):
    events=[self.timer+OSCILLATOR//100]
    if self.reg[0x20c10]&1 and self.reg[0x20c00]&1:events.append(self.expire)
    if self.reg[0xc004]&0x80000000 and self.reg[0x20420]&(1<<29):events.append(self.vblank)
    if self.keys and self.reg[0x23404]:events.append(self.nextkey)
    if self.board.adc_due:events.append(self.board.adc_due)
    if self.board.twi and self.board.twi.due:events.append(self.board.twi.due)
    return min(events)
 def _run(self,entry):
    if not self.slicer:self.player_budget()
    until=max(1,min(OSCILLATOR//500,self._deadline()-self.timer))
    self.quantum=max(2048,min(500000,self.board.ips*until//OSCILLATOR))
    self._counted=0
    self._running=True
    try:self.slicer.start(entry,self.quantum)
    finally:
        self._sync()
        self._running=False
 def _program(self,start,data):
    # Keep an already erased block shared with the read-only NAND mapping.
    end=start+len(data)
    if self.nand[start:end]==data:return
    self.nand[start:end]=data
    self.blocks.add(start>>17)
    self.dirty.add(start>>17)
    self.modified=True
 def memop(self,m,pc,sz,data):
    r=self.read(UC_ARM_REG_R1)
    buf=m.mem_read(r-0x40000000,44)
    op=buf[1]
    addr=struct.unpack_from('<I',buf,16)[0]
    direction,n,p=struct.unpack_from('<III',buf,32)
    self.spi+=1
    if n>2112:raise ValueError('NAND 页长度异常')
    p-=0x40000000
    tx=m.mem_read(p,n) if n and direction==2 else b''
    out=None
    self._sync()
    self.timer+=self.board.spi_cost(op,n,bool(self.feature[0xb0]&16))
    if op in (0x13,0x10,0xd8):require(addr<SIZE//2048,'NAND 行地址越界')
    if op in (0x03,0x0b,0x6b,0x3b,0xeb,0xbb,2,0x32,0x84,0x34):
        require(addr+n<=2112,'NAND 列地址越界')
    if op==0x9f:out=b'\x00\xef\xaa\x21'
    elif op==0x0f:out=bytes([self.feature.get(addr,0)|(2 if self._wel and addr==0xc0 else 0)])
    elif op in (6,4,0xff):self._wel=op==6
    elif op in (0x10,0xd8) and not self._wel:self.feature[0xc0]=8 if op==0x10 else 4
    elif op==0x1f:self.feature[addr]=tx[0]
    elif op==0x13:
        self.row=addr
        self.cache[:2048]=self.nand[addr*2048:addr*2048+2048]
        self.cache[2048:]=self._oob.get(addr,b'\xff'*64)
        self.feature[0xc0]=0
    elif op in (0x03,0x0b,0x6b,0x3b,0xeb,0xbb):out=bytes(self.cache[addr:addr+n])
    elif op in (2,0x32,0x84,0x34):
        if op in (2,0x32):self.cache[:]=b'\xff'*2112
        self.cache[addr:addr+n]=tx
    elif op==0x10:
        start=addr*2048
        require(start+2048<=SIZE,'NAND 写越界')
        # NAND programming only clears bits. OOB is volatile: the
        # original raw NAND and .changes formats contain main data only.
        old=self.nand[start:start+2048]
        new=bytes(self.cache[:2048])
        if old!=b'\xff'*2048:
            new=(int.from_bytes(old,'little')&int.from_bytes(new,'little')).to_bytes(2048,'little')
        self._program(start,new)
        spare=self.cache[2048:]
        if spare!=b'\xff'*64:
            self._oob[addr]=bytes(a&b for a,b in zip(spare,self._oob.get(addr,b'\xff'*64)))
        self.feature[0xc0]=0
        self._wel=False
    elif op==0xd8:
        start=(addr&~63)*2048
        require(start+131072<=SIZE,'NAND 擦除越界')
        self._program(start,ERASED_BLOCK)
        for page in range(addr&~63,(addr&~63)+64):self._oob.pop(page,None)
        self.feature[0xc0]=0
        self._wel=False
    elif op not in (6,4,0xff):raise ValueError(('spi',hex(op)))
    if out is not None:m.mem_write(p,out[:n])
    self.write(UC_ARM_REG_R0,0)
    self.write(PC,self.read(UC_ARM_REG_LR))
 def intr(self,m,n,data):
    pc=self.read(PC); psr=self.read(PSR)
    if n not in (1,2,3,4):
        raise ValueError(f'ARM exception {n} at {pc:08x}')
    if n in (3,4):
        # Unicorn 2.1.4 x64 ARM contexts serialize the fault syndrome at
        # this offset. Copy FAR/FSR to CP15 before entering the abort vector.
        ctx=bytes(m.context_save())
        require(len(ctx)==4340,'Unicorn 版本不匹配')
        fsr,va=struct.unpack_from('<IQ',ctx,3068)
        m.cpr_write(15,0,5,0,int(n==3),0,0,fsr)
        if n==4:m.cpr_write(15,0,6,0,0,0,0,va)
    self.write(PSR,(psr&~0x0600fc3f)|(0,0x9b,0x93,0x97,0x97)[n])
    self.write(UC_ARM_REG_SPSR,psr)
    self.write(UC_ARM_REG_LR,pc+(0,2 if psr&32 else 4,0,4,8)[n])
    self.write(PC,0xffff0000+4*n)
 def invalid(self,m,access,addr,size,val,data):
    logging.error('ARM bus fault %x at %x',addr,self.read(PC))
    return False
 def r(self,m,a,n,data):
    if a==0x24824 and self.board.adc:return self.board.raw
    if a==0x24820 and self.board.adc:return 1500
    if a==0x25014:return 0x60
    if a==0x25008:return 0xc1 if self.reg[a]&1 else 1
    if a==0x25004:return self.reg[a]&15
    if a==0x25018:return 0x90 if self.reg[0x25010]&0x10 else 0xb0
    if a==0x2509c:return 1
    if a==0x25000:return 1
    if a==0x260804:return self.reg[a]
    if a==0x260870:return self.reg[a]&~1
    if a==0x2507c:return 6
    if a==0x20c28:
        self._sync()
        return ~self.timer&0xffffffff
    if a==0x20400:return self.irq*4
    return self.reg[a]
 def w(self,m,a,n,val,data):
    if a==0x25000:
        if not self.reg[0x2500c]&128:
            self.console.append(val&255)
            if val==10:
                self.output(self.console.decode('utf8','replace').rstrip())
                self.console.clear()
        return
    b=self.board
    if a in (0x20000,0x20050,0x20c10,0x24810,0x2700c):self._sync()
    if b.twi:
        if a==0x2700c:val=b.twi.write(self,val)
        if a==0x27018:
            b.twi.status=0xf8
            b.twi.due=0
            val=0
    if b.adc:
        if a==0x24814:
            if self.irq==20:self.irq=0
            self.reg[a]&=~val
            return
        if a==0x24810:
            val&=~16
            b.adc_due=self.timer+OSCILLATOR*8//1000 if val&65536 and self.reg[0x24804] in (0x30,0x31) else 0
    if a in (0x20c10,0x20c20):val&=~2
    if a==0x20c04 and self.irq==13:self.irq=0
    if a==0xc004 and self.irq==29 and not val&0x8000:self.irq=0
    if a==0x23408:
        if self.irq==22:self.irq=0
        val=0
    if a==0x20c10 and val&1:self.expire=self.timer+self.reg[0x20c14]
    if a<0x20030 and a>=0x20000:val|=1<<28
    self.reg[a]=val
    if a in (0x20000,0x20050):
        b.frequency(self.reg)
        self._frac=0
    if a in (0x20010,0x20118,0xc044,0xc04c,0xc050):b.panel=lcd_ticks(self.reg)
 def step(self):
        waiting=self.read(PC) in self.wfis
        b=self.board
        # Simulated elapsed time is CPU work, synchronous peripheral
        # stalls, or WFI to the next event. Never add a fixed IRQ quantum.
        if self.irq==20 and not (self.reg[0x20420]&(1<<20) and self.reg[0x24814]&65536):self.irq=0
        if b.pending_work and not self.irq:
            # The host NV12 filter replaces ARM work. Split the charge
            # across IRQ intervals rather than blocking all IRQs for a frame.
            take=min(b.pending_work,max(1,b.ips//500))
            b.pending_work-=take
            elapsed=take*OSCILLATOR//b.ips
            b.filter_ticks+=elapsed
            self.timer+=elapsed
        elif waiting and not self.irq:
            idle=max(0,self._deadline()-self.timer)
            b.idle_ticks+=idle
            self.timer+=idle
        if b.twi and not self.irq:b.twi.fire(self)
        if b.adc_due and not self.irq and self.timer>=b.adc_due and self.reg[0x20420]&(1<<20):
            b.raw=battery_raw()
            b.adc_due=0
            b.samples+=1
            self.reg[0x24814]|=65536
            self.irq=20
        if self.keys and not self.irq and self.reg[0x23404] and self.timer>=self.nextkey:
            code,down=self.keys.popleft()
            self.reg[0x2340c]=b.keys[code-2]
            self.reg[0x23408]=2 if down else 16
            self.irq=22
            self.nextkey=self.timer+(b.key_down_ticks if down else b.key_up_ticks)
        if self.reg[0xc004]&0x80000000 and self.timer>=self.vblank and not self.irq and self.reg[0x20420]&(1<<29):
            # Preserve the LCD phase when an IRQ arrives one CPU slice late.
            # Skip missed slots instead of sending a burst of interrupts.
            delay=self.timer-self.vblank if self.vblank else 0
            b.skipped+=delay//b.panel
            self.vblank=self.timer+b.panel-delay%b.panel
            self.reg[0xc004]|=0x8000
            self.irq=29
            self.frames+=1
        psr=self.read(PSR)
        if self.timer>=self.expire and self.reg[0x20c10]&1 and self.reg[0x20c00]&1 and not self.irq:
            self.irq=13
            if self.reg[0x20c10]&128:self.reg[0x20c10]&=~1
            else:self.expire=self.timer+self.reg[0x20c14]
        if self.irq and not (psr&128) and self.reg[0x20420]&(1<<self.irq):
            pc=self.read(PC)
            self.write(PSR,(psr&~0x0600fc3f)|0x92)
            self.write(UC_ARM_REG_SPSR,psr)
            self.write(UC_ARM_REG_LR,pc+4)
            self.write(PC,0xffff0018)
        entry=self.read(PC)|((self.read(PSR)>>5)&1)
        self._run(entry)

 def scanout(self,legacy=False,alpha=False):
    """Read the DMA scanout layers at a vblank, including the indexed UI."""
    r=self.reg
    planes=[]
    for i in range(4):
        if not r[0x260800]&(256<<i):continue
        # The guest console remains mapped beneath the hardware video plane.
        # The desktop codec replaces that plane, including its opaque backing.
        if alpha and i==0:continue
        at=i*4
        stride=r[0x260840+at]>>3
        size=r[0x260810+at]
        w,h=(size&0x1fff)+1,((size>>16)&0x1fff)+1
        if not (1<=w<=1024 and 1<=h<=1024 and 0<stride<=4096):continue
        offset=r[0x260850+at]>>3
        if offset+h*stride>self.ram_bytes:continue
        xy=r[0x260820+at]
        x,y=struct.unpack('<hh',struct.pack('<I',xy))
        if abs(x)>=max(w,360) or abs(y)>=max(h,640):continue
        attr=r[0x260890+at]
        fmt=(r[0x2608a0+at]>>8)&15
        planes.append(((attr>>10)&3,i,offset,x,y,w,h,stride,fmt))
    # Only fbcon is upside-down and padded. LVGL supplies an upright 360 px surface.
    console=legacy and not alpha
    width=384 if console else 360
    # Guest buffers can change in place. Compare visible rows and palette bytes,
    # never the DMA address alone. Unicorn returns a fresh bytearray on each read.
    inputs=[]
    total=0
    valid=False
    for _,i,off,x,y,w,h,stride,fmt in sorted(planes):
        bpp=1 if fmt==3 else 2 if fmt==5 else 4 if fmt in (9,10) else 0
        if not bpp or stride<w*bpp:continue
        valid=True
        if x>=width or x+w<=0 or y>=640 or y+h<=0:continue
        first=max(0,-y)
        rows=min(h,640-y)-first
        data=self.m.mem_read(0x80000000+off+first*stride,stride*rows)
        palette=struct.pack('<256I',*(r[0x261000+j*4] for j in range(256))) if fmt==3 else None
        inputs.append((x,y+first,w,rows,stride,fmt,palette,data))
        total+=len(data)
    if not valid:
        self._surface=None
        return None
    key=(console,alpha,inputs)
    cached=getattr(self,'_surface',None)
    if cached is not None and cached[0]==key:return cached[1]
    self._surface=None
    output=Image.new('RGBA' if alpha else 'RGB',(width,640))
    for x,y,w,h,stride,fmt,palette,data in inputs:
        if fmt==3:
            src=Image.frombytes('P',(w,h),data,'raw','P',stride)
            src.putpalette(palette,'BGRA')
            src=src.convert('RGBA')
        elif fmt==5:
            src=Image.frombytes('RGB',(w,h),data,'raw','BGR;16',stride)
        else:
            src=Image.frombytes('RGBA',(w,h),data,'raw','BGRA',stride)
            if fmt==9:src=src.convert('RGB')
        if alpha and src.mode=='RGBA':output.alpha_composite(src,(x,y))
        else:output.paste(src,(x,y),src if src.mode=='RGBA' else None)
    if console:output=output.transpose(Image.Transpose.ROTATE_180).crop((0,0,360,640))
    if total<=3<<20:self._surface=(key,output)
    return output

def identify(path):
    if not path.is_file():return ''
    require(path.stat().st_size==SIZE,'虚拟闪存应为 128 MiB')
    return 'NAND'

class Changes:
    """Immutable checkpoints. Only the CPU thread reads the live private mapping."""
    def __init__(self,path,disk):
        self.path=path.with_suffix('.changes')
        digest=hashlib.sha256(disk).digest()
        self.header=b'EPASS-LX1'+digest
        self.compact=b'EPASS-LX2'+digest
        self.disk=disk
        self.records={}
        self.worker=None
        self.failure=None

    def restore(self,system):
        if not self.path.exists():return
        bad='虚拟闪存运行数据损坏'
        with self.path.open('rb') as f:
            header=f.read(len(self.header))
            compact=header==self.compact
            if not compact and header!=self.header:return
            if compact:
                meta=f.read(8)
                require(len(meta)==8,bad)
                count,expected=struct.unpack('<II',meta)
                require(count<=1024,bad)
                checksum=0
            seen=set()
            while True:
                b=f.read(12 if compact else 8)
                if not b:break
                require(len(b)==(12 if compact else 8),bad)
                if compact:
                    index,crc,length=struct.unpack('<III',b)
                    require(0<length<=132000 and index not in seen,bad)
                    data=f.read(length)
                    require(len(data)==length,bad)
                    checksum=zlib.crc32(data,zlib.crc32(b,checksum))
                    try:block=lz4.block.decompress(data,uncompressed_size=131072)
                    except lz4.block.LZ4BlockError as ex:raise ValueError(bad) from ex
                else:
                    index,crc=struct.unpack('<II',b)
                    block=f.read(131072)
                require(index<1024 and len(block)==131072 and zlib.crc32(block)==crc,bad)
                seen.add(index)
                start=index<<17
                if self.disk[start:start+131072]==block:continue
                self.disk[start:start+131072]=block
                system.blocks.add(index)
                if compact:self.records[index]=b+data
            if compact:require(count==len(seen) and checksum==expected,bad)

    def _snapshot(self,system):
        # Small journals keep the legacy layout. UBI often updates hundreds
        # of identical erase headers. Never reread all of them on a settings edit.
        if len(system.blocks)<32:
            self.records.clear()
            records=[]
            for index in sorted(system.blocks):
                start=index<<17
                block=bytes(self.disk[start:start+131072])
                records.append(struct.pack('<II',index,zlib.crc32(block))+block)
            return self.header,records
        dirty=getattr(system,'dirty',system.blocks)
        missing=system.blocks-self.records.keys()
        prev=None
        for index in sorted(dirty|missing):
            start=index<<17
            block=bytes(self.disk[start:start+131072])
            if block!=prev:
                data=lz4.block.compress(block,store_size=False)
                crc=zlib.crc32(block)
                prev=block
            self.records[index]=struct.pack('<III',index,crc,len(data))+data
        records=[self.records[i] for i in sorted(system.blocks)]
        checksum=0
        for r in records:checksum=zlib.crc32(r,checksum)
        return self.compact+struct.pack('<II',len(records),checksum),records

    def _write(self,header,records):
        temp=self.path.with_suffix('.new')
        try:
            with temp.open('wb',buffering=1<<20) as f:
                f.write(header)
                f.writelines(records)
                f.flush()
                os.fsync(f.fileno())
            temp.replace(self.path)
        except Exception as ex:
            self.failure=ex

    def _finish(self):
        if self.worker:
            self.worker.join()
            self.worker=None
        if self.failure is not None:raise self.failure

    def save(self,system,background=False):
        if background and self.worker and self.worker.is_alive():return
        self._finish()
        if not system.modified:return
        snapshot=self._snapshot(system)
        if background:
            self.worker=threading.Thread(target=self._write,args=snapshot,name='NAND checkpoint')
            self.worker.start()
        else:
            self._write(*snapshot)
            self._finish()
        if hasattr(system,'dirty'):system.dirty.clear()
        system.modified=False

class Linux(threading.Thread):
    def __init__(self,home,layout=None,chip=None):
        self.chip=chip or Chip.load(home)
        super().__init__(daemon=True,name='EPASS Linux')
        self.path=home/'VirtualFlash'/'nand.bin'
        self.standalone=None
        self.legacy=False
        self.external_app=False
        self.video=None
        self.halt=threading.Event()
        self.paused=False
        self._frame=None
        self.error=''
        self.kernel_name=""
        self.history=()
        self.lines=0
        self.system=None
        self.mounted=False
        self.launched=False
        self.started=time.monotonic()
        self.status='读取虚拟闪存'
        self.poweroff=False
        self.reboot=False
    @property
    def frame(self):
        # The GUI consumes the most recent complete frame, including while
        # Linux is busy executing a long slice or committing flash changes.
        video=self.video
        if video:
            picture=video.present()
            if picture is not None:return picture
        return self._frame
    def stop(self):
        self.halt.set()
    def edge(self,key,down):
        if self.system and key in (2,3,4,5) and (len(self.system.keys)<20 or not down):
            self.system.keys.append((key,down))
    def console(self,line):
        # UART FIFO loopback test bytes precede the first normal console record.
        line=line[line.rfind('[    '):] if '[    ' in line else line
        line=''.join(c for c in line if c.isprintable()).strip()
        if not line:return
        self.stream.write(line+'\n')
        self.history=(*self.history[-30:],line[-145:])
        self.lines+=1
        if getattr(self.video,'app_bridge',False):
            if 'EPASS:app-enter' in line:
                self.external_app=True
                v=self.video
                v.state=v.initial_frame=v.layer=v.notice=None
                v.await_panel=False
                v.close()
                if getattr(v,'pool',None):
                    from guest_dma import GuestPool
                    v.pool=GuestPool()
                    b=v.cpu.board
                    b.need_slots=b.live_slots=0
                    b.dma_error=''
                self._frame=None
            if 'EPASS:app-return' in line:
                self.external_app=False
                self._frame=None
        if 'FS size: ' in line and self.system:
            m=re.search(r'UBIFS \(ubi(\d+):0\): FS size: (\d+) bytes',line)
            if m:
                try:pcb_storage.mount(self.path.parent.parent/'Electric Pass',self.system,int(m[1]),int(m[2]))
                except OSError as ex:logging.warning('USB volume size: %s',ex)
        if 'Linux version ' in line:
            self.status='启动 Linux'
            match=re.search(r'Linux version ([0-9A-Za-z._+-]+)',line)
            if match:self.kernel_name='Linux '+match.group(1)
        if 'attaching mtd' in line:self.status='挂载分区'
        if 'VFS: Mounted root' in line:self.mounted=True
        if 'as init process' in line:self.status='启动系统服务'
        if 'first boot: starting' in line:self.status='启动快速上手'
        if 'starting /root/app_' in line:
            self.launched=True
            self.status='启动主程序'
        if 'Kernel panic - not syncing:' in line:self.error=line.split('syncing:')[-1].strip()
        if 'reboot: Power down' in line or 'reboot: System halted' in line:self.poweroff=True
        if 'reboot: Restarting system' in line:self.reboot=True
    def run(self):
        try:
            import msvcrt
            with (self.path.parent/'usb.lock').open('a+b') as lock:
                try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
                except OSError:raise ValueError('另一个窗口正在使用这份闪存')
                require(identify(self.path),'未找到虚拟闪存')
                with self.path.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_COPY) as nand, \
                     (self.path.parent/'linux.log').open('w',encoding='utf-8',buffering=1) as self.stream:
                    self.console(f'EPASS  /  SPI NAND  /  0.3.1 HSD  /  {self.chip.label}')
                    image,dt,self.legacy,root,end=boot_image(nand,self.chip)
                    journal=Changes(self.path,nand)
                    cpu=self.system=System(image,dt,nand,self.console)
                    journal.restore(cpu)
                    self.start_wall=time.monotonic()
                    self.mode='native LCD'
                    self.report_file=self.path.parent/'板级仿真.txt'
                    pcb_storage.volumes.pop(pcb_storage.key(self.path.parent.parent/'Electric Pass'),None)
                    try:
                        cpu.player_budget()
                        try:
                            app=media_app(nand,root,end)
                            mode=media_layout(app)
                            if mode=='standalone':self.standalone=app
                            elif mode=='overlay':
                                from video21 import Video21
                                self.video=Video21(cpu,self.path.parent.parent,app)
                            elif mode=='cedrus':
                                from video3 import Video3
                                self.video=Video3(cpu,self.path.parent.parent,app)
                            if self.video or self.standalone:self.mode=mode
                            self.console('Display adapter: '+self.mode)
                        except Exception as ex:
                            self.console('Native LCD / optional media bridge unavailable: '+str(ex))
                        self.emulate(cpu,journal)
                    finally:
                        pcb_storage.report(cpu,self.video,self.mode,self.report_file,time.monotonic()-self.start_wall)
                        if self.video:self.video.close()
                        self.video=None
                        if self.mounted and not self.error:journal.save(cpu)
                        else:journal._finish()
                        self.system=None
        except Exception as e:
            logging.exception('Linux boot')
            self.error=str(e) or type(e).__name__
    def emulate(self,cpu,journal):
        save_at=time.monotonic()+6
        report_at=0
        reported=None
        refresh=0
        last_scan=visible=None
        deadline=None
        while not (self.halt.is_set() or self.error or self.poweroff or self.reboot):
            if self.paused:
                deadline=None
                if self.video:self.video.update(time.monotonic(),True)
                self.halt.wait(.15)
                continue
            n=cpu.frames
            ticks=cpu.timer
            cpu.step()
            cpu.board.virtual=cpu.timer/OSCILLATOR
            now=time.monotonic()
            # During playback the guest VBLANK and the CPU deadline already
            # pace us at the panel rate. A second wall-clock check used to
            # discard a slide step whenever the next IRQ was slightly early.
            if cpu.frames!=n and (now>=refresh or (self.video and self.video.state)):
                # A guest may raise an upright UI plane before scheduling
                # any video. Only fbcon uses rotated scanout.
                overlay=self.video and (self.video.state or (
                    getattr(self.video,'await_panel',False) and self.video.stream))
                im=cpu.scanout(self.legacy and not self.external_app,alpha=bool(overlay))
                if im is not last_scan:
                    last_scan=im
                    visible=im if im is not None and im.getbbox() else None
                if overlay:self.video.layer=visible
                elif visible is not None:self._frame=visible
                # Keep the next slot on the display timeline despite wake-up jitter.
                refresh=max(now-.006,refresh)+1/PANEL_HZ if cpu.slicer else now+.015
            if self.video and self.video.state:
                self.video.update(now)
            if now>report_at:
                stream=getattr(self.video,'stream',None)
                stamp=(self.mounted,self.launched,cpu.board.media_limit,getattr(stream,'info',''),
                       getattr(stream,'error',''),cpu.board.live_slots,bool(cpu.board.samples))
                if reported!=stamp:
                    reported=stamp
                    pcb_storage.report(cpu,self.video,self.mode,self.report_file,now-self.start_wall)
                report_at=now+1.0
            if now>save_at and self.mounted:
                journal.save(cpu,background=True)
                save_at=now+6
            if cpu.timer>=ticks:
                # A fast host must not run the player clock, auto-repeat or
                # transitions faster than real time. Drop debt after a stall.
                now=time.monotonic()
                if deadline is None:deadline=now
                deadline=max(now-.005,deadline+(cpu.timer-ticks)/OSCILLATOR)
                if deadline-now>=.001:
                    if deadline-now<=.012:time.sleep(deadline-now)
                    else:self.halt.wait(min(.02,deadline-now))

