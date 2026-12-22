from pathlib import Path
import os,struct,re,zlib,collections,sys
from lzallright import LZOCompressor as LZO
orig=Path(os.environ['FWROOT'])/'firmware/ubi.img'
def u32(d,p):return struct.unpack_from('<I',d,p)[0]
def crc(d):return zlib.crc32(d)^0xffffffff
def read(file=orig):
 d=file.read_bytes()
 links={}
 types={}
 ino={}
 blocks=collections.defaultdict(dict)
 entries=[]
 for m in re.finditer(b'\x31\x18\x10\x06',d):
  n=m.start()
  if n%8:continue
  s=u32(d,n+16)
  assert crc(d[n+8:n+s])==u32(d,n+4),(hex(n),s)
  t=d[n+20]
  if t==2:
   parent=u32(d,n+24)
   child=u32(d,n+40)
   links[child]=(parent,d[n+56:n+56+d[n+50]].decode())
   types[child]=d[n+49]
   entries.append(child)
  if t==0:ino[u32(d,n+24)]=n
  if t==1:
   idx=u32(d,n+24)
   k=u32(d,n+28)&0x1fffffff
   assert k not in blocks[idx]
   blocks[idx][k]=n
 def path(k):
  if k==1:return ''
  p,name=links[k]
  return path(p)+'/'+name
 return d,{path(idx):(ino[idx],blocks[idx]) for idx in entries if types[idx]==0}
def data(d,n):
 c=d[n+48:n+u32(d,n+16)]
 v=d[n+44]
 res=[lambda b:b,LZO.decompress,lambda b:zlib.decompress(b,-15)][v](c)
 assert len(res)==u32(d,n+40)
 return res
def get(d,a):
 i,b=a
 result=b''.join(data(d,b[k]) for k in range(len(b)))
 assert len(result)==u32(d,i+48),(i,len(result),u32(d,i+48))
 return result
if __name__=='__main__':
 d,files=read()
 for name,(i,b) in files.items():
  out=Path('dump')/name[1:]
  if not out.resolve().is_relative_to(Path('dump').resolve()):raise ValueError(name)
  out.parent.mkdir(parents=True,exist_ok=True)
  out.write_bytes(get(d,(i,b)))
  if name.startswith(('/etc/init','/root','/bin/', '/preinit')):print(name,u32(d,i+48),[(d[x+44],u32(d,x+16)-48) for x in list(b.values())[:3]])
