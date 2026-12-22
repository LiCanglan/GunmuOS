"""Fresh in-tree build. Never invoke a flasher or use USB."""
from pathlib import Path
import os,subprocess,sys,argparse,platform
from bsp import BSP,board
from port import app,copy
def run(*a,cwd):subprocess.run(a,cwd=cwd,check=True)
def fetch(url,ref,d):
    d.mkdir()
    run('git','init','-q',cwd=d)
    run('git','fetch','--no-tags','--depth=1',url,ref,cwd=d)
    run('git','checkout','--detach','FETCH_HEAD',cwd=d)
    if subprocess.check_output(['git','rev-parse','HEAD'],cwd=d,text=True).strip()!=ref:
        raise ValueError('unexpected commit')
def build():
    p=argparse.ArgumentParser()
    p.add_argument('work',type=Path)
    p.add_argument('--sdk',type=Path)
    p.add_argument('--app',type=Path)
    p.add_argument('--jobs',type=int,default=4)
    p.add_argument('--stage-only',action='store_true')
    p.add_argument('--resume',action='store_true')
    p.add_argument('--target',choices=['all','toolchain','linux','uboot','epass_drm_app','epass_drm_app-rebuild'],default='all')
    a=p.parse_args()
    work=a.work.resolve()
    if not a.stage_only and platform.system()!='Linux':
        raise SystemExit("Full Buildroot needs Linux. No changes made. Use Linux native filesystem.")
    if any(c not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_./-' for c in str(work)) and not a.stage_only:
        raise ValueError('use an ASCII directory without spaces')
    if not 1<=a.jobs<=32:raise ValueError('jobs')
    r=work/'buildroot'
    marker=work/'.f1-stage'
    if not a.resume:
        work.mkdir(parents=True,exist_ok=False)
        if a.sdk:copy(a.sdk,r)
        else:fetch('https://github.com/rhodesepass/buildroot.git',BSP,r)
        board(r)
        player=a.app
        if not player:
            player=work/'reference'
            fetch('https://github.com/rhodesepass/drm_app_neo.git','da86dacbb492e3df4c5e10d601cf140d8cf622a9',player)
        app(player,work/'player')
        if (r/'local.mk').exists():raise ValueError('use a clean SDK without local.mk')
        (r/'local.mk').write_bytes(('EPASS_DRM_APP_OVERRIDE_SRCDIR = '+(work/'player').as_posix()+'\n').encode())
        marker.write_text(BSP)
    elif not marker.is_file() or marker.read_text()!=BSP or a.sdk or a.app:
        raise ValueError('resume only a previously prepared directory, without source flags')
    if a.stage_only:return
    if not (r/'Makefile').exists() or not (r/'package/epass_drm_app/epass_drm_app.mk').exists():
        raise RuntimeError('Incomplete SDK')
    if not (r/'.config').exists():
        run('make','BR2_DEFCONFIG='+str(r/'f1_defconfig'),'defconfig',cwd=r)
    cfg=(r/'.config').read_text()
    for line in ['BR2_CCACHE=y','BR2_arm=y','BR2_LINUX_KERNEL=y','BR2_TARGET_UBOOT=y','BR2_PACKAGE_EPASS_DRM_APP=y']:
        if line not in cfg.splitlines():raise ValueError('Missing '+line)
    run('make','BR2_PACKAGE_OVERRIDE_FILE='+str(r/'local.mk'),'BR2_JLEVEL='+str(a.jobs),a.target,cwd=r)
    if a.target=='all':
        images=r/'output/images'
        for fn in ['u-boot-sunxi-with-nand-spl.bin','boot.itb','rootfs_ubi.img']:
            if not (images/fn).stat().st_size:raise RuntimeError(fn+' missing')
        print('Review these files before hardware testing:',images)
if __name__=='__main__':build()