from pathlib import Path
import sys
r=Path(sys.argv[1])
def sub(path,old,new):
 p=r/path
 s=p.read_text()
 assert s.count(old)==1,path
 p.write_text(s.replace(old,new))
sub('init/main.c','\tpr_notice("%s", linux_banner);','''	/* Retain all messages in the ring, skip routine boot console writes.
	 * Explicit loglevel/quiet/debug options are parsed after this point. */
	console_loglevel = 6;
	pr_notice("%s", linux_banner);''')
sub('init/do_mounts.c','\tROOT_DEV = s->s_dev;','''	ROOT_DEV = s->s_dev;
	if (console_loglevel == 6 && !strstr(saved_command_line, "loglevel="))
		console_loglevel = CONSOLE_LOGLEVEL_DEFAULT;''')
sub('mm/page_alloc.c','pr_info("Memory: %luK/','pr_notice("Memory: %luK/')
sub('drivers/gpu/drm/sun4i/sun4i_drv.c','		ret = follow_pfn(vma, uaddr, &pfn);','''		ret = follow_pfn(vma, uaddr, &pfn);
		/* A lazily mapped ION buffer may not have its first PTE yet. */
		if (ret && vma->vm_ops && vma->vm_ops->fault) {
			ret = fixup_user_fault(current, mm, uaddr, 0, NULL);
			if (!ret)
				ret = follow_pfn(vma, uaddr, &pfn);
		}''')