# 新固件接入说明

本包用于 F1C100S / F1C200S 电子通行证，板型 0.3.1、HSD、360 × 640、128 MiB SPI NAND。128 MiB 是闪存。32 / 64 MiB 是两款主控的 DRAM。保留新固件自己的 UI、按键、素材、USB 功能与版本管理。不要把这个 ZIP 交给刷机程序。

先运行 `python tools/check.py`。根据源码树选一条路线。两条路线的内核接口、视频格式、分区和刷写工具不同，不要混装。

## 新版 Linux 和 U-Boot 移植

优先选择含 `src/vdec/vdec_v4l2.c`、`src/render/mediaplayer.c` 的 Neo 工程。使用 Linux 5.4.99、U-Boot 2020.07、Buildroot、Cedrus Request API、DMA-BUF 与 DRM。解码输出保持平铺 NV12，直接导入显示设备。送入硬解的压缩 NAL 仍然需要拷贝，倒装屏另有旋转路径。当前面向 MP4 / H.264 单切片。没有实机数据证明两种硬解方案的绝对速度排名。

先在新目录试装。源码工具默认拒绝覆盖已有输出。SDK 和应用都使用自己的副本。版本不匹配则检查报错及 patches 中的差异，保留新工程改动。不要将 reference 整树覆盖另一个版本。

```sh
python3 tools/port.py /path/to/drm_app_neo /path/to/new-player
```

上面只移植播放器。整套移植用以下命令，选择带原工程路径的一条或只用默认版本的一条。不要在 Windows 的 /mnt/c 或 /mnt/e 上构建 Buildroot。推荐 Ubuntu 24.04 原生 Linux 文件系统，非 root 用户，工作目录为全新、无空格 ASCII 路径。需准备 Git、make、gcc/g++、rsync、cpio、unzip、wget、file、bc、bison、flex、gawk、swig、libncurses-dev、libssl-dev、python3-dev、mtd-utils、fakeroot 等 SDK 构建依赖。初次构建还需下载上游源码。

```sh
python3 tools/system.py "$HOME/f1-work" --sdk /path/to/buildroot --app /path/to/drm_app_neo --jobs 4
# 或下载固定版本
python3 tools/system.py "$HOME/f1-default" --jobs 4
```

加 `--stage-only` 仅生成源码。使用已有 SDK 时要求源文件与 tools/board.lock 匹配。默认版本来自 rhodesepass/buildroot 的 5d26cf53d67d983be2b08f456c6535151f00b038 和其配方指定的 rhodesepass/drm_app_neo 的 da86dacbb492e3df4c5e10d601cf140d8cf622a9。本机离线测试使用现有 work/neo 源码快照，未确认它的 Git 提交号。Linux 构建入口不执行刷写。

工作树中 player 是接入后的应用，buildroot 是独立系统树。在 player 上迭代后，用相同工作目录续编。

```sh
python3 tools/system.py "$HOME/f1-work" --resume --target epass_drm_app-rebuild
python3 tools/system.py "$HOME/f1-work" --resume
```

只有系统完整编译成功后，才会在 buildroot/output/images 生成 u-boot-sunxi-with-nand-spl.bin、boot.itb、rootfs_ubi.img。这是新版 FIT 分区方案，不能用老 a2.1 工具写入。移植包不包含已验证的整机镜像。实机前应备份原设备，核对分区、环境设备编号 0.3、屏幕 hsd、坏块和面板时序。优先在独立测试介质验证。普通 NAND 读失败改入 DFU，明确发起的原厂刷机信箱仍可能擦除分区。没有改 CPU 或 DRAM 时钟。

## 沿用 Eco 6.1 的工程

若看到 build_prts.py、core.h、display.c、power.py、link.ld、apps_pack.py，应选这条。保持 a2.1 Cedar、原内核、原 U-Boot、原刷写方法。不会移入 Neo 的 V4L2 栈。适配器对原播放器 ARM 调用位置做检查。适用于 RebootFix / Precision 同源工程。在原工作目录旁另建副本，以保留其相对路径依赖。下例从本机工作区根目录使用 PowerShell，$kit 指向解压后的 F1Base 目录。

```powershell
$z = (Resolve-Path work/zigcc/ziglang/zig.exe).Path
$v = (Resolve-Path work/console/.venv/Scripts/python.exe).Path
$env:PYTHONPATH = (Resolve-Path work/libs).Path
$env:FWROOT = 'E:\桌面\a2.1播放器_proj0cpy'
$env:APP = 'eco6.elf'
& $v "$kit/adapters/eco.py" work/eco61precision work/eco-f1-copy --zig $z
# 改动副本后原命令末尾加 --reuse 可增量编译
Push-Location work/eco-f1-copy
& $v build_prts.py "$env:FWROOT/firmware/ubi.img"
& $v apps_pack.py
& $v verify_apps.py
& $v "$kit/tests/eco_wait.py" .
& $v test_reboot.py
& $v regress.py "$env:FWROOT/firmware/ubi.img"
Pop-Location
```

逐条检查退出码。该路径输出的 apps.img 还需交给新固件自己的打包流程。不要把旧包的固件、图标、版本或应用列表覆盖新版。Cedar 内存紧张时重试 1 MiB、512 KiB、256 KiB 的机制仍由原工程实现。新增适配器只调整常态码流缓冲区已满时的等待序列为 2、4、8、16、32、50 毫秒，之后保持 50 毫秒。省电模式仍用原来的 50 毫秒。更早唤醒可能增加唤醒次数。

## 单独使用库

prebuilt/libf1base.a 目标为 ARM926EJ-S、ARMv5TE、小端 EABI、软浮点，独立于系统调用。include/bitreader.h 是 Neo 兼容接口。include/f1base.h 提供帧时钟、窗口命中检查、队列深度和空槽等待。按每个播放会话独立创建 f1_pacer，输入单调微秒时钟，帧间隔的小数以余数和分母保存。f1_window 只描述缓存，实际 I/O 在 mp4_demux.c。跨文件或重新打开时清空窗口。预编译库按静态非 PIC 链接构建，PIE 或共享库请用目标工具链编译源码。tools/port.py 已集成源码，不要再重复链接库。

```sh
python3 tools/build.py --zig /path/to/zig
python3 tests/board.py /path/to/zig /path/to/staged/buildroot
python3 tests/compare.py /path/to/zig /path/to/original/neo /path/to/staged/player /path/to/assets
```

库编译仅需 Python 3.9+ 和 Zig 0.13。ARM 测试另需 Git、unicorn、pyelftools、av 和含 MP4 的本地素材目录。compare.py 只在仿真中替换文件读取与部分内存复制，使用测试素材的实际数据，未模拟完整硬件。测试用的 assert 不要用 python -O 关闭。

## 授权和来源

本包提供修改源码和接入工具。公共库与移植工具按 GPL-3.0-or-later 提供，见 COPYING。源工程的文件及补丁沿用其原许可证及声明。Buildroot 和 Neo 源码由各自上游提供，Linux 内核和 U-Boot 改动遵循各自项目许可。仅本地使用，不含用户视频、私有配置或完整刷机工具。
