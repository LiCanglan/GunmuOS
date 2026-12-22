"""Losslessly pack unifont_all-16.0.04.hex.gz in 256-codepoint pages for direct access."""
from pathlib import Path
import gzip,struct
data={}
with gzip.open('unifont.hex.gz','rt') as source:
    for line in source:
        key,raw=line.strip().split(':')
        glyph=bytes.fromhex(raw)
        n=int(key,16)
        block=data.setdefault(n//256,bytearray(256*33))
        j=n%256*33
        block[j]=len(glyph)//2
        block[j+1:j+1+len(glyph)]=glyph
offset=0x1100*4
directory=bytearray(offset)
with open('rom/font/terminal.fnt','wb') as f:
    f.write(directory)
    for key,page in sorted(data.items()):
        struct.pack_into('<I',directory,key*4,f.tell())
        f.write(page)
    f.seek(0)
    f.write(directory)
print('pages',len(data),'bytes',Path('rom/font/terminal.fnt').stat().st_size)
