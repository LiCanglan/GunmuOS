import struct,zlib,json
from pathlib import Path
b=Path('app.elf').read_bytes()
entry,off=struct.unpack_from('<2I',b,24)
sz,n=struct.unpack_from('<2H',b,42)
code=bytearray();mem=0
for i in range(n):
 t,p,v,_,length,span=struct.unpack_from('<6I',b,off+i*sz)
 if t!=1:continue
 mem=max(mem,v+span)
 code.extend(bytes(v+length-len(code)))
 code[v:v+length]=b[p:p+length]
rel=[]
for l in Path('reloc.txt').read_text().splitlines():
 if 'R_ARM_' not in l:continue
 a,s,t=l.split()
 assert t=='R_ARM_RELATIVE'
 v=int(a,16)
 assert v%4==0 and struct.unpack_from('<I',code,v)[0]<=mem
 rel.append(v)
payload=code+struct.pack('<%dI'%len(rel),*rel)
h=struct.pack('<8I',0x31414d47,1,0,len(code),mem,entry,len(rel),zlib.crc32(payload))
d=Path('app/GunmuBili')
d.mkdir(parents=True,exist_ok=True)
(d/'main.gma').write_bytes(h+payload)
(d/'appconfig.json').write_text(json.dumps(dict(name='潮间带哔哩哔哩',uuid='46c16824-196f-41a6-9b0d-23ef55d457b7',version='1.1.0',runtime='gma',abi='1.0',screens=['360x640'],executable='main.gma',description='本机播放 / 安卓以太网或电脑网络桥'),ensure_ascii=False,indent=2),encoding='utf8')
print('GMA',len(payload)+32,'RAM',mem,'relocs',len(rel))
