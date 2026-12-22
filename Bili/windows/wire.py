"""Local WinUSB transport for the one connected ArkEPass RTOS board."""
import ctypes as c, struct,zlib,uuid,sys,hashlib
from pathlib import Path
from ctypes import wintypes as w
dev='USB\\VID_1D6B&PID_0203\\EPASS-RTOS-0203'
guid=c.create_string_buffer(uuid.UUID('0D8E9A49-5DB7-4D38-88A0-5A8C5A9A6401').bytes_le)
cfg=c.WinDLL('cfgmgr32',use_last_error=True)
kernel=c.WinDLL('kernel32',use_last_error=True)
usb=c.WinDLL('winusb',use_last_error=True)
def paths():
 buf=c.create_unicode_buffer(8192)
 rc=cfg.CM_Get_Device_Interface_ListW(c.byref(guid),c.c_wchar_p(dev),buf,len(buf),0)
 assert rc==0,rc
 return [i for i in buf[:].split('\0') if 'vid_1d6b&pid_0203#epass-rtos-0203#' in i.lower()]
def check(ok):
 if not ok:raise c.WinError(c.get_last_error())
def unpackkv(buf):
 n=struct.unpack_from('<H',buf)[0];j=2;kvs={}
 for i in range(n):
  a,b=struct.unpack_from('<HH',buf,j);j+=4
  kvs[buf[j:j+a].decode()]=buf[j+a:j+a+b].decode();j+=a+b
 return kvs
class Link:
 def __enter__(self):
  ports=paths()
  if len(ports)!=1:raise RuntimeError('请在设备打开哔哩哔哩，仅连接一台通行证')
  kernel.CreateFileW.restype=w.HANDLE
  self.handle=w.HANDLE(kernel.CreateFileW(c.c_wchar_p(ports[0]),c.c_uint(0xC0000000),3,None,3,0x40000000,None))
  check(self.handle.value!=w.HANDLE(-1).value)
  self.iface=w.HANDLE()
  self.sequence=1000
  if not usb.WinUsb_Initialize(self.handle,c.byref(self.iface)):
   kernel.CloseHandle(self.handle);raise OSError('接口被占用')
  for ep in (2,0x81):
   ms=w.ULONG(1800)
   if not usb.WinUsb_SetPipePolicy(self.iface,ep,3,4,c.byref(ms)):
    self.__exit__();raise OSError('USB 超时设置失败')
  return self
 def __exit__(self,*args):
  usb.WinUsb_Free(self.iface)
  kernel.CloseHandle(self.handle)
 def send(self,typ,body):
  self.sequence+=1
  frame=struct.pack('<IHH4I',0x45504153,1,typ,0,self.sequence,len(body),zlib.crc32(body))+body
  count=w.ULONG()
  check(usb.WinUsb_WritePipe(self.iface,2,frame,len(frame),c.byref(count),None))
  assert count.value==len(frame)
  return self.sequence
 def request(self,typ,body,expected=2):
  rid=self.send(typ,body)
  buf=b'';n=24
  while len(buf)<n:
   # Reads bounded to packet multiples, including an exact packet-aligned final frame.
   size=min(16384,((n-len(buf)+511)//512)*512)
   block=c.create_string_buffer(size);count=w.ULONG()
   check(usb.WinUsb_ReadPipe(self.iface,0x81,block,size,c.byref(count),None))
   assert count.value>0
   buf+=block.raw[:count.value]
   if len(buf)>=24:
    magic,v,kind,flags,id,plen,crc=struct.unpack_from('<IHH4I',buf)
    assert (magic,v,id)==(0x45504153,1,rid) and plen<1<<20
    n=24+plen
  assert n==len(buf) and zlib.crc32(buf[24:])==crc
  if kind==3:raise ValueError(unpackkv(buf[24:]))
  assert kind==expected,(kind,expected)
  return buf[24:]

