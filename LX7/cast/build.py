from pathlib import Path as P
import shlex, subprocess as sp,sys,hashlib
root=P.cwd()
src=root/'cast'
dst=root/'desktop/bundled_apps/usb_cast'
cmd=next(l for l in sp.check_output(['ninja','-C','build-system-HSD','-t','commands'],text=True).splitlines() if l.endswith('epapp_loader.c'))
args=shlex.split(cmd)
print(args[-10:])
args=args[:args.index('-MD')] if '-MD' in args else args[:args.index('-o')]
args=[x for x in args if not x.startswith('-flto')]
sp.run(args+['-Os','-fno-lto','-ffunction-sections','-fdata-sections','-I'+str(root/'system/port/epass_apps'),'-c',str(src/'usb_cast_rtos.c'),'-o','cast.o'],cwd='build-system-HSD',check=True)
sp.run(['arm-none-eabi-strip','--strip-debug','cast.o'],cwd='build-system-HSD',check=True)
sp.run([sys.executable,str(src/'mk_epapp.py'),'--elf','build-system-HSD/cast.o','--slug','usb_cast','--name','潮间带USB 副屏投屏','--desc','潮间带网络 · 电脑确认后自动投屏，断开后自动重连','--version','1.1.2','--entry','app_usb_cast_main','--icon',str(src/'icon.png'),'--out-dir',str(dst)],check=True)
b=(dst/'app.epapp').read_bytes()
p=root/'system/port/epass_apps/gm_plugins.inc'
s=p.read_text()
line='{"usb_cast","",%d,{%s}},'%(len(b),','.join(map(str,hashlib.sha256(b).digest())))
rows=[l for l in s.splitlines() if not (l.startswith('{"usb_cast"') and not l.startswith(('{"usb_cast","",14856,{153,200,231','{"usb_cast","",14588,{83,154,59')))]
rows.insert(1,line)
p.write_text('\n'.join(rows)+'\n')
print(len(b),hashlib.sha256(b).hexdigest())
