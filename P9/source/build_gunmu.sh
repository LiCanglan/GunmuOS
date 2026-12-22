#!/bin/bash
# Run in an extracted source tree under the Linux filesystem. Never touches a device.
set -euo pipefail
cd "$(dirname "$0")"
export LC_ALL=C.UTF-8
jobs=$(nproc)
if (( jobs > 6 ));then jobs=6; fi
python3 tools/panel_a21.py --check
cmake -S . -B host -G Ninja -DEPASS_BUILD_HOST_TESTS=ON
cmake --build host -j "$jobs"
ctest --test-dir host --output-on-failure
cc -Iinclude tests/gm_checks.c -o host/gm_checks
host/gm_checks
for mode in arm tf wang boe tfwang tfboe;do
    lcd=1; tag=HSD
    if [[ "$mode" == *wang ]];then lcd=0; tag=WANG;fi
    if [[ "$mode" == *boe ]];then lcd=2; tag=BOE;fi
    tfonly=OFF
    if [[ "$mode" == tf* ]];then tfonly=ON;fi
    cmake -S . -B "$mode" -G Ninja -DCMAKE_TOOLCHAIN_FILE=toolchain-arm-suniv.cmake -DGM_DEFAULT_LCD="$lcd" -DEPASS_FW_TAG="GunmuOS-7.0-P9-$tag" -DGM_SD_ONLY="$tfonly"
    cmake --build "$mode" -j "$jobs"
    arm-none-eabi-size "$mode/"*.elf
    dst=validation/nand
    if [[ "$mode" != arm ]];then dst=validation/$mode;fi
    mkdir -p "$dst"
    cp "$mode"/images/{*.epfw,*.bin,*.epu} "$dst/"
    for kind in rtos bootloader; do
        arm-none-eabi-nm -n "$mode/epass-$kind.elf" >"validation/$mode-$kind.nm"
        cp "$mode/epass-$kind.bin" "validation/$mode-$kind.bin"
    done
    arm-none-eabi-nm -n "$mode"/epass-spl.elf > "validation/$mode-spl.nm"
done
arm-none-eabi-nm -n arm/epass-rtos.elf > validation/r.nm
cp arm/epass-rtos.bin validation/r.bin
for mode in tf tfwang tfboe;do
    tag=HSD
    if [[ "$mode" == tfwang ]];then tag=WANG;fi
    if [[ "$mode" == tfboe ]];then tag=BOE;fi
    python3 tools/pack_images.py --spl-raw "$mode"/epass-spl.raw --rtos-bin "$mode"/epass-rtos.bin \
        --bl-bin "$mode"/epass-bootloader.bin --out-dir "$mode"/images --sd-data-mib 512 --tag "GunmuOS-7.0-P9-$tag"
done
echo "Use tf/images/epass-sdcard.img for card testing only, arm/images/epass-universal.epu for NAND OTA."
if python3 -c 'import unicorn, PIL' 2>/dev/null;then
    (cd validation && python3 spl_test.py && python3 smoke.py && python3 glass_test.py && python3 board_key_test.py && python3 monitor_test.py && python3 panel_test.py && python3 color_test.py && python3 channel_test.py && python3 web_apps_test.py && python3 gallery_test.py)
fi

