"""Import the ST7701 bytecodes in the stock 20260112 a2.1 package, without executing any flasher code."""
import re,hashlib,sys,zipfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
data=root/'assets'/'a21'
header=root/'bsp'/'suniv'/'panel_a21.inc'
def parse(text):
    for role,port,pin in [('sda',4,4),('scl',3,19),('cs',4,3)]:
        assert f'{role}-gpios = <&pio {port} {pin} 0>;' in text
    raw=bytes(int(k,0) for k in re.search(r'init-sequence\s*=\s*<([^>]+)>',text)[1].split())
    sel=False
    i=0;words=0;ms=[]
    while i<len(raw):
        op=raw[i];i+=1
        if op==0:assert not sel;sel=True
        elif op==5:assert sel;sel=False
        elif op==6:assert not sel;ms.append(raw[i]);i+=1
        else:
            assert sel and 1<=op<=4
            n=op
            if op==4:n=raw[i];i+=1
            i+=n;words+=n
    assert i==len(raw) and not sel
    return raw,words,ms
def generate():
    s='/* Generated from stock a2.1 by tools/panel_a21.py. Do not edit by hand. */\n'
    for prefix,words in [('hannstar',224),('BOE',247)]:
        src=(data/('st7701_'+prefix+'.dtsa')).read_bytes()
        raw,n,delays=parse(src.decode())
        assert n==words
        print(prefix,len(raw),n,delays,hashlib.sha256(src).hexdigest())
        s+='/* '+hashlib.sha256(src).hexdigest()+' */\n'
        s+='static const uint8_t a21_'+prefix.lower()+'[] = {\n'
        for i in range(0,len(raw),16):
            s+='    '+', '.join('0x%02x'%b for b in raw[i:i+16])+',\n'
        s+='};\n'
    return s
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]!='--check':
        data.mkdir(parents=True,exist_ok=True)
        with zipfile.ZipFile(sys.argv[1]) as z:
            for name in ('st7701_hannstar.dtsa','st7701_BOE.dtsa'):
                e,=[f for f in z.namelist() if f.endswith('/dts/st7701_initseq/'+name)]
                (data/name).write_bytes(z.read(e))
    value=generate()
    if '--check' in sys.argv:assert value==header.read_text()
    else:header.write_bytes(value.encode())

