"""From work/kernel61, build a version of the R7 UBI with one-shot boot text."""
import io,struct,tarfile,hashlib,sys,os,zlib
from pathlib import Path
os.environ['FWROOT']='.'
sys.path.insert(1,'app'); sys.path.insert(1,'.')
import inspectfs as fs
from lzo_exact import u32,pack_lzo,crc,verify
R=Path('r7scroll')
P=131072;L=P-4096
def h(d):return hashlib.sha256(d).hexdigest()
def payload_of(d):
    chunks=[]
    for i in range(101*P,len(d),P):
        hdr=d[i+2048:i+2112]
        size,count,_,check=struct.unpack_from('>IIII',hdr,20)
        assert count==len(d)//P-101 and crc(hdr[:60])==int.from_bytes(hdr[60:],'big')
        assert struct.unpack_from('>II',hdr,8)==(1,len(chunks)) and hdr[5]==2 and 0<size<=L
        chunks.append(d[i+4096:i+4096+size])
        assert crc(chunks[-1])==check
    return b''.join(chunks)
def unpack(data):
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        return {m.name:(m.mode,t.extractfile(m).read()) for m in t}
d,tree=fs.read(Path(sys.argv[1] if len(sys.argv)>1 else 'perf/ubi.img'))
assert h(d)=='9acb5a701fbdb02aba0201ccd7f1a4ec33b19c04f13c5776fdaa56a108e59e5d'
old=payload_of(d)
assets=unpack(old)
name='opt/eco/session'
mode,s=assets[name]
# Expected no-card boot should not print mount errors over the banner.
old_sd=b'mkdir /sd\nmount /dev/mmcblk0p1 /sd\nmount_ret=$?'
assert s.count(old_sd)==1
s=s.replace(old_sd,b'''mkdir -p /sd
mount_ret=1
if [ -b /dev/mmcblk0p1 ]; then
    mount /dev/mmcblk0p1 /sd 2>/dev/kmsg
    mount_ret=$?
fi''')
s=s.replace(b'    echo "No SD Card Found."',b'''    if [ -b /dev/mmcblk0p1 ]; then
        echo "SD Card Mount Failed."
    else
        echo "No SD Card Found."
    fi''')
# Only before the first player. Keep the 8 lines occupied by the PRTS logo.
pre=b'/opt/eco/launcher scan 2>/dev/kmsg\neco_retries=0'
assert s.count(pre)==1
s=s.replace(pre,pre+b"\n/bin/busybox stty -echo </dev/tty0\n/bin/busybox usleep 320000\nprintf '\\033[0m\\033[9;1H\\033[J'")
assets[name]=(mode,s)
tar=io.BytesIO()
with tarfile.open(fileobj=tar,mode='w',format=tarfile.USTAR_FORMAT) as t:
    for k,(mode,data) in assets.items():
        assert '..' not in Path(k).parts and not k.startswith('/')
        f=tarfile.TarInfo(k);f.size=len(data);f.mode=mode
        t.addfile(f,io.BytesIO(data))
enc=zlib.compressobj(9,zlib.DEFLATED,31,7)
payload=enc.compress(tar.getvalue())+enc.flush()
assert (len(payload)+L-1)//L==len(d)//P-101
image=bytearray(d)
for i,at in enumerate(range(101*P,len(d),P)):
    chunk=payload[i*L:(i+1)*L]
    v=at+2048
    struct.pack_into('>I',image,v+20,len(chunk))
    struct.pack_into('>I',image,v+32,crc(chunk))
    struct.pack_into('>I',image,v+60,crc(image[v:v+60]))
    image[at+4096:at+P]=chunk.ljust(L,b'\xff')
key='/root/.profile'
orig=fs.get(d,tree[key])
oldtag=h(old)[:16].encode()
assert orig.count(oldtag)==2
pf=orig.replace(oldtag,h(payload)[:16].encode())
pf=pf.replace(b'    echo EPASS:install >/dev/kmsg', b"    printf '\\033[1;36mInstalling applications...\\033[0m\\n'\n    echo EPASS:install >/dev/kmsg")
assert pf.count(b'. /opt/eco/session')==1
banner=(R/'bootmsg.sh').read_text('ascii').strip().encode()
pf=pf.replace(b'. /opt/eco/session',banner+b'\n. /opt/eco/session')
assert len(pf.rstrip())<len(orig)
pf=pf.rstrip().ljust(len(orig),b' ')
assert pf.index(b'return')<pf.index(b'boot_rows')<pf.index(b'. /opt/eco/session')
n=tree[key][1][0]
assert d[n+44]==1 and len(tree[key][1])==1
end=n+u32(d,n+16)
image[n+48:end]=pack_lzo(pf,end-n-48)
struct.pack_into('<I',image,n+4,crc(image[n+8:end]))
assert fs.data(bytes(image),n)==pf and len(image)==len(d)
assert verify(bytes(image[:101*P]))==verify(d[:101*P])
assert unpack(payload_of(bytes(image)))==assets
dest=R/'ubi.img'
dest.write_bytes(image)
d2,t2=fs.read(dest)
assert tree==t2
assert [k for k in tree if fs.get(d2,t2[k])!=fs.get(d,tree[k])]==[key]
assert [k for k,v in unpack(old).items() if assets[k]!=v]==[name]
print('PASS',dest,len(image),h(image),len(tree),'root entries,',len(assets),'archive entries. Only .profile and session differ.')
