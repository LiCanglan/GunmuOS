"""Repack selected pages of this clean mkfs.ubifs image without relocating any node."""
from collections import defaultdict
import hashlib,struct,zlib,re
from lzallright import LZOCompressor as LZO
IMAGE_SHA='c6d462ec6b027497a8f75783f4b9326dc50d332b769774769f2574cead965fdd'
PEB=0x20000
def check(test,msg):
    if not test:raise ValueError(msg)
def u32(buf,pos):
    return struct.unpack_from('<I',buf,pos)[0]
def crc(buf):
    return zlib.crc32(buf)^0xffffffff
def extend(n):
    return bytes((n-1)//255)+bytes([1+(n-1)%255])
def lit_cost(count,first):
    if first and 0<count<=238:return count+1
    if count<=3:return count
    return count+1+max(0,(count-18+254)//255)
def pack_lzo(raw,target,window=512):
    """Find a short prefix encoded as LZO1X matches, then a literal tail of exact size."""
    n=len(raw)
    check(0<n<=4096,'Expected at most one page')
    index=defaultdict(list)
    short={}
    cost=[10**8]*(n+1)
    cost[0]=0
    paths=[None]*(n+1)
    ends=[0]
    for i in range(n+1):
        if i>0 and paths[i]:
            ends.append(i)
            if cost[i]+lit_cost(n-i,False)+3==target:
                cursor=i
                steps=[]
                while cursor:
                    j,p,distance=paths[cursor]
                    steps.append((j,p,distance,cursor-p))
                    cursor=j
                out=bytearray()
                def literals(start,stop):
                    length=stop-start
                    if start==0 and 0<length<=238:out.append(17+length)
                    elif length<=3:out[-2]|=length
                    elif length<=18:out.append(length-3)
                    else:
                        out.append(0)
                        out.extend(extend(length-18))
                    out.extend(raw[start:stop])
                for start,p,distance,length in reversed(steps):
                    literals(start,p)
                    d=distance-1
                    if length==2 or (length==3 and 2048<distance<=3072 and p-start>=4):
                        d%=1024
                        out.extend([(d&3)<<2,d>>2])
                    elif distance<=2048 and length<=8:
                        out.extend([((length-1)<<5)|((d&7)<<2),d>>3])
                    else:
                        out.append(32+(length-2 if length<=33 else 0))
                        if length>33:out.extend(extend(length-33))
                        out.extend(struct.pack('<H',d<<2))
                literals(i,n)
                out.extend(b'\x11\0\0')
                check(len(out)==target and LZO.decompress(bytes(out))==raw,'LZO round trip')
                return bytes(out)
        if i==n:break
        key=raw[i:i+2]
        if key in short and i-short[key]<=1024 and i+2<=n:
            for j in range(max(0,i-3),i):
                cand=cost[j]+lit_cost(i-j,j==0)+2
                if cand<cost[i+2]:
                    cost[i+2]=cand
                    paths[i+2]=(j,i,i-short[key])
        short[key]=i
        locs=index[raw[i:i+3]]
        if locs and i+3<=n:
            # Consider the previous match boundaries. Limit literal lengths for speed.
            best=lit_cost(i,True)
            prev=0
            for j in reversed(ends):
                if i-j>window:break
                cand=cost[j]+lit_cost(i-j,j==0)
                if cand<best:best,prev=cand,j
            longest=2
            for k in reversed(locs):
                length=3
                while i+length<n and raw[i+length]==raw[k+length]:length+=1
                for ln in range(longest+1,length+1):
                    size=2 if (ln<=8 and i-k<=2048) or (ln==3 and i-k<=3072 and i-prev>=4) else 3+max(0,(ln-33+254)//255)
                    if cost[i+ln]>best+size:
                        cost[i+ln]=best+size
                        paths[i+ln]=(prev,i,i-k)
                longest=max(longest,length)
                if i+longest==n or longest>=100:break
        locs.append(i)
    if window<n and target>0:
        return pack_lzo(raw,target,n)
    raise ValueError(f'LZO cannot fit {target} bytes, min {min(cost[j]+lit_cost(n-j,False)+3 for j in ends)}')
def verify(buf):
    check(len(buf)==101*PEB,'Unexpected number of eraseblocks')
    for j in range(0,len(buf),PEB):
        for at,magic in ((j,b'UBI#'),(j+2048,b'UBI!')):
            check(buf[at:at+4]==magic and crc(buf[at:at+60])==int.from_bytes(buf[at+60:at+64],'big'),'UBI header')
        if j>=2*PEB:
            check(buf[j+2053:j+2055]==b'\x01\x00' and buf[j+2056:j+2060]==bytes(4)
                  and int.from_bytes(buf[j+2060:j+2064],'big')==j//PEB-2,'Unexpected volume mapping')
    files={}
    pages={}
    for m in re.finditer(b'\x31\x18\x10\x06',buf):
        pos=m.start()
        if pos%8:continue
        end=pos+u32(buf,pos+16)
        check(crc(buf[pos+8:end])==u32(buf,pos+4),'UBIFS CRC')
        node_type=buf[pos+20]
        if node_type==2:
            files[u32(buf,pos+24),bytes(buf[pos+56:pos+56+buf[pos+50]])]=u32(buf,pos+40)
        if node_type==1:
            key=(u32(buf,pos+24),u32(buf,pos+28)&0x1fffffff)
            check(key not in pages,'Multiple versions of a page')
            pages[key]=pos
    ino=files[files[1,b'root'],b'epass_drm_app']
    offsets=[v for (i,k),v in sorted(pages.items()) if i==ino]
    def page(p):
        c=bytes(buf[p+48:p+u32(buf,p+16)])
        data=LZO.decompress(c) if buf[p+44]==1 else c
        check(len(data)==u32(buf,p+40),'Page length')
        return data
    return b''.join(map(page,offsets)),offsets
def patch_ubi(image,transform):
    check(hashlib.sha256(image).hexdigest()==IMAGE_SHA,'Not the exact original a2.1 image')
    app,offsets=verify(image)
    new=transform(app)
    check(len(app)==len(new),'File length')
    buf=bytearray(image)
    for k,p in enumerate(offsets):
        original=app[4096*k:4096*(k+1)]
        changed=new[4096*k:4096*(k+1)]
        if original==changed:continue
        check(buf[p+44]==1,'Compression type')
        end=p+u32(buf,p+16)
        buf[p+48:end]=pack_lzo(changed,end-p-48)
        struct.pack_into('<I',buf,p+4,crc(buf[p+8:end]))
        print('LZO page',k,'node',hex(p),'bytes',end-p-48)
    check(verify(buf)==(new,offsets),'Re-extraction mismatch')
    return app,new,bytes(buf)

