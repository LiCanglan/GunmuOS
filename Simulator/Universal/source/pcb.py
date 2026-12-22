"""PCB1 populated parts, EPASS 0.3.1 board wiring from the supplied DTs.
These are elapsed-time/resource estimates, not a cycle-accurate ARM core."""
from pcb_parts import PARTS,BOM_SHA256
from fdt import u
from board import PANEL_HZ,CPU_SHARE,CPI
OSC=int(PARTS['X1'].removesuffix('MHz'))*1000000
DEFAULT_VBLANK=OSC//PANEL_HZ
NAND='spi@1c05000/spi-nand@0'
RTP='/soc/rtp@1c24800'
TWI='/soc/i2c@1c27000'

def cpu_hz(reg):
    source=(reg[0x20050]>>16)&3
    if source==0:return 32768
    if source==1:return OSC
    pll=reg[0x20000]
    return OSC*((pll>>8&31)+1)*((pll>>4&3)+1)//((pll&3)+1)//(1<<(pll>>16&3))

def lcd_ticks(reg):
    # suniv CCU PLL_VIDEO -> TCON0 -> DCLK; totals include blanking.
    pll,source,div=reg[0x20010],(reg[0x20118]>>24)&7,reg[0xc044]&127
    w,h=1+((reg[0xc04c]>>16)&8191),(reg[0xc050]>>16)&8191
    if not (div and w>=360 and h>=1280 and pll&0x80000000 and source in (0,2)):return DEFAULT_VBLANK
    hz=(OSC*((pll>>8&127)+1)//((pll&15)+1) if pll&1<<24 else (297000000 if pll&1<<25 else 270000000))
    ticks=round(OSC*div*w*h/(2*hz*(2 if source==2 else 1)))
    return ticks if 10*ticks<=OSC<=100*ticks else DEFAULT_VBLANK

def active(node):
    return node is not None and node.get('status',b'okay\0').rstrip(b'\0') in (b'ok',b'okay')

def battery_raw():
    from terminal import battery_state
    n,charging=battery_state()
    # Feed the 12-bit touch ADC input. Charging has a separate range on
    # the board. No PC battery means a nominal, externally fed bench unit.
    if charging:return 2550
    if n<0:return 2400
    return 2099 if n==0 else 2100+((min(10,n)-1)*100+2)//3

class Board:
    def __init__(self,tree):
        flash=next((v for k,v in tree.items() if NAND in k and active(v) and 'spi-max-frequency' in v),{})
        from firmware import partitions
        sections=partitions(tree)
        self.areas=[sections[k] for k in ('rootfs','data') if k in sections]
        self.media_bytes=0
        self.media_limit=None
        self.spi_hz=min(104000000,max(1,u(flash.get('spi-max-frequency',b'')) or 24000000))
        self.rx=u(flash.get('spi-rx-bus-width',b'')) or 1
        self.tx=u(flash.get('spi-tx-bus-width',b'')) or 1
        self.cma=next((u(v['size']) if 'size' in v else u(v['reg'],4) for k,v in tree.items()
                       if 'linux,cma-default' in v and active(v) and ('size' in v or 'reg' in v)),None)
        self.adc=active(tree.get(RTP)) and u(tree[RTP].get('interrupts',b''))==20
        self.imu=active(tree.get(TWI)) and active(tree.get(TWI+'/lsm6ds3@6a'))
        # Physical keys have fixed voltages. A foreign key table must not
        # rewire the PCB just to make its mappings work.
        self.keys=tuple(round(63*uv/2000000) for uv in (1111111,825396,444444,0))
        self.reads=self.programs=self.erases=self.spi_ticks=self.samples=0
        self.adc_due=0
        self.raw=0
        self.key_down_ticks=round(.062*OSC)
        self.key_up_ticks=round(.030*OSC)
        self.cpu_ticks=self.idle_ticks=self.instructions=self.skipped=self.filter_ticks=0
        self.pending_work=0
        self.virtual=0.
        self.dma_error=''
        self.need_slots=0
        self.live_slots=0
        self.panel=DEFAULT_VBLANK
        self.twi=IMU() if self.imu else None
    def frequency(self,reg):
        self.hz=cpu_hz(reg)
        self.ips=max(1,int(self.hz*CPU_SHARE/CPI))
    def spi_cost(self,op,n,ecc=True):
        # W25N01GV Rev R page read bound, typical program & erase.
        # Synchronous spi_mem_exec_op: include ready time exactly once.
        us=0
        if op==0x13:
            self.reads+=1
            us=60 if ecc else 25
        elif op==0x10:
            self.programs+=1
            us=250
        elif op==0xd8:
            self.erases+=1
            us=2000
        width=min(self.rx,4 if op in (0x6b,0xeb) else 2 if op in (0x3b,0xbb) else 1)
        if op in (0x32,0x34):width=min(4,self.tx)
        overhead=1 if op in (6,4,0xff,0x9f) else 2 if op in (0x0f,0x1f) else 3 if op in (2,0x32,0x84,0x34) else 4
        clocks=8*overhead+(8*n+width-1)//width
        dt=us*(OSC//1000000)+(clocks*OSC+self.spi_hz-1)//self.spi_hz
        self.spi_ticks+=dt
        return dt
    def describe(self):
        return (f"PCB1 X1={OSC} U4={PARTS['U4']} (BOM) U7={PARTS['U7']} SPI<={self.spi_hz}Hz rx={self.rx} "
               f"U8={PARTS['U8']} TWI0={int(self.imu)} RTP={int(self.adc)} CMA={self.cma} "
               f"CPU={self.hz}Hz effective={self.ips} insn/s (estimated)")

class IMU:
    """TWI0 master transaction state and stationary U8, no motion FIFO."""
    def __init__(self):
        self.status=0xf8
        self.due=self.index=self.count=0
        self.reset()
    def reset(self):
        self.data=bytearray(256)
        self.data[0x0f]=0x6a
        self.data[0x12]=4
        self.data[0x1e]=7
        self.data[0x2d]=64
        self.data[0x3b]=16
    def write(self,c,v):
        r=c.reg
        if v&0x08:
            if c.irq==7:c.irq=0
            r[0x2700c]&=~8
        if v&16 or not v&64:
            self.status=0xf8
            self.due=0
            if c.irq==7:c.irq=0
            r[0x27010]=self.status
            return v&0xc4
        if v&32:
            self.status=8 if self.status==0xf8 else 16
        elif self.status in (8,16):
            a=r[0x27008]&255
            self.status=(0x40 if a&1 else 0x18) if a>>1==0x6a else (0x48 if a&1 else 0x20)
        elif self.status in (0x18,0x28):
            d=r[0x27008]&255
            if self.status==0x18:self.index=d
            else:
                if self.index==0x12 and d&1:self.reset()
                elif self.index!=15:self.data[self.index]=d
                if self.data[0x12]&4:self.index=(self.index+1)&255
            self.status=0x28
        elif self.status in (0x40,0x50):
            r[0x27008]=self.data[self.index]
            if self.data[0x12]&4:self.index=(self.index+1)&255
            self.status=0x50 if v&4 else 0x58
        else:return v&0xc4
        self.due=c.timer+OSC*9//100000
        self.count+=1
        return v&0xc4
    def fire(self,c):
        if self.due and c.timer>=self.due:
            self.due=0
            c.reg[0x27010]=self.status
            c.reg[0x2700c]|=8
        if c.reg[0x2700c]&0x88==0x88 and c.reg[0x20420]&128:c.irq=7
