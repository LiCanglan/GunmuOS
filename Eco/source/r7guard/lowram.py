"""Apply to the R7S kernel. Keep scanout timings and the player planes intact."""
import sys
from pathlib import Path
p=Path(sys.argv[1])/'drivers/gpu/drm/sun4i/sun4i_drv.c'
s=p.read_text()
old='''	/* EPASS R7: fbcon sets up the initial 32-bit scanout. */
	drm_fbdev_generic_setup(drm, 32);'''
new='''	/* Only the retained boot/console plane is smaller on 32 MiB EPASS.
	 * fbcon still performs the first modeset. Never infer size from free RAM.
	 * The separate application, video and overlay planes are unchanged. */
	if (of_device_is_compatible(dev->of_node, "allwinner,suniv-f1c100s-display-engine") &&
	    totalram_pages() <= (32UL << (20 - PAGE_SHIFT)))
		drm_fbdev_generic_setup(drm, 16);
	else
		drm_fbdev_generic_setup(drm, 32);'''
if new not in s:
    assert s.count(old)==1
    if '#include <linux/mm.h>' not in s:
        a=s.index('#include <linux/')
        s=s[:a]+'#include <linux/mm.h>\n'+s[a:]
    p.write_text(s.replace(old,new))
