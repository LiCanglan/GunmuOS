from pathlib import Path
import sys
r=Path(sys.argv[1])
spi=r/'drivers/spi/spi-mem.c'
s=spi.read_text()
def one(a,b):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,b)
one('int spi_mem_exec_op(struct spi_mem *mem, const struct spi_mem_op *op)\n{','''int spi_mem_exec_op(struct spi_mem *mem, const struct spi_mem_op *op)
{
	bool join_header;''')
one('	tmpbuf[0] = op->cmd.opcode;', '''	/*
	 * Only join contiguous TX bytes of ordinary 1-1-1 SPI NAND reads.
	 * Keep write, erase, device configuration and RX phases unchanged.
	 * On sun6i each transfer requires an IRQ and a completion wait.
	 */
	join_header = op->cmd.buswidth == 1 && op->addr.nbytes &&
		op->addr.buswidth == 1 && tmpbufsize <= 8 &&
		(!op->dummy.nbytes || op->dummy.buswidth == 1) &&
		(op->cmd.opcode == 0x13 || op->cmd.opcode == 0x0f ||
		 op->cmd.opcode == 0x03 || op->cmd.opcode == 0x0b) &&
		(op->data.dir == SPI_MEM_NO_DATA ||
		 (op->data.dir == SPI_MEM_DATA_IN && op->data.buswidth == 1)) &&
		of_device_is_compatible(mem->spi->dev.of_node, "spi-nand") &&
		of_device_is_compatible(ctlr->dev.of_node, "allwinner,suniv-f1c100s-spi");

	tmpbuf[0] = op->cmd.opcode;''')
for field in ['addr','dummy']:
 a=s.index('\t\txfers[xferpos].tx_buf = tmpbuf + '+('1;' if field=='addr' else 'op->addr.nbytes + 1;'))
 b=s.index('\t\ttotalxferlen += op->'+field,a)
 s=s[:a]+'''		if (join_header) {
			xfers[0].len += op->'''+field+'''.nbytes;
		} else {
'''+''.join('\t'+l for l in s[a:b].splitlines(True))+'''		}
'''+s[b:]
one('#include <linux/dmaengine.h>','#include <linux/dmaengine.h>\n#include <linux/of.h>')
spi.write_text(s)
p=r/'drivers/gpu/drm/sun4i/sun4i_drv.c'
s=p.read_text()
i=s.index('static int srgn_get_user_first_phys(')
j=s.index('static unsigned long uaddr_cache',i)
s=s[:i]+'''static int srgn_get_user_first_phys(unsigned long uaddr, phys_addr_t *phys)
{
	unsigned long pfn;
	long ret;
	struct page *page;
	struct vm_area_struct *vma;
	struct mm_struct *mm = current->mm;

	down_read(&mm->mmap_sem);
	vma = find_vma(mm, uaddr);
	if (!vma || uaddr < vma->vm_start) {
		up_read(&mm->mmap_sem);
		return -EFAULT;
	}
	if (vma->vm_flags & (VM_IO | VM_PFNMAP)) {
		ret = follow_pfn(vma, uaddr, &pfn);
		up_read(&mm->mmap_sem);
		if (ret)
			return ret;
	} else {
		up_read(&mm->mmap_sem);
		ret = get_user_pages_unlocked(uaddr & PAGE_MASK, 1, &page, 0);
		if (ret != 1)
			return ret < 0 ? ret : -EFAULT;
		pfn = page_to_pfn(page);
		put_page(page);
	}
	*phys = ((phys_addr_t)pfn << PAGE_SHIFT) + offset_in_page(uaddr);
	return 0;
}

'''+s[j:]
one('static int cache_count = 0;', '''static int cache_count = 0;
/* Index hints only. Compare the full key and retain the original slow path. */
static u8 srgn_hint[256];
static inline unsigned int srgn_bucket(unsigned long addr)
{
	return ((addr >> 12) ^ (addr >> 20) ^ (addr >> 6)) & 255;
}
''')
one('	for (i = 0; i < cache_count; i++){','''	unsigned int bucket = srgn_bucket(uaddr);
	unsigned int hit = srgn_hint[bucket];

	if (hit < cache_count && uaddr_cache[hit] == uaddr) {
		*out_phys = phys_addr_cache[hit];
		return 0;
	}
	for (i = 0; i < cache_count; i++){''')
one('			*out_phys = phys_addr_cache[i];','			srgn_hint[bucket] = i;\n			*out_phys = phys_addr_cache[i];')
one('	cache_count++;','	srgn_hint[srgn_bucket(uaddr)] = cache_count;\n	cache_count++;')
one('struct drm_srgn_atomic_commit_data kcmd[12] = {0};','struct drm_srgn_atomic_commit_data kcmd[12];')
one('		arg = &kcmd[i];','		arg = &kcmd[i];\n		if (arg->layer_id >= 4)\n			return -EINVAL;')
one('static struct drm_driver sun4i_drv_driver = {','''static void srgn_close(struct drm_device *drm, struct drm_file *file)
{
	cache_count = 0;
}

static struct drm_driver sun4i_drv_driver = {
	.postclose = srgn_close,''')
p.write_text(s)
for d,objs in {'gpu/drm/sun4i':['sun4i_drv','sun4i_backend','sun4i_frontend'],'spi':['spi-mem','spi-sun6i'],'staging/media/sunxi/cedar/ve':['cedar_ve'],'mmc/host':['sunxi-mmc']}.items():
 p=r/'drivers'/d/'Makefile'
 with p.open('a') as f:
    for obj in objs:f.write('\nCFLAGS_'+obj+'.o += -O2 -mtune=arm926ej-s\n')
