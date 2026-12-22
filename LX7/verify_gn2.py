"""Run on Linux with Python 3, gcc and arm-none-eabi-nm. No device access."""
import ctypes as C,subprocess as sp,sys,pathlib,tempfile,re,json,hashlib
from pathlib import Path
root=Path(__file__).resolve().parent
class Sym(C.Structure):
    _fields_=[("name",C.c_char_p),("addr",C.c_void_p)]
class Mod(C.Structure):
    _fields_=[("raw",C.c_void_p),("base",C.c_void_p),("size",C.c_size_t),("entry",C.c_void_p),("flags",C.c_uint32),("relocs",C.c_uint32),("veneers",C.c_uint32)]
src=root/'system/port/epass_apps'
with tempfile.TemporaryDirectory() as tmp:
    so=Path(tmp)/'loader.so'
    sp.run(['cc','-shared','-fPIC','-DEPASS_HOST_TEST','-o',str(so),str(src/'epapp_loader.c')],check=True)
    lib=C.CDLL(str(so))
    names=re.findall(r'\{\s*"([^"]+)"\s*,',(src/'epapp_symtab.c').read_text())
    assert names and names==sorted(set(names))
    real=sp.check_output(['arm-none-eabi-nm',sys.argv[1]],text=True)
    syms={s[2]:int(s[0],16) for line in real.splitlines() if len(s:=line.split())==3}
    table=(Sym*len(names))(*(Sym(n.encode(),syms['gn_'+n if n.startswith(('net_', 'usb_service_')) else n]) for n in names))
    plugins=list((root/'desktop/bundled_apps').glob('*/app.epapp'))
    assert len(plugins)==6
    for p in plugins:
        b=p.read_bytes()
        assert ','.join(map(str,hashlib.sha256(b).digest())) in (src/'gm_plugins.inc').read_text()
        mod=Mod();err=C.create_string_buffer(256)
        rc=lib.epapp_load_mem(b,len(b),table,len(names),C.byref(mod),err,len(err))
        assert rc==0 and mod.base<=mod.entry<mod.base+mod.size,(p,err.value)
        print(p.parent.name,mod.relocs,mod.size)
        lib.epapp_unload(C.byref(mod))
        assert lib.epapp_load_mem(b[:-1],len(b)-1,table,len(names),C.byref(mod),err,len(err))!=0
