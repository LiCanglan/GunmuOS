"""Local USB/IP 1.1.1 high-speed devices. No LAN listener."""
import socket, struct, threading, logging
from fel_device import require

SERIAL = 'EPASSF1C200S01'
HOST = '127.0.0.1'
BUS = b'1-1'
PENDING = object()
VID,PID = 0x1f3a,0xefe8
DEV = struct.pack('!256s32sIIIHHH6B',b'/sys/devices/virtual/usb1/1-1',BUS,
                  1,2,3,VID,PID,0x0201,0,0,0,1,1,1)
DESC = struct.pack('<BBH4BHHH4B',18,1,0x0200,0,0,0,64,VID,PID,0x0201,1,2,3,1)
CFG = bytes.fromhex('09 02 20 00 01 01 00 80 32 09 04 00 00 02 ff 00 00 00 '
                    '07 05 01 02 00 02 00 07 05 82 02 00 02 00')
QUALIFIER = bytes.fromhex('0a 06 00 02 00 00 00 40 01 00')
OTHER = CFG[:1]+b'\x07'+CFG[2:].replace(b'\x00\x02\x00\x07',b'\x40\x00\x00\x07')[:-3]+b'\x40\x00\x00'

def wide(s):
    return s.encode('utf-16le')
def string(s):
    b = wide(s)
    return bytes([len(b)+2,3])+b

STRINGS = {0:b'\x04\x03\x09\x04',1:string('EPASS Simulator'),
           2:string('EPASS F1C200S FEL (Virtual USB)'),3:string(SERIAL),
           0xee:b'\x12\x03'+wide('MSFT100')+b'\x21\x00'}
COMPAT = struct.pack('<IHHB7xBB8s8s6x',40,0x100,4,1,0,1,b'WINUSB',b'')
KEY = wide('DeviceInterfaceGUIDs\0')
GUID = wide('{AEAA5EA3-A7D1-4119-A8A9-8FC09A4CD388}\0\0')
PROP = struct.pack('<IIH',14+len(KEY)+len(GUID),7,len(KEY))+KEY+struct.pack('<I',len(GUID))+GUID
PROPS = struct.pack('<IHHH',10+len(PROP),0x100,5,1)+PROP

def receive(conn,n):
    data = bytearray()
    while len(data)<n:
        part = conn.recv(n-len(data))
        if not part:
            raise EOFError
        data.extend(part)
    return bytes(data)

class Peripheral:
    descriptor=DESC
    exported=DEV
    strings=STRINGS
    config_descriptor=CFG
    other=OTHER
    def __init__(self,fel):
        self.fel = fel
        # Preserve the controller serial and the original VID/PID pairs.
        if getattr(fel,'chip',None):
            product=self.strings[2][2:].decode('utf-16le')
            self.strings={**self.strings,2:string(product.replace('F1C200S',fel.chip.name))}
        self.config = 0
        self.stalls = 0

    def control(self,setup,payload=b""):
        typ,req,val,idx,n = struct.unpack('<BBHHH',setup)
        if typ in (0xc0,0xc1) and req==0x21:
            result = {4:COMPAT,5:PROPS}.get(idx)
        elif typ==0x80 and req==6:
            result = {1:self.descriptor,2:self.config_descriptor,3:self.strings.get(val&255),6:QUALIFIER,7:self.other}.get(val>>8)
        elif typ in (0x80,0x81,0x82) and req==0:
            result = b'\0\0'
        elif typ==0x80 and req==8:
            result = bytes([self.config])
        elif typ==0x81 and req==10:
            result = b'\0'
        elif typ==0 and req==9 and val in (0,1):
            self.config = val
            result = b''
        elif (typ,req) in ((0,5),(0,1),(0,3),(1,11),(2,1)):
            result = b''
        else:
            result = None
        if result is None:
            logging.debug('USB unsupported setup %s',setup.hex())
            return None
        return result[:n]

    def transfer(self,ep,direction,setup,payload,n):
        if ep==0:
            return self.control(setup,payload)
        if ep==1 and not direction:
            self.fel.bulk_out(payload)
            return b''
        if ep==2 and direction:
            return self.fel.bulk_in(n)
        return None

class _Listener(threading.Thread):
    """One loopback endpoint for multiple bus IDs. Never route by arrival order."""
    lock=threading.Lock()
    media=None

    @classmethod
    def register(cls,server,port,shared):
        with cls.lock:
            listener=cls.media if shared else None
            if listener is None:
                listener=cls(port)
                if shared:cls.media=listener
            if server.bus in listener.buses:
                raise ValueError('同一 USB 总线正在使用')
            listener.buses[server.bus]=server
            if listener.ident is None:listener.start()
            return listener

    def __init__(self,port):
        super().__init__(daemon=True)
        self.buses={}
        host=HOST
        self.sock = socket.socket()
        if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):
            self.sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        self.sock.bind((host,port))
        self.port = self.sock.getsockname()[1]
        self.sock.listen(3)
        self.sock.settimeout(0.3)

    def remove(self,server):
        with self.lock:
            self.buses.pop(server.bus,None)
            if not self.buses:
                if _Listener.media is self:_Listener.media=None
                self.sock.close()

    def route(self,conn):
        version,opcode,status=struct.unpack('!HHI',receive(conn,8))
        if version!=0x111 or status:return
        if opcode==0x8005:
            with self.lock:
                devices=[s.usb for s in self.buses.values() if not s.imported]
            conn.sendall(struct.pack('!HHII',version,5,0,len(devices))+
                b''.join(d.exported+d.config_descriptor[14:17]+bytes(1) for d in devices))
        elif opcode==0x8003:
            bus=receive(conn,32).rstrip(b'\0')
            with self.lock:
                server=self.buses.get(bus)
                if server and not server.imported and not server.stop_flag.is_set():
                    server.imported=True
                    server.client=conn
                    server.arrival.set()
                    return True
            conn.sendall(struct.pack('!HHI',version,3,4))

    def run(self):
        while True:
            try:conn,_=self.sock.accept()
            except socket.timeout:continue
            except OSError:return
            try:
                conn.settimeout(3)
                conn.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                if self.route(conn):continue
            except (EOFError,OSError):pass
            conn.close()

class Server(threading.Thread):
    def __init__(self,fel,port=3240,bus=BUS,shared=False):
        super().__init__(daemon=True)
        self.usb = fel if isinstance(fel,Peripheral) else Peripheral(fel)
        self.stop_flag = threading.Event()
        self.connected = threading.Event()
        self.imported = False
        self.failure = ''
        self.client = None
        self.urbs = 0
        self.bus=bus
        self.arrival=threading.Event()
        self.listener=_Listener.register(self,port,shared)
        self.port=self.listener.port

    def stop(self):
        self.stop_flag.set()
        self.listener.remove(self)
        self.arrival.set()
        client=self.client
        if client:
            try:client.shutdown(socket.SHUT_RDWR)
            except OSError:pass
            client.close()
        if self.ident:self.join(3)

    def run(self):
        self.arrival.wait()
        if self.stop_flag.is_set():return
        try:
            with self.client as conn:self.session(conn)
        except (EOFError,ConnectionError,socket.timeout):pass
        except Exception as exc:
            if not self.stop_flag.is_set():
                self.failure=str(exc)
                logging.exception('USB/IP')
        finally:
            self.connected.clear()
            self.client=None

    def session(self,c):
        version=0x111
        c.sendall(struct.pack('!HHI',version,3,0)+self.usb.exported)
        c.settimeout(None)
        self.connected.set()
        waiting={}
        def complete(seq,direction,n,data):
            status=0 if data is not None else -32
            length=0 if status else (len(data) if direction else n)
            if status:self.usb.stalls+=1
            c.sendall(struct.pack('!5IiI20x',3,seq,0,0,0,status,length)+(data or b''))
        while not self.stop_flag.is_set():
            packet = receive(c,48)
            cmd,seq,devid,direction,ep,flags,n,frame,iso,interval,setup = struct.unpack('!10I8s',packet)
            if cmd==2:
                cancelled=waiting.pop(flags,None)
                c.sendall(struct.pack('!5Ii24x',4,seq,0,0,0,-104 if cancelled else 0))
                continue
            require(cmd==1 and direction<=1 and ep<=15 and n<=1048576 and iso in (0,0xffffffff),
                    'USB/IP 请求异常')
            payload = b'' if direction else receive(c,n)
            self.urbs += 1
            try:
                data = self.usb.transfer(ep,direction,setup,payload,n)
            except (ValueError,IndexError,struct.error) as exc:
                self.failure = str(exc)
                self.usb.fel.clear()
                logging.exception('FEL URB %d EP%d %d %s',seq,ep,n,payload[:32].hex())
                data = None
            # Interrupt reads remain outstanding until an event or UNLINK.
            # An MTP host can also post its bulk read before the OUT packet.
            if data is PENDING:
                require(direction and len(waiting)<128,'USB pending queue full')
                waiting[seq]=(ep,setup,n)
            else:
                complete(seq,direction,n,data)
            if not direction and waiting:
                for key,(pipe,req,length) in tuple(waiting.items()):
                    data=self.usb.transfer(pipe,1,req,b'',length)
                    if data is not PENDING:
                        del waiting[key]
                        complete(key,1,length,data)
