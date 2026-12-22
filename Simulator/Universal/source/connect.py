"""Connect an EPASS virtual device through the installed Windows USB/IP controller."""
import os,sys,ctypes,logging,time,subprocess,threading
from ctypes import wintypes as wt
from pathlib import Path
from fel_device import Flash,FEL,require
from fel_device import SIZE
from usb_fel import Server,SERIAL,HOST
from chip import Chip
from dfu import Download,DFU,STAGES,OFFSETS,sha

DRIVER=Path(os.environ.get('ProgramW6432',r'C:\Program Files'))/'USBip/usbip.exe'
FEL_ID='USB\\VID_1F3A&PID_EFE8'
DFU_ID='USB\\VID_1F3A&PID_1010'

def devices(prefixes=(FEL_ID,DFU_ID)):
    lib=ctypes.WinDLL('cfgmgr32')
    count=wt.ULONG()
    for _ in range(4):
        if lib.CM_Get_Device_ID_List_SizeW(ctypes.byref(count),'USB',0x101):continue
        buf=ctypes.create_unicode_buffer(count.value)
        if not lib.CM_Get_Device_ID_ListW('USB',buf,count,0x101):
            return [s for s in buf[:].upper().split('\0') if s.startswith(prefixes)]
    raise OSError('无法读取 Windows USB 设备列表')

def ready(instance):
    lib=ctypes.WinDLL('cfgmgr32')
    dev,flags,issue=wt.ULONG(),wt.ULONG(),wt.ULONG()
    return (not lib.CM_Locate_DevNodeW(ctypes.byref(dev),instance,0)
            and not lib.CM_Get_DevNode_Status(ctypes.byref(flags),ctypes.byref(issue),dev,0)
            and bool(flags.value & 8) and not issue.value)

def safe(ids):
    return all(s in [i+'\\'+SERIAL for i in (FEL_ID,DFU_ID)] for s in ids)

# Serialize Windows PnP startup only. Each imported bus runs independently.
_import_lock=threading.Lock()

class Session(threading.Thread):
    def __init__(self,folder,chip=Chip.F1C200S):
        self.chip=chip
        super().__init__(daemon=True)
        self.folder=Path(folder)
        self.cancel=threading.Event()
        self.status='初始化闪存'
        self.error=''
        self.server=None
        self.port=None
        self.fel=None
        self.dl=None
        self.done=''
        self.manual=None
        self.record=[]
        self.active=''
        self.urbs=0

    def attach(self,device,instance,serial=SERIAL,*,bus='1-1'):
        def current():return devices() if serial==SERIAL else devices((instance,))
        expected=instance+chr(92)+serial
        conflict='检测到其他 FEL / DFU 设备，请拔掉真机再试' if serial==SERIAL else '检测到同型号 USB 设备，请先断开其他通行证或模拟器'
        def allowed(ids):return safe(ids) if serial==SERIAL else all(x==expected for x in ids)
        require(DRIVER.is_file(),'未安装 usbip-win2 x64 虚拟控制器')
        deadline=time.monotonic()+40
        while current():
            require(allowed(current()),conflict)
            require(time.monotonic()<deadline,'上一个 USB 设备仍在使用')
            self.pause(.1)
        while not _import_lock.acquire(timeout=.1):
            self.pause(0)
        try:
            self.pause(0)
            self.stop_reconnect(bus)
            for attempt in range(25):
                try:
                    srv=self.server=Server(device,bus=bus.encode('ascii'),shared=serial!=SERIAL)
                    break
                except OSError as e:
                    if attempt==24 or e.winerror not in (10048,10013):raise
                    self.pause(.1)
            self.pause(0)
            srv.start()
            return self._enumerate(srv,HOST,bus,expected,current,allowed,conflict)
        finally:
            _import_lock.release()

    def _enumerate(self,srv,host,bus,expected,current,allowed,conflict):
        # WinUSB can start before usbip.exe returns. Keep cancellation and
        # the UI independent from the lifetime of the controller's CLI.
        client=subprocess.Popen([str(DRIVER),'attach','-r',host,'-b',bus,'--once','-t'],
                         stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                         creationflags=subprocess.CREATE_NO_WINDOW)
        deadline=time.monotonic()+40
        try:
            while True:
                ids=current()
                require(allowed(ids),conflict)
                if ids==[expected] and ready(expected) and srv.connected.is_set():break
                code=client.poll()
                require(code in (None,0),f'USB/IP 连接失败，请检查驱动和端口 {srv.port}')
                require(not srv.failure,srv.failure)
                require(time.monotonic()<deadline,'Windows 未能启动虚拟 USB 设备，请检查驱动')
                self.pause(.08)
        finally:
            if client.poll() is None:
                threading.Thread(target=client.wait,daemon=True).start()
        # The device may start just ahead of the driver's completion callback.
        if client.poll() is None:
            try:client.wait(timeout=.6)
            except subprocess.TimeoutExpired:pass
        self.record.append(expected)
        self.active=expected
        logging.info('PnP started %s',expected)
        return srv

    @staticmethod
    def stop_reconnect(bus):
        # --once only governs initial connection failures. A socket shutdown
        # still queues a reconnect in usbip-win2. Target only this local bus,
        # never --stop-all or a hub port that could have been reassigned.
        try:
            subprocess.run([str(DRIVER),'attach','-r',HOST,'-b',bus,'--stop'],
                           stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW,
                           check=True,timeout=1.2)
        except (OSError,subprocess.SubprocessError):
            logging.warning('Could not clear local USB/IP retry for %s',bus,exc_info=True)

    def disconnect(self):
        self.active=''
        if self.server:
            self.server.stop()
            if self.server.imported:
                # Allow the controller to complete removal before cancelling retries.
                time.sleep(.08)
                self.stop_reconnect(self.server.bus.decode('ascii'))
            self.urbs+=self.server.urbs
            self.server=None
            self.port=None

    def pause(self,t):
        if self.cancel.wait(t):raise InterruptedError()

    def monitor(self,condition):
        check=0
        while not condition():
            srv=self.server
            require(not srv.failure,srv.failure)
            if self.dl:require(not self.dl.error,self.dl.error)
            require(srv.connected.is_set(),'USB 已断开，本次写入未提交')
            if time.monotonic()>=check:
                require(safe(devices()),'检测到其他 FEL / DFU 设备，请停止烧录')
                check=time.monotonic()+1
            self.pause(.04)

    def pending_write(self):
        # Some SPI programs omit RESET and some DFU programs omit the
        # terminating zero-length block. Quiet time only enables an explicit
        # user choice; it never commits a paused or truncated transfer.
        if self.status=='回读校验' or self.done or self.error:return None
        if self.dl:
            d=self.dl
            if d.stage==2 and d.size and time.monotonic()-d.last_io>2.0:
                return ('dfu',d.size,d.last_io)
        elif self.fel and not self.fel.ddr:
            f=self.fel.flash
            if f.written and not f.sealed and time.monotonic()-f.last_io>2.0:
                return ('spi',f.written,f.last_io)

    def handoff(self):
        f=self.fel
        if f.dfu_ready:return True
        if f.flash.written and not f.ddr:
            if f.reset_requested:return True
            if self.manual and self.manual==self.pending_write():return True
        return False

    def dfu_end(self,dev):
        if self.dl.complete:return True
        if self.manual and self.manual==self.pending_write():
            dev.sealed=True
            self.dl.finish()
            return True
        return False

    def verify_spi(self,flash):
        flash.sealed=True
        self.status='回读校验'
        digest=sha(flash.disk)
        flash.close()
        with flash.path.open('rb') as inp:
            import hashlib
            require(hashlib.file_digest(inp,'sha256').hexdigest()==digest,'虚拟闪存回读不一致')

    def run(self):
        flash=None
        lock=None
        try:
            self.folder.mkdir(parents=True,exist_ok=True)
            import msvcrt
            lock=(self.folder/'usb.lock').open('a+b')
            try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            except OSError:raise ValueError('另一个模拟器正在使用闪存')
            # During a quick reconnect PnP may still be removing our own
            # device. attach() waits for that instance to disappear.
            require(safe(devices()),'已有实体 FEL / DFU 设备连接，请先断开')
            flash=Flash(self.folder)
            f=self.fel=FEL(flash)
            f.chip=self.chip
            self.status='正在枚举 FEL'
            self.attach(f,FEL_ID)
            self.status='FEL 已连接'
            self.monitor(self.handoff)
            if not f.dfu_ready:
                self.verify_spi(flash)
                name='SPI NAND  /  128 MiB'
            else:
                self.pause(.35)
                self.disconnect()
                dl=self.dl=Download(f)
                dl.begin()
                for i,stage in enumerate(STAGES):
                    self.status='正在枚举 DFU · '+stage
                    dev=DFU(dl)
                    self.attach(dev,DFU_ID)
                    self.status='DFU · '+stage
                    if i==len(STAGES)-1:
                        # No wait for a GETSTATUS response after download.
                        self.monitor(lambda:self.dfu_end(dev))
                    else:
                        self.monitor(lambda:dev.finished)
                        self.pause(.38)
                        self.disconnect()
                self.status='回读校验'
                flash.close()
                with flash.path.open('rb') as inp:
                    for offset,(n,digest) in zip(OFFSETS,dl.lengths):
                        inp.seek(offset)
                        require(sha(inp.read(n))==digest,'写入后回读校验失败')
                name='DFU  /  SPI NAND'
            if self.cancel.is_set():raise InterruptedError()
            flash.commit()
            try:(self.folder/"nand.changes").unlink(missing_ok=True)
            except OSError:logging.warning("Cannot reset old Linux state")
            self.done=name
            self.status='写入完成'
            # Keep the transport available for trailing USB status packets.
            # Neither saving nor the prompt depends on the peer reading them.
            # Give Windows a short background teardown window, interruptible
            # by either choice. The saved screen is already available.
            self.cancel.wait(.5)
            self.disconnect()
            logging.info('Committed %s after %d URBs',name,self.urbs)
        except InterruptedError:
            self.status='已断开'
        except Exception as exc:
            logging.exception('Virtual USB')
            self.error=str(exc)
            self.status='连接或写入失败'
        finally:
            self.disconnect()
            if flash:
                flash.close()
                if not self.done:
                    try:flash.path.unlink(missing_ok=True)
                    except OSError:logging.warning('Cannot remove staging file')
            if lock:lock.close()

def import_nand(folder,src):
    # Dropping a complete raw image on the executable never touches USB.
    import msvcrt,hashlib
    folder.mkdir(exist_ok=True,parents=True)
    require(not src.resolve().is_relative_to(folder.resolve()),'请先把镜像复制到 VirtualFlash 目录以外')
    require(src.is_file() and src.stat().st_size==SIZE,'需要不带 OOB 的 128 MiB NAND 主区镜像')
    with (folder/'usb.lock').open('a+b') as lock:
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise ValueError('请关闭正在使用这份闪存的模拟器')
        flash=Flash(folder)
        try:
            with src.open('rb') as f:
                digest=hashlib.sha256()
                for pos in range(0,SIZE,1<<20):
                    buf=f.read(1<<20)
                    require(len(buf)==1<<20,'读取镜像时遇到意外结尾')
                    flash.disk[pos:pos+len(buf)]=buf
                    digest.update(buf)
            flash.dirty=True
            flash.close()
            with flash.path.open('rb') as f:
                require(hashlib.file_digest(f,'sha256').digest()==digest.digest(),'镜像回读不一致')
            flash.commit()
            (folder/'nand.changes').unlink(missing_ok=True)
        finally:
            flash.close()
            flash.path.unlink(missing_ok=True)
