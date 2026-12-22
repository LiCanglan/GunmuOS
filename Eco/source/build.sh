#!/bin/bash
set -euo pipefail
export ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- LC_ALL=C
export KBUILD_BUILD_USER=eco KBUILD_BUILD_HOST=f1base KBUILD_BUILD_VERSION=1
export KBUILD_BUILD_TIMESTAMP='2026-12-20 17:10:00 UTC'
SRC=$(cd "$(dirname "$0")";pwd)
OUT="$SRC/eco302-r7t"
mkdir -p "$OUT"
cd "$HOME"
if [ "$#" = 0 ]; then
 test ! -e linux-5.4.302
 echo "ae6a3207f12aa4d6cfb0fa793ec9da4a6fcdfdcb57d869d63d6b77e3a8c1423d  $SRC/linux302.tar.xz" | sha256sum -c -
 tar xf "$SRC/linux302.tar.xz"
 cd linux-5.4.302
 for f in "$SRC"/board/{allwinner/suniv-f1c100s,rhodesisland/epass}/patch/linux/*.patch; do
   case "$f" in
    *0006-Add-rfkill*) continue ;; # Wireless is disabled on this board
    *0014-Add-GD5F1*) sed 's/^\([[:space:]]*\)0,$/\1SPINAND_HAS_QE_BIT,/' "$f" | patch -p1 --batch ;;
    *0006-initalize*) (cat "$f";echo) | patch -p1 --batch ;;
    *) patch -p1 --batch < "$f";;
   esac
 done
 cp drivers/gpu/drm/sun4i/sun4i_drv.c "$OUT/before.c"
 cp drivers/spi/spi-mem.c "$OUT/before-spi.c"
 python3 "$SRC/tune.py" .
 python3 "$SRC/bootopt.py" .
 python3 "$SRC/restartfix.py" .
 python3 "$SRC/r3kernel.py" .
 python3 "$SRC/panel.py" .
 python3 "$SRC/r7scroll/scroll.py" .
 python3 "$SRC/r7guard/lowram.py" .
 cp drivers/gpu/drm/sun4i/sun4i_drv.c "$OUT/after.c"
 cp drivers/spi/spi-mem.c "$OUT/after-spi.c"
 cp "$SRC/r7guard/kernel.config" .config
 make olddefconfig
else
 cd linux-5.4.302
fi
cp .config "$OUT/kernel.config"
for opt in ARCH_SUNXI CPU_ARM926T AEABI MTD_SPI_NAND MTD_UBI UBIFS_FS VIDEO_SUNXI_CEDAR_VE VIDEO_SUNXI_CEDAR_ION DRM_SUN4I SHIROGANE_SIMPLE_ST7701_INIT USB_CONFIGFS_F_FS MMC_SUNXI NO_HZ_IDLE MODULES; do
 grep -qx "CONFIG_$opt=y" .config || { echo "missing $opt";exit 1; }
done
make -j6 zImage
cp arch/arm/boot/zImage System.map "$OUT/"
arm-linux-gnueabi-size vmlinux
test $(stat -c%s "$OUT/zImage") -lt 5242880
sha256sum "$OUT/zImage"
