from pathlib import Path
import sys
base=Path(sys.argv[1])
def change(rel,orig,new):
    file=base/rel
    text=file.read_text()
    if new in text:return
    assert text.count(orig)==1,rel
    file.write_text(text.replace(orig,new))
# Stock a2.1 requests 32 bits for the initial primary plane. The rotated
# fbcon owns the first mode set, before the application uses its own planes.
change("drivers/gpu/drm/sun4i/sun4i_drv.c",'''/* No fbcon: only the standby and recovery screen use this buffer. */
	if (of_device_is_compatible(dev->of_node, "allwinner,suniv-f1c100s-display-engine"))
		drm_fbdev_generic_setup(drm, 16);
	else
		drm_fbdev_generic_setup(drm, 32);''','''/* EPASS R7: fbcon sets up the initial 32-bit scanout. */
	drm_fbdev_generic_setup(drm, 32);''')
fb=base/'drivers/gpu/drm/drm_fb_helper.c'
s=fb.read_text()
if '/* Without fbcon the EPASS player' in s:
    pos=s.index('/* Without fbcon the EPASS player')
    end=s.index('\n	}',pos)+3
    assert 'EPASS:panel-init' in s[pos:end]
    s=s[:pos]+'''if (of_device_is_compatible(dev->dev->of_node, "allwinner,suniv-f1c100s-display-engine"))
		pr_notice("EPASS:fb0 %ux%u bpp=%u bytes=%u\\n", info->var.xres, info->var.yres, info->var.bits_per_pixel, info->fix.smem_len);'''+s[end:]
    fb.write_text(s)
file=base/'drivers/staging/shirogane/st7701init.c'
s=file.read_text()
if 'static void st7701_init_work' in s:
    s=s.replace('#include <linux/workqueue.h>','').replace('	struct work_struct init_work;','')
    s=s.replace('	int i,op,j,len;', '	unsigned int i, op, j, len;')
    start=s.index('	// printk("srgn:starting st7701')
    end=s.index('	i = 0;',start)
    s=s[:start]+'''	/* Outputs are acquired with CS inactive. Boards without RESET rely
	 * on power-on reset. Leave a settling interval before selecting LCD. */
	if (priv->rst) {
		gpiod_set_value(priv->rst, 0);
		msleep(120);
		gpiod_set_value(priv->rst, 1);
	}
	msleep(120);
'''+s[end:]
    a=s.index('		op = priv->seqarr[i++];')
    s=s[:a]+'''		static const u8 operands[] = { 0, 1, 2, 3, 1, 0, 1 };
		op = priv->seqarr[i++];
		if (op >= ARRAY_SIZE(operands) || operands[op] > priv->seq_count - i)
			return -EINVAL;
'''+s[s.index('		switch (op)',a):]
    s=s.replace('len = priv->seqarr[i++];','''len = priv->seqarr[i++];
				if (len > priv->seq_count - i)
					return -EINVAL;''')
    a=s.index('static void st7701_init_work')
    b=s.index('static const struct of_device_id',a)
    s=s[:a]+'''static int st7701init_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct device_node *np = dev->of_node;
	struct st7701_init_private_data *priv;
	int ret;

	if (!np)
		return -ENODEV;
	priv = devm_kzalloc(dev, sizeof(*priv), GFP_KERNEL);
	if (!priv)
		return -ENOMEM;
	priv->dev = dev;
	/* Preserve -EPROBE_DEFER. Missing reset is expected on HSD 0.3.1. */
	priv->cs = devm_gpiod_get(dev, "cs", GPIOD_OUT_HIGH);
	if (IS_ERR(priv->cs))
		return PTR_ERR(priv->cs);
	priv->sda = devm_gpiod_get(dev, "sda", GPIOD_OUT_LOW);
	if (IS_ERR(priv->sda))
		return PTR_ERR(priv->sda);
	priv->scl = devm_gpiod_get(dev, "scl", GPIOD_OUT_LOW);
	if (IS_ERR(priv->scl))
		return PTR_ERR(priv->scl);
	priv->rst = devm_gpiod_get_optional(dev, "rst", GPIOD_OUT_HIGH);
	if (IS_ERR(priv->rst))
		return PTR_ERR(priv->rst);

	ret = of_property_count_u32_elems(np, "init-sequence");
	if (ret <= 0)
		return -EINVAL;
	priv->seq_count = ret;
	priv->seqarr = devm_kcalloc(dev, priv->seq_count, sizeof(u32), GFP_KERNEL);
	if (!priv->seqarr)
		return -ENOMEM;
	ret = of_property_read_u32_array(np, "init-sequence", priv->seqarr,
					 priv->seq_count);
	if (ret)
		return ret;

	ret = init_st7701(priv);
	gpiod_set_value(priv->cs, 1);
	if (ret)
		return ret;
	dev_notice(dev, "EPASS:panel-ready words=%d reset=%d\\n",
		   priv->seq_count, !!priv->rst);
	return 0;
}

'''+s[b:]
    s=s.replace('	.remove		= st7701init_remove,','')
    assert 'st7701init_remove' not in s and 'schedule_work' not in s
    file.write_text(s)
