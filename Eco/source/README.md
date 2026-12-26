# 临海 OS Eco 6.1 R7T 低内存版构建文件

内核源码、板级补丁、配置、恢复页、播放器改动与镜像构建脚本。播放器仍基于原版二进制。app/pages.bin 为已编码字库及界面资源，app/launcher 用于提取启动器接口地址。独立重建需要原版和 R2 的两个镜像。tests/guard 目录收录本次离线运行结果，其他测试为之前版本的记录，虚拟硬件和测试素材未随包提供。

## 内核和恢复页

使用 Ubuntu 24.04、arm-linux-gnueabi-gcc 13.3、make、patch、flex、bison、bc、libssl-dev 和 Python 3。在包根目录执行 bash build.sh，首次运行需要家目录下没有 linux-5.4.302 目录，输出为 eco302-r7t/zImage。执行 bash r3rescue.sh 输出 perf/recover。使用独立目录保留原构建内容。

## 播放器和 UBI

将原版 a2.1 的 firmware/ubi.img 复制为 app/base.img，SHA-256 为 c6d462ec6b027497a8f75783f4b9326dc50d332b769774769f2574cead965fdd。将 R2 RestartFix 的 firmware/ubi.img 复制为 restart/ubi.img。保留新生成的 perf/recover。Windows PowerShell 中使用 Zig 0.13.0 和 Python 3.12，按顺序运行以下命令。

    python -m pip install keystone-engine==0.9.2 pyelftools==0.33 lzallright==0.2.6
    Set-Location app
    ./compile.ps1 -Zig zig
    python build_prts.py base.img --elf-only
    python packdelta.py ../restart/ubi.img
    Set-Location ..
    python perfpack.py
    python r7scroll/ubi.py
    python r7guard/ubi.py

核对 r7guard/ubi.img 和 eco302-r7t/zImage 的散列值，详见 report.md。保留原版引导与配置。R7T 在 R3 内核基础上依次应用 panel.py、r7scroll/scroll.py 和 r7guard/lowram.py，沿用 R3 恢复程序。使用来自 R2 的镜像和原版镜像生成新版播放器及 UBI。刷写会清空 NAND。

也可以使用 R7S 中的 firmware/ubi.img，在本源码包根目录执行 python r7guard/ubi.py 原镜像路径，输出为 r7guard/ubi.img。离线测试依赖本地模拟器及素材。limit17-before.log 记录旧版在额外申请第 17 个缓冲时的预期失败。
