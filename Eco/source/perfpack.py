import io,struct,tarfile,gzip,hashlib,sys,os,re
from pathlib import Path
os.environ['FWROOT']='.'
sys.path.insert(1,'app')
import inspectfs as fs
from lzo_exact import u32,pack_lzo,crc,verify
P=131072;L=P-4096
def payload_of(d):
 chunks=[]
 for i in range(101*P,len(d),P):
    h=d[i+2048:i+2112]
    size,count,_,check=struct.unpack_from('>IIII',h,20)
    assert count==len(d)//P-101 and crc(h[:60])==u32be(h[60:])
    assert struct.unpack_from('>II',h,8)==(1,len(chunks)) and h[5]==2 and 0<size<=L
    chunks.append(d[i+4096:i+4096+size])
    assert crc(chunks[-1])==check
 return b''.join(chunks)
def u32be(b):return int.from_bytes(b,'big')
def unpack(payload):
 with tarfile.open(fileobj=io.BytesIO(payload)) as t:return {n:t.extractfile(n).read() for n in t.getnames()}
test='--exact' in sys.argv
d,tree=fs.read(Path('restart')/('exact.img' if test else 'ubi.img'))
assert hashlib.sha256(d).hexdigest() in ('339858d2783fcadd921c1a679070dc45c439a10cd948759a39b3216cb6dc88d4','9bfcbfe0d4b6d2116ed674e19150e8e1bd5e45fd447f7eca62c22afc4ef618c4')
old=payload_of(d)
assets=unpack(old)
delta=Path('app/delta.img').read_bytes()
assert len(delta)==101*P
image=bytearray(delta)
changes={}
def read(k):return fs.get(d,tree[k])
def patch(k,b):
 orig=read(k)
 n=tree[k][1][0]
 assert d[n+44]==1 and len(tree[k][1])==1
 end=n+u32(d,n+16)
 raw=(b.rstrip()+b'\n#').ljust(len(orig),b' ')
 print(k,len(raw),len(orig),end-n-48,flush=True)
 assert len(raw)==len(orig)
 image[n+48:end]=pack_lzo(raw,end-n-48)
 struct.pack_into('<I',image,n+4,crc(image[n+8:end]))
 assert fs.data(bytes(image),n)==raw
 changes[k]=raw
assets['opt/eco/recover']=Path('perf/recover').read_bytes()
changes['/root/epass_drm_app']=Path('app/eco6.elf').read_bytes()
tar=io.BytesIO()
with tarfile.open(fileobj=tar,mode='w',format=tarfile.USTAR_FORMAT) as t:
    for name,data in assets.items():
        assert name and '..' not in Path(name).parts and not name.startswith('/')
        f=tarfile.TarInfo(name);f.size=len(data);f.mode=0o755 if data.startswith(b'\x7fELF') else 0o644
        t.addfile(f,io.BytesIO(data))
import zlib
def zipstream(mem):
 c=zlib.compressobj(9,zlib.DEFLATED,31,mem)
 return c.compress(tar.getvalue())+c.flush()
payload=zipstream(7)
def key(data):return hashlib.sha256(data).hexdigest()[:16].encode()
pf=read('/root/.profile')
assert pf.count(key(old))==2
patch('/root/.profile',pf.replace(key(old),key(payload)).rstrip()[:-1])
blocks=(len(payload)+L-1)//L
rec=bytearray(172)
struct.pack_into('>IIIBBH7s',rec,0,blocks,1,0,2,0,7,b'ecoapps')
struct.pack_into('>I',rec,168,crc(rec[:168]))
for i in [0,P]:
    off=i+4096+172
    assert image[off+4:off+168]==rec[4:168]
    image[off:off+172]=rec
for i in range(blocks):
    block=bytearray(d[2*P:2*P+4096])+bytearray(b'\xff'*L)
    vid=memoryview(block)[2048:2112]
    chunk=payload[i*L:(i+1)*L]
    vid[5]=2
    struct.pack_into('>II',vid,8,1,i)
    struct.pack_into('>IIII',vid,20,len(chunk),blocks,0,crc(chunk))
    struct.pack_into('>I',vid,60,crc(vid[:60]))
    block[4096:4096+len(chunk)]=chunk
    image+=block
assert verify(bytes(image[:101*P]))==verify(delta)
assert unpack(payload_of(bytes(image)))==assets
Path('perf').mkdir(exist_ok=True)
dest=Path('perf')/('exact.img' if test else 'ubi.img')
dest.write_bytes(image)
data2,tree2=fs.read(dest)
assert tree2==tree
for k in tree:
 assert fs.get(data2,tree2[k])==(changes[k] if k in changes else read(k)),k
print('PASS',dest,len(image),'static',blocks,len(payload),key(payload),len(tree),'files',hashlib.sha256(image).hexdigest())
