"""Resolve ARM32 player imports and compatible call sites from code, not release IDs."""
import re,struct

def imports(app):
    if app[:6]!=b'\x7fELF\x01\x01' or app[18:20]!=b'\x28\0':raise ValueError('不是 ARM32 ELF')
    offset=struct.unpack_from('<I',app,32)[0]
    step,count,sym=struct.unpack_from('<HHH',app,46)
    if step!=40 or count>2048 or offset+count*step>len(app):raise ValueError('无 ELF 节表')
    sections=[struct.unpack_from('<10I',app,offset+i*step) for i in range(count)]
    st=sections[sym][4]
    byname={app[st+s[0]:app.index(b'\0',st+s[0])]:s for s in sections}
    sym=byname[b'.dynsym'][4]
    names=byname[b'.dynstr'][4]
    stub=byname[b'.plt'][3]+20
    rel=byname[b'.rel.plt']
    if rel[5]>65536:raise ValueError('PLT 范围异常')
    result={}
    for i in range(rel[5]//8):
        off=rel[4]+8*i
        index=struct.unpack_from('<I',app,off+4)[0]>>8
        start=names+struct.unpack_from('<I',app,sym+16*index)[0]
        result[app[start:app.index(b'\0',start)]]=stub+12*i
    return result

def bindings(app):
    linked=imports(app)
    def find(hexmask,skip=0):
        pattern=b''.join(b'.' if x=='??' else re.escape(bytes.fromhex(x)) for x in hexmask.split())
        hits=[m.start()+skip+65536 for m in re.finditer(pattern,app,re.S) if m.start()%4==0]
        if len(hits)!=1:raise ValueError('找不到唯一的播放器接口')
        return hits[0]
    sites={
        'open':find('01 70 a0 e1 02 a0 a0 e1 ?? ?? ?? eb 00 90 50 e2',8),
        'next':find('09 00 a0 e1 ?? ?? ?? eb 00 00 50 e3 ?? ?? ?? 0a 13 60 80 e2',4),
        'close':find('09 00 a0 e1 ?? ?? ?? eb ?? ?? ?? ea ?? 30 9f e5 00 50 a0 e3',4),
        'folder':find('08 00 a0 e1 ?? ?? ?? eb 00 00 50 e3 ?? ?? ?? 0a 10 10 94 e5 ff 00 51 e3',4),
        'config':find('?? 10 8d e2 ?? 30 8d e5 ?? ?? ?? eb 00 40 50 e2 03 00 00 1a',8),
        'exists':find('04 00 a0 e1 ?? ?? ?? eb 00 30 50 e2 ?? ?? 9f 05 02 20 8f 00',4),
        'play':find('04 50 85 e2 d9 ff ff ea f0 4f 2d e9',8),
        'stop':find('73 40 2d e9 00 40 50 e2 00 00 e0 03 ?? ?? ?? 0a')
    }
    for key,name in [('open',b'opendir'),('next',b'readdir'),('close',b'closedir')]:
        pc=sites[key]
        branch=struct.unpack_from('<I',app,pc-65536)[0]&0xffffff
        dest=pc+8+4*(branch-(1<<24) if branch&0x800000 else branch)
        if dest!=linked[name]:raise ValueError('素材目录接口不匹配')
    return [linked[k] for k in (b'malloc',b'memset',b'free')],sites
