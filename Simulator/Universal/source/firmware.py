"""Format-based boot helpers. Optional accelerators never authorize NAND writes."""
import hashlib,json,struct,zlib,re
from pathlib import Path
from lzallright import LZOCompressor as LZO
from fel_device import require,BLOCK,SIZE
from fdt import unpack

def sha(b):return hashlib.sha256(b).hexdigest()
def u32(b,i):return struct.unpack_from('<I',b,i)[0]
def dtb(data):
    require(data[:4]==b'\xd0\r\xfe\xed','没有找到设备树或 FIT 映像')
    length=struct.unpack_from('>I',data,4)[0]
    require(40<=length<=len(data),'设备树或 FIT 数据不完整')
    try:return unpack(data[:length])
    except (IndexError,ValueError,KeyError,struct.error) as e:raise ValueError('设备树格式异常') from e

def device_tree(boot):
    fit=dtb(boot)
    if '/images' not in fit:return fit,False
    options=[k for k in fit if k.startswith('/images/') and k.count('/')==2 and
             ('fdt' in k or fit[k].get('type')==b'flat_dt\0') and 'data' in fit[k]]
    options.sort(key=lambda k:k!='/images/fdt-base-0.3')
    for k in options:
        tree=dtb(fit[k]['data'])
        if '/soc' in tree:break
    else:raise ValueError('FIT 中缺少适用于本板的设备树')
    screen=fit.get('/images/fdt-screen-hsd',{}).get('data')
    if screen:
        overlay=dtb(screen)
        for k,v in overlay.get('/__fixups__',{}).items():
            target=tree.get('/__symbols__',{}).get(k,b'').rstrip(b'\0').decode()
            node=v.split(b':')[0].decode()+'/__overlay__'
            if target in tree and node in overlay:tree[target].update(overlay[node])
    return tree,True

def partitions(tree):
    parts={}
    for k,node in tree.items():
        if '/partition' not in k or 'spi-nor' in k or 'reg' not in node or 'label' not in node:continue
        reg=node['reg']
        if len(reg)!=8:continue
        start,size=struct.unpack('>II',reg)
        if size and start+size<=SIZE:parts[node['label'].rstrip(b'\0').decode()]=(start,size)
    return parts

def media_app(nand,start,end):
    """Read an optional UBIFS executable by path. Boot is independent of it."""
    nodes={}
    links={}
    pages={}
    for match in re.finditer(b'\x31\x18\x10\x06',memoryview(nand)[start:end]):
        p=start+match.start()
        if p%8 or p+56>end:continue
        size=u32(nand,p+16)
        if not 48<=size<=BLOCK or p+size>end:continue
        kind=nand[p+20]
        if kind not in (1,2) or (zlib.crc32(nand[p+8:p+size])^0xffffffff)!=u32(nand,p+4):continue
        ino=u32(nand,p+24)
        seq=struct.unpack_from('<Q',nand,p+8)[0]
        if kind==2:
            length=nand[p+50]
            if length+56>size:continue
            slot=ino,nand[p+56:p+56+length]
            if seq>=nodes.get(slot,0):
                nodes[slot]=seq
                links[slot]=u32(nand,p+40)
        else:
            slot=ino,u32(nand,p+28)&0x1fffffff
            if seq>=nodes.get(slot,0):
                nodes[slot]=seq
                pages[slot]=p
    root=links.get((1,b'root'))
    for name in (b'app_360',b'epass_drm_app'):
        ino=links.get((root,name))
        if not ino:continue
        result=bytearray()
        for k in range(2048):
            p=pages.get((ino,k))
            if p is None:break
            buf=nand[p+48:p+u32(nand,p+16)]
            length=u32(nand,p+40)
            if length>4096:return b''
            mode=nand[p+44]
            if mode==1:buf=LZO.decompress(buf)
            elif mode==2:buf=zlib.decompressobj(-15).decompress(buf,4097)
            elif mode:return b''
            if len(buf)!=length:return b''
            result.extend(buf)
        if result.startswith(b'\x7fELF'):return bytes(result)
    return b''

def media_layout(app):
    # Match the ABI of statically linked routines only. A different executable
    # remains in the running Linux guest without these optional hooks.
    if not app:return None
    if all(app[pc-0x10000:pc-0x10000+16]==bytes.fromhex(sig) for pc,sig in (
       (0x154f0,'f04f2de90040a0e194d04de20100a0e1'),
       (0x138a4,'f0432de90c719fe514d04de20060a0e1'),
       (0x13b74,'043090e5f74f2de988919fe5000053e3'),
       (0x1cff4,'c4019fe5f0402de9c0119fe52cd04de2'))):return 'overlay'
    if b'cedrus' in app and b'epconfig.json' in app:return 'cedrus'
    # The standalone historical player has fixed data addresses and is
    # only used when its exact executable (not the flash) is present.
    if sha(app)==LEGACY_ABI['app']:return 'standalone'
    return None
LEGACY_ABI=json.loads(Path(__file__).with_name('legacy_abi.json').read_text('utf8'))
