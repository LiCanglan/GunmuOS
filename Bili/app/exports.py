assert '_ctype_' not in names
if P('abi11.txt').exists():
 stable=P('abi11.txt').read_text().split()
 assert set(names)<=set(stable)
 names=stable
else:P('abi11.txt').write_text('\n'.join(names)+'\n')
asm='.syntax unified\n.arm\n.text\n.hidden gm_gate\n'
for i,name in enumerate(names):
 asm+=f""".global {name}
.hidden {name}
.type {name},%function
{name}:
 ldr ip,1f
0: add ip,pc,ip
 ldr ip,[ip]
 ldr pc,[ip,#{4*i}]
1: .word gm_gate-(0b+8)
"""
P('tramp.S').write_text(asm)
P('exports.S').write_text('.section .rodata.gm_table,"a",%progbits\n.balign 4\n.global gm_table\ngm_table:\n'+''.join('.word '+n+'\n' for n in names))
S.run('arm-none-eabi-gcc -marm -mcpu=arm926ej-s -mfloat-abi=soft -nostdlib -Wl,-Bsymbolic,-shared,-e,entry,--no-undefined -o app.elf app_lx.o tramp.S -lgcc'.split(),check=True)
reloc=S.check_output(['arm-none-eabi-readelf','-r','app.elf'],text=True)
assert all('R_ARM_RELATIVE' in l for l in reloc.splitlines() if 'R_ARM_' in l)
P('reloc.txt').write_text(reloc)
exec(P('pack_app.py').read_text().replace('0x31414d47,1,0','0x31414d47,1,1').replace("abi='1.0'","abi='1.1'").replace("version='1.1.0'","version='1.3.0'").replace('本机播放 / 安卓以太网或电脑网络桥','直接播放 / 下载到本地离线播放 / 手机或电脑 USB 网络桥'))


