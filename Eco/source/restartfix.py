from pathlib import Path
import sys
root=Path(sys.argv[1])
def patch(f,pairs):
 p=root/f
 s=p.read_text()
 for a,b in pairs:
    assert s.count(a)==1,(f,a)
    s=s.replace(a,b)
 p.write_text(s)
h='include/drm/drm_gem_cma_helper.h'
p='drivers/gpu/drm/drm_gem_cma_helper.c'
q='drivers/gpu/drm/sun4i/sun4i_drv.c'
pool=Path(__file__).with_name('eco_wc.inc').read_text()
fb='drivers/gpu/drm/drm_fb_helper.c'
if 'EPASS:panel-init' not in (root/fb).read_text():
 mark='ret = register_framebuffer(info);\n\tif (ret < 0)\n\t\treturn ret;'
 patch(fb,[(mark,mark+'''
	/* Without fbcon the EPASS player only calls SETPLANE. Provide the
	 * initial CRTC configuration once, after registration and unlock. */
	if (!IS_ENABLED(CONFIG_FRAMEBUFFER_CONSOLE) &&
	    of_device_is_compatible(dev->dev->of_node, "allwinner,suniv-f1c100s-display-engine")) {
		int rc = drm_fb_helper_restore_fbdev_mode_unlocked(fb_helper);

		pr_notice("EPASS:panel-init %d\\n", rc);
	}'''),('#include <linux/module.h>','#include <linux/module.h>\n#include <linux/of.h>')])
if 'static DEFINE_MUTEX(eco_wc_lock)' in (root/p).read_text():
 assert pool in (root/p).read_text() and 'eco_cma_lifetime(drm, false)' in (root/q).read_text()
 sys.exit()
needle='struct drm_gem_cma_object {'
patch(h,[(needle,'void eco_cma_lifetime(struct drm_device *drm, bool enable);\n\n'+needle)])
start='/**\n * DOC: cma helpers'
s=(root/p).read_text()
a=s.index('cma_obj->vaddr = dma_alloc_wc(')
b=s.index(';',a)
patch(p,[(start,pool+'\n'+start),(s[a:b],'cma_obj->vaddr = eco_alloc_wc(drm, size, &cma_obj->paddr)'),('dma_free_wc(gem_obj->dev->dev, cma_obj->base.size,','eco_free_wc(gem_obj->dev, cma_obj->base.size,')])
patch(q,[('drm_fbdev_generic_setup(drm, 32);','''drm_fbdev_generic_setup(drm, 32);
	if (of_device_is_compatible(dev->of_node, "allwinner,suniv-f1c100s-display-engine"))
		eco_cma_lifetime(drm, true);'''),('drm_dev_unregister(drm);','eco_cma_lifetime(drm, false);\n\tdrm_dev_unregister(drm);')])
