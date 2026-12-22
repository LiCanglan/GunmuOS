"""Run in work/kernel61. Patch just the login script of the R7S image."""
import os, sys, struct, hashlib
from pathlib import Path as P
os.environ['FWROOT']='.'
sys.path.insert(1,'app')
sys.path.insert(1,'.')
import inspectfs as fs
from lzo_exact import verify,pack_lzo,u32,crc

src=P(sys.argv[1]) if len(sys.argv)>1 else P('r7scroll/ubi.img')
d,t=fs.read(src)
assert hashlib.sha256(d).hexdigest()=='6089113b0ff2fce584b969b92006bb44a8329114852341904e4ba08fc1251e06'
key='/root/.profile'
profile=fs.get(d,t[key])
marker=b'if [ ! -e /opt/eco/.'
assert profile.count(marker)==1 and profile.count(b'Eco 6.1  /  R7S')==1
# R7S applied the 32 MiB watermark policy only after the installation.
# Use the same policy before any decompression or NAND writes. No new
# daemons, memory pool reservations or changes to the 64 MiB VM.
early=b'''if read field kb unit rest </proc/meminfo && [ "$field" = MemTotal: ] &&
    [ "$unit" = kB ] && [ "$kb" -ge 16384 ] && [ "$kb" -le 32768 ]; then
    if [ -w /proc/sys/vm/watermark_boost_factor ]; then
        echo 0 >/proc/sys/vm/watermark_boost_factor && echo EPASS:lowmem-early >/dev/kmsg
    fi
fi
'''
pf=profile.replace(marker,early+marker).replace(b'Eco 6.1  /  R7S',b'Eco 6.1  /  R7T').rstrip()
assert len(pf)<=len(profile)
pf=pf.ljust(len(profile))
assert pf.index(b'lowmem-early')<pf.index(b'EPASS:install')<pf.index(b'boot_rows')<pf.index(b'. /opt/eco/session')
n=t[key][1][0]
assert d[n+44]==1 and len(t[key][1])==1
end=n+u32(d,n+16)
image=bytearray(d)
image[n+48:end]=pack_lzo(pf,end-n-48)
struct.pack_into('<I',image,n+4,crc(image[n+8:end]))
assert len(image)==len(d) and image[end:]==d[end:] and image[:n]==d[:n]
assert verify(bytes(image[:101*131072]))==verify(d[:101*131072])
dest=P('r7guard/ubi.img')
dest.write_bytes(image)
out,t2=fs.read(dest)
assert t==t2 and fs.get(out,t2[key])==pf
assert [k for k in t if fs.get(out,t2[k])!=fs.get(d,t[k])]==[key]
print('PASS: profile only, player and apps byte-identical;',len(out),hashlib.sha256(out).hexdigest())
