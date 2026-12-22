"""F1C200s FEL USB peripheral and xfel SPI command interpreter.

Only the EPASS flasher's SRAM, SPI and watchdog are implemented. No uploaded
code runs on the PC. The backing store is a disposable staging copy.
"""
import time, mmap, os, shutil, struct
from collections import deque
from pathlib import Path

PAGE, BLOCK, SIZE = 2048, 131072, 128 << 20
BLANK = b'\xff' * BLOCK
VERSION = struct.pack('<8sIIHBBI8x', b'AWUSBFEX', 0x166300, 1, 1, 0, 0x2c, 0x7e00)
ACK = b'AWUS' + bytes(9)
WDT = 0x01c20ca0

def require(ok, message):
    if not ok:
        raise ValueError(message)

class Flash:
    def __init__(self, folder):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder/'writing.bin'
        self.current = folder/'nand.bin'
        self.closed = False
        self.sealed = False
        self.dirty = False
        self.last_io = 0.
        self.programmed = bytearray(SIZE//PAGE)
        self.erased = self.written = self.high = 0
        if self.current.exists():
            require(self.current.stat().st_size == SIZE, '虚拟闪存大小异常')
            shutil.copyfile(self.current, self.path)
        else:
            with self.path.open('wb') as f:
                for _ in range(SIZE // BLOCK):
                    f.write(BLANK)
        with self.path.open('r+b') as f:
            self.disk = mmap.mmap(f.fileno(), SIZE)
        self.cache = bytearray(BLANK[:PAGE+64])
        self.features = {0xb0:0x18}
        self.enabled = False

    def transfer(self, tx, count):
        if not tx:
            require(not count, 'SPI 缺少指令')
            return b''
        op = tx[0]
        data = b''
        if op == 0x9f:
            data = b'\xef\xaa\x21\x00'
        elif op == 0xff:
            self.enabled = False
        elif op == 0x06:
            self.enabled = True
        elif op == 0x04:
            self.enabled = False
        elif op == 0x0f:
            data = bytes([2 * self.enabled if tx[1] == 0xc0 else self.features.get(tx[1],0)])
        elif op == 0x1f:
            self.features[tx[1]] = tx[2]
        elif op in (0x02, 0x84, 0x03, 0x0b):
            col = int.from_bytes(tx[1:3], 'big')
            n = count if op in (0x03, 0x0b) else len(tx)-3
            require(len(tx)>=3 and col+n<=len(self.cache), 'SPI 列地址超出范围')
            if op in (0x03, 0x0b):
                data = self.cache[col:col+n]
            else:
                if op == 0x02:
                    self.cache[:] = BLANK[:len(self.cache)]
                self.cache[col:col+n] = tx[3:]
        elif op in (0xd8,0x10,0x13):
            require(not self.sealed,'本次虚拟闪存写入已结束')
            pos = int.from_bytes(tx[1:4], 'big') * PAGE
            require(len(tx)==4 and pos < SIZE, 'SPI 行地址超出范围')
            if op == 0x13:
                self.cache[:PAGE] = self.disk[pos:pos+PAGE]
                self.cache[PAGE:] = BLANK[:64]
            else:
                require(self.enabled and not self.features.get(0xa0), '闪存未使能写入')
                self.enabled = False
                self.last_io = time.monotonic()
                self.dirty = True
                if op == 0xd8:
                    pos -= pos % BLOCK
                    self.disk[pos:pos+BLOCK] = BLANK
                    self.programmed[pos//PAGE:(pos+BLOCK)//PAGE] = bytes(BLOCK//PAGE)
                    self.erased += 1
                else:
                    old = int.from_bytes(self.disk[pos:pos+PAGE], 'little')
                    val = int.from_bytes(self.cache[:PAGE], 'little')
                    self.disk[pos:pos+PAGE] = (old & val).to_bytes(PAGE, 'little')
                    self.programmed[pos//PAGE] = 1
                    self.written += PAGE
                    self.high = max(self.high,pos+PAGE)
        else:
            raise ValueError(f'暂不支持的 NAND 操作 {op:02X}')
        return data[:count].ljust(count,b'\xff')

    def close(self):
        if not self.closed:
            try:
                self.disk.flush()
            finally:
                self.disk.close()
                self.closed = True

    def commit(self):
        self.close()
        require(self.dirty, '尚未写入数据')
        if self.current.exists():
            # Keep a rollback copy of both components before the atomic swap.
            backup=self.current.parent/'previous'
            backup.mkdir(exist_ok=True)
            for old in (self.current,self.current.with_suffix('.changes')):
                target=backup/old.name
                if old.exists():
                    tmp=backup/(old.name+'.tmp')
                    shutil.copyfile(old,tmp)
                    os.replace(tmp,target)
                else:target.unlink(missing_ok=True)
        os.replace(self.path,self.current)

class FEL:
    def __init__(self, flash):
        self.flash = flash
        self.ram = bytearray(65536)
        self.wdt = bytearray(32)
        self.reset_requested = False
        self.commands = 0
        self.cbuf = 0
        self.ddr = False
        self.env = None
        self.bootinfo = bytearray(4096)
        self.bootcode = bytearray(4*1024*1024)
        self.bootlen = 0
        self.dfu_ready = False
        self.clear()

    def clear(self):
        self.remaining = 0
        self.body = bytearray()
        self.pending = None
        self.reads = deque()
        self.out = bytearray()

    def region(self, addr, size):
        if 0 <= addr <= addr+size <= len(self.ram):
            return memoryview(self.ram)[addr:addr+size]
        if WDT <= addr <= addr+size <= WDT+32:
            return memoryview(self.wdt)[addr-WDT:addr-WDT+size]
        if self.ddr:
            for base,area in ((0x80000000,self.bootinfo),(0x81700000,self.bootcode)):
                if base<=addr<=addr+size<=base+len(area):
                    return memoryview(area)[addr-base:addr-base+size]
        raise ValueError(f'未映射 FEL 地址 {addr:08X} / {size}')

    def spi_run(self):
        stream = bytes(self.ram[0x9800:0x9800+self.cbuf])
        cursor = 0
        tx = None
        def take(n):
            nonlocal cursor
            cursor += n
            require(cursor<=len(stream),'SPI 命令截断')
            return stream[cursor-n:cursor]
        while cursor<len(stream):
            cmd = take(1)[0]
            if cmd == 0:
                require(tx is None,'SPI 事务未结束')
                return
            if cmd in (1,8):  # init, wait for ready (synchronous NAND)
                continue
            if cmd == 2:
                require(tx is None,'SPI 重复选中')
                tx = bytearray()
                continue
            require(tx is not None,'SPI 未选中')
            if cmd == 3:
                self.flash.transfer(tx,0)
                tx = None
            elif cmd == 4:
                tx.extend(take(take(1)[0]))
            elif cmd in (5,6):
                addr,n = struct.unpack('<II',take(8))
                require(n <= 4096 and len(tx)+n<=8192, 'SPI 数据过长')
                buf = self.region(addr,n)
                if cmd == 5:
                    tx.extend(buf)
                else:
                    buf[:] = self.flash.transfer(tx,n)
                    tx.clear()
            else:
                raise ValueError(f'未知 SPI 指令 {cmd:02X}')
        raise ValueError('SPI 缺少结束标志')

    def write(self,data):
        if self.pending is not None:
            addr,n = self.pending
            require(len(data)==n,'FEL 写入长度错误')
            self.region(addr,n)[:] = data
            if addr==0x8800:
                self.cbuf=0
            if addr>=0x81700000:
                require(addr==0x81700000+self.bootlen,'felboot 分块不连续')
                self.bootlen+=len(data)
            if addr == 0x9800:
                require(n<=4096,'SPI 命令过长')
                self.cbuf = n
            if addr == WDT+0x10 and int.from_bytes(data,'little')==0x14af:
                self.reset_requested = bool(self.wdt[0x18]&1)
            self.pending = None
        else:
            require(len(data)==16 and not self.reads, 'FEL 指令顺序异常')
            op,addr,n,_ = struct.unpack('<4I',data)
            self.commands += 1
            if op == 1:
                self.reads.append(VERSION)
            elif op == 0x101:
                self.region(addr,n)
                self.pending = (addr,n)
                return
            elif op == 0x103:
                self.reads.append(bytes(self.region(addr,n)))
            elif op == 0x102 and addr==0x8800:
                # xfel supplies a command buffer for SPI. The DDR init
                # handoff has no SPI buffer and doesn't run code on Windows.
                if not self.cbuf:
                    self.ddr=True
                    self.bootlen=0
                    self.bootinfo[:]=bytes(4096)
                else:
                    self.spi_run()
            elif op==0x102 and addr==0x81700000:
                h=self.bootinfo
                require(self.ddr and self.bootlen and h[:8]==b'Mostima_', 'V3 启动信息异常')
                require(h[8]==1,'请选择板载存储 NAND')
                n=struct.unpack_from('<I',h,12)[0]
                require(1<=n<=4080 and h[15+n]==0,'启动配置无效')
                self.env=dict(pair.split('=',1) for pair in h[16:15+n].decode('ascii').splitlines())
                require(self.env.get('device_rev')=='0.3','请在 V3 选择 360p 的 0.3/0.4 系列')
                require(self.env.get('screen') in ('hsd','boe','laowu'),'屏幕类型无效')
                self.dfu_ready=True
            else:
                raise ValueError(f'暂不支持的 FEL 操作 {op:X} / {addr:X}')
        self.reads.append(bytes(8))

    def bulk_out(self,data):
        if not data:
            return
        require(not self.out,'上次 USB 响应未读取')
        if self.remaining:
            require(len(data)<=self.remaining,'FEL 数据超长')
            self.body.extend(data)
            self.remaining -= len(data)
            if not self.remaining:
                self.write(bytes(self.body))
                self.body.clear()
                self.out.extend(ACK)
            return
        require(len(data)==32 and data[:4]==b'AWUC','未知 USB 请求')
        n,_,cmd,dup = struct.unpack_from('<IIHI',data,8)
        require(0<n<=65536 and n==dup,'USB 请求长度错误')
        if cmd == 0x12:
            self.remaining = n
        elif cmd == 0x11:
            require(self.reads and len(self.reads[0])==n,'FEL 读取长度错误')
            self.out.extend(self.reads.popleft())
            self.out.extend(ACK)
        else:
            raise ValueError('未知 AWUC 命令')

    def bulk_in(self,n):
        require(self.out or not n, 'FEL 无待返回数据')
        data = bytes(self.out[:n])
        del self.out[:n]
        return data
