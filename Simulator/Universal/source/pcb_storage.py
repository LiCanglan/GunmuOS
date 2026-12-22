"""Volatile estimates for the separately mounted Electric Pass directory."""
import os,stat,shutil,threading
from pathlib import Path
from time import monotonic,sleep
from pcb import OSC,PARTS,BOM_SHA256
volumes={}
commit_lock=threading.Lock()

def key(p):
    return os.path.normcase(str(p.resolve()))
def media_size(root,skip_sd=False):
    total=0
    for parent,dirs,files in os.walk(root):
        base=Path(parent)
        def safe(p):
            try:return not (p.lstat().st_file_attributes&stat.FILE_ATTRIBUTE_REPARSE_POINT)
            except FileNotFoundError:return False
        dirs[:]=[s for s in dirs if safe(base/s) and not (skip_sd and base==root and s=='sd')]
        for name in files:
            p=base/name
            try:
                if not name.startswith('.epass-') and safe(p):total+=p.stat().st_size
            except FileNotFoundError:continue
    return total

def mount(root,cpu,index,size):
    # UBIFS FS size already excludes bad block reservations, log and
    # non-filesystem partitions. Subtract the populated UBI volume's
    # mapped LEBs as a conservative allowance for system files/metadata.
    area=cpu.board.areas
    if index>=len(area):return
    first,n=area[index]
    used=0
    for i in range(first,min(len(cpu.nand)-4096,first+n),131072):
        if cpu.nand[i+2048:i+2052]==b'UBI!' and cpu.nand[i+2056:i+2060]==bytes(4):
            used+=126976
    budget=max(0,size-used)
    root=Path(root)
    volumes[key(root)]=(budget,cpu.board.spi_hz)
    cpu.board.media_limit=budget
    cpu.board.media_bytes=media_size(root,True)

def space(root):
    total=volumes.get(key(root),(128<<20,0))[0]
    return total,max(0,min(total-media_size(root,True),shutil.disk_usage(root).free))

def remaining(root,p):
    if p.relative_to(root).parts[0]=='sd':return shutil.disk_usage(root).free
    total,free=space(root)
    if p.is_file():free=min(total,free+p.stat().st_size)
    return free

def write(store,data):
    after=store.handle.tell()+len(data)
    if after>store.allowance:raise OSError('虚拟 NAND 可用空间不足')
    if store.hz:
        # Single-lane program load + page program and amortized erase.
        # Do not store credit during gaps between USB requests.
        pages=(after+2047)//2048-store.pages
        store.pages+=pages
        now=monotonic()
        store.ready=max(store.ready,now-.003)+pages*(2052*8/store.hz+.000250+.002/64)
        if store.ready-now>.003:sleep(store.ready-now)
    store.handle.write(data)
    store.last_io=monotonic()

def report(cpu,video,mode,path,wall):
    b=cpu.board
    stream=getattr(video,'stream',None)
    text=getattr(stream,'info','') or '尚无可测视频'
    state=getattr(stream,'error','')
    system=b.virtual or (cpu.timer/OSC)
    cma=f'{b.cma>>10} KiB' if b.cma is not None else '未在设备树声明'
    room='由固件管理'
    if b.media_limit is not None:
        room=f'约 {b.media_limit>>10} KiB，启动时本地素材 {b.media_bytes>>10} KiB'
        if b.media_bytes>b.media_limit:room+='，超出估算空间'
    result='\n'.join((
      'EPASS 0.3.1   /   PCB1   /   HSD 360×640   /   离线仿真',
      '结果只代表本次模拟运行。尚未在实体板上复测。',
      f'实装清单 U4 {PARTS["U4"]}，当前 {cpu.chip.label}，X1 {OSC//1000000} MHz',
      f'BOM SHA256  {BOM_SHA256}',
      f'CPU {b.hz/1e6:.2f} MHz，估计有效吞吐 {b.ips/1e6:.2f} MIPS，累计约 {b.instructions} 条指令',
      f'自内核交接开始，模拟 {system:.2f} 秒，电脑经过 {wall:.2f} 秒。电脑负载可能拖慢仿真。',
      f'CPU {b.cpu_ticks/OSC:.3f} 秒，模拟滤镜 {b.filter_ticks/OSC:.3f} 秒，等待中断 {b.idle_ticks/OSC:.3f} 秒',
      f'U7 {PARTS["U7"]}，128 MiB，SPI 上限 {b.spi_hz/1e6:g} MHz，读 {b.rx} 线，写 {b.tx} 线',
      f'Linux NAND 读页 {b.reads}，编程 {b.programs}，擦除 {b.erases}，累计估算 {b.spi_ticks/OSC:.3f} 秒',
      f'内部素材预算 {room}',
      f'屏幕时序推算 {OSC/b.panel:.2f} Hz，已处理 {cpu.frames} 次垂直消隐中断。窗口 FPS 统计成功提交的画面。',
      f'LRADC 键值 {b.keys}，电池采样 {b.samples} 次，最近原始值 {b.raw if b.samples else "无"}',
      f'U8 {PARTS["U8"]}，'+(f'静止模型，TWI 操作 {b.twi.count} 次' if b.twi else '当前设备树未启用'),
      f'显示适配 {mode}，CMA {cma}，'+(f'Linux 实际申请并验证 {b.live_slots} 个独立 NV12 缓冲' if b.live_slots else '视频缓冲采用估算或由固件处理'),
      '视频  '+text,'当前异常  '+(state or b.dma_error or '本次采样未记录视频错误'),
      'CPU 初始 PLL 参考原装 SPL，按 2.25 周期每条、75% 有效份额估算。视频吞吐按宏块数折算，板端尚未校准。',
      '模拟器从 ARM Linux 内核开始执行。媒体由电脑解码，估算吞吐和连续内存。尚未复现全部引导、缓存、总线、编解码器、音频、SD、传感器及电气行为。',
    ))
    import tempfile
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,prefix='pcb-',suffix='.tmp',mode='w',encoding='utf-8-sig',delete=False) as f:
            tmp=Path(f.name)
            f.write(result+'\n')
        tmp.replace(path)
    except OSError:
        if tmp:
            try:tmp.unlink(missing_ok=True)
            except OSError:pass
