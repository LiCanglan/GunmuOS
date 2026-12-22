"""Stage the board in a separate copy of the pinned BSP."""
from pathlib import Path
import sys,json,hashlib,re
from port import copy,replace
BSP='5d26cf53d67d983be2b08f456c6535151f00b038'
def put(p,text):p.write_bytes(text.encode())
def read(p):return p.read_text('utf8')
def board(root):
    b=root/'board/rhodesisland/epass'
    for n,h in json.loads(Path(__file__).with_name('board.lock').read_text()).items():
        if hashlib.sha256(read(root/n).encode()).hexdigest()!=h:raise ValueError('BSP mismatch '+n)
    # Keep explicit flasher mailbox unchanged. A failed ordinary boot must
    # never fall through to the erase command used by the factory flasher.
    p=b/'uboot.env'
    before,t=read(p).split('checkdtbsfit=',1)
    t=replace(t,'run rundfu;','run f1_recover;',5)
    for args in ('0x100000 $dtbsfitsize','$kernelfitoff $kernelfitsize'):
        command='mtd read spi-nand0 $fitaddr '+args
        t=replace(t,command+';', 'if '+command+'; then true; else run f1_recover; fi;')
    for at in ['$fitaddr 0x100000','${fitaddr} ${kernelfitscan}']:
        cmd='mtd read spi-nand0 '+at+' 0x800;'
        t=replace(t,cmd,'mw.l $fitaddr 0 1; '+cmd)
    t=t.replace('if itest ${kernelfitsize} -gt 0x500000;', 'setexpr f1_left 0x700000 - ${kernelfitscan}; if itest ${kernelfitsize} -gt ${f1_left};',1)
    t=replace(t,'patchbasic=fdt addr $dtbaddr; fdt resize 32768; fdt apply $dtboaddr;', 'patchbasic=fdt addr $dtbaddr && fdt resize 32768 && fdt apply $dtboaddr;')
    t=replace(t,'run patchbasic; run patchinterface;', 'if run patchbasic; then true; else run f1_recover; fi; run patchinterface;')
    put(p,before+'f1_recover=while true; do if test "${bootdev}" = "sd"; then run enterdfu_sd; else run enterdfu; fi; sleep 1; done\n\ncheckdtbsfit='+t)
    # Adapt the DRAM handoff after overlays. Re-query the reserved memory
    # offset after mutating /chosen as libfdt can relocate subsequent nodes.
    p=next((b/'patch/uboot').glob('0021-*'))
    u=replace(read(p),'+\tu32 size;', '+\tu32 size;\n+\tint chosen;')
    u=replace(u,'+\tsize = (gd->ram_size > 32 * 1024 * 1024) ? (32 << 20) : (16 << 20);','''+	/* Unknown RAM stays conservative. */
+	size = gd->ram_size == (64UL << 20) ? (32U << 20) : (16U << 20);
+	chosen = fdt_path_offset(blob, "/chosen");
+	if (chosen >= 0 && (gd->ram_size == (64UL << 20) ||
+			    gd->ram_size == (32UL << 20))) {
+		if (fdt_setprop_u32(blob, chosen, "epass,dram-mib", gd->ram_size >> 20))
+			printf("epass: optional DRAM handoff unavailable\\n");
+		rmem = fdt_path_offset(blob, "/reserved-memory");
+		if (rmem < 0)
+			return;
+	}''')
    put(p,replace(replace(u,'+917,42','+917,53'),'+963,8','+974,8'))
    p=b/'linux.defconfig'
    t=replace(read(p),'CONFIG_DEBUG_FS=y','# CONFIG_DEBUG_FS is not set')
    put(p,t+'''
CONFIG_PREEMPT_VOLUNTARY=y
CONFIG_HZ_100=y
CONFIG_NO_HZ_IDLE=y
# CONFIG_SCHED_DEBUG is not set
# CONFIG_SCHEDSTATS is not set
CONFIG_LOCALVERSION="-epass-f1"
''')
    # Retire stale DMA addresses on streamoff and allocation failures.
    # Update the two hunks in place, retaining all original context.
    p=next((b/'patch/linux').glob('0015-*'))
    u=read(p)
    delta=0
    chunks=re.split(r'(?=^@@ -)',u,flags=re.M)
    for i,c in enumerate(chunks):
        if i==0:continue
        a=c
        if '+\t\tif (!output_buf->codec.h264.mv_col_buf)' in c:
            c=replace(c,'+\t\t\toutput_buf->codec.h264.mv_col_buf_size = 0;', '+\t\t\toutput_buf->codec.h264.mv_col_buf_size = 0;\n+\t\tif (!output_buf->codec.h264.mv_col_buf)\n+\t\t\toutput_buf->codec.h264.mv_col_buf_dma = 0;')
        if '+\t\t\tbuf->codec.h264.mv_col_buf_size = 0;' in c:
            c=replace(c,'+\t\t\tbuf->codec.h264.mv_col_buf_size = 0;', '+\t\t\tbuf->codec.h264.mv_col_buf = NULL;\n+\t\t\tbuf->codec.h264.mv_col_buf_dma = 0;\n+\t\t\tbuf->codec.h264.mv_col_buf_size = 0;')
        extra=c.count('\n')-a.count('\n')
        chunks[i]=re.sub(r'\+(\d+),(\d+) @@',lambda m:'+'+str(int(m[1])+delta)+','+str(int(m[2])+extra)+' @@',c,count=1)
        delta+=extra
    if delta!=4:raise RuntimeError('unexpected driver')
    put(p,''.join(chunks))
    p=next((b/'patch/linux').glob('0028-*'))
    u=read(p)
    i=u.index('+++ b/drivers/staging/media/sunxi/cedrus/Makefile')
    j=u.index('\n--- a/',i)
    u=u[:i]+replace(u[i:j],'+2,4 @@','+2,8 @@')+'''
+
+CFLAGS_cedrus_h264.o += -O2
+CFLAGS_cedrus_dec.o += -O2
+CFLAGS_cedrus_video.o += -O2'''+u[j:]
    put(p,u)
    f=b/'rootfs/etc/init.d/S00f1memory'
    put(f,'''#!/bin/sh
case "$1" in start|restart) ;; *) exit 0;; esac
mem=$(awk '/^MemTotal:/{print $2;exit}' /proc/meminfo)
case "$mem" in ''|*[!0-9]*) exit 0;; esac
if [ "$mem" -gt 0 ] && [ "$mem" -lt 40960 ]; then
    for name in watermark_boost_factor page-cluster; do
        file=/proc/sys/vm/$name
        if [ -w "$file" ]; then echo 0 >"$file"; fi
    done
fi
exit 0
''')
    f.chmod(0o755)
    cfg='\n'.join(l for l in read(b/'rhodesisland_epass_defconfig').splitlines() if not l.startswith('BR2_PACKAGE_HOST_GDB'))+'\n'
    put(root/'f1_defconfig',cfg+'BR2_CCACHE=y\nBR2_CCACHE_USE_BASEDIR=y\nBR2_OPTIMIZE_S=y\n')
    print('BSP staged',root)
if __name__=='__main__':
    src,out=map(Path,sys.argv[1:])
    copy(src,out)
    board(out)