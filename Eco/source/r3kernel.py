from pathlib import Path
import sys
r=Path(sys.argv[1])/'drivers/gpu/drm'
p=r/'sun4i/sun4i_drv.c'
s=p.read_text()
if 'drm_fbdev_generic_setup(drm, 16)' not in s:
 assert s.count('drm_fbdev_generic_setup(drm, 32);')==1 and 'eco_cma_lifetime' in s
 p.write_text(s.replace('drm_fbdev_generic_setup(drm, 32);','''/* No fbcon: only the standby and recovery screen use this buffer. */
	if (of_device_is_compatible(dev->of_node, "allwinner,suniv-f1c100s-display-engine"))
		drm_fbdev_generic_setup(drm, 16);
	else
		drm_fbdev_generic_setup(drm, 32);'''))
p=r/'drm_fb_helper.c'
s=p.read_text()
a='pr_notice("EPASS:panel-init %d\\n", rc);'
if a in s:p.write_text(s.replace(a,'pr_notice("EPASS:panel-init %d fb=%ux%u bpp=%u bytes=%u\\n", rc, info->var.xres, info->var.yres, info->var.bits_per_pixel, info->fix.smem_len);'))
