from pathlib import Path as P
import subprocess as S,shlex,sys,os
lx=P(sys.argv[1]).resolve()
root=lx/'system'
build=lx/'build-system-HSD'
os.chdir(P(__file__).resolve().parent)
flags=next(l for l in S.check_output(['ninja','-C',str(build),'-t','commands'],text=True).splitlines() if '/gm/runtime.c' in l)
args=shlex.split(flags.split(' -MD ')[0])
args+=['-I'+str(root/'third_party/epass-applications'),'-I'+str(root/'third_party/epass-applications/hal/include'),'-fno-builtin','-fvisibility=hidden','-fPIC','-Os','-c','app_lx.c','-o','app_lx.o']
S.run(args,check=True)
symbols=S.check_output(['arm-none-eabi-nm','-u','app_lx.o'],text=True)
names=sorted(set(l.split()[-1] for l in symbols.splitlines() if l and '__aeabi' not in l and '_GLOBAL_OFFSET_TABLE_' not in l))
print(len(names),' '.join(names));exec(P('exports.py').read_text())
