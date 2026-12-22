# 滚木 OS 7 LX7 · RTOS 与 Linux

主系统采用 RTOS，带 Linux 应用兼容组件和 GMA 1.1。

适用于嘉立创 0.3.1、360 × 640、128 MiB W25N01GV。F1C100S 和 F1C200S 共用同一套发行包。烧写器分别为 NAND 和 TF 选择屏幕。

从 LX3 至 LX6 内置盘系统升级，选下方对应屏幕的 OTA，解压后将唯一的 EPU 放进内置盘 update 目录，在「应用 → 系统维护 → 固件更新」核对型号。保留根目录已有的 LX3 linux.gmx。TF 版使用镜像内的 linux-tf.gmx，两者不能混用。

首次安装请完整解压发行包，阅读 README 后再运行 ArkEPass-Flasher.exe。全新烧录会清空内置盘，制卡会覆盖整张卡。

| 下载 | 大小 |
|---|---:|
| [完整发行包，含刷写器、NAND 和 TF](https://github.com/LiCanglan/GunmuOS/releases/download/lx7/GunmuOS-7-LX7-Release.zip) | 48.65 MiB |
| [瀚彩 HSD 升级包](https://github.com/LiCanglan/GunmuOS/releases/download/lx7/GunmuOS-7-LX7-HSD.zip) | 4.52 MiB |
| [京东方 BOE 升级包](https://github.com/LiCanglan/GunmuOS/releases/download/lx7/GunmuOS-7-LX7-BOE.zip) | 4.52 MiB |
| [老王 WANG 升级包](https://github.com/LiCanglan/GunmuOS/releases/download/lx7/GunmuOS-7-LX7-WANG.zip) | 4.52 MiB |
| [系统源码、TF 差异和构建依赖](https://github.com/LiCanglan/GunmuOS/releases/download/lx7/GunmuOS-7-LX7-Source.tar.gz) | 220.06 MiB |

[SHA-256 校验清单](SHA256SUMS.txt)

## 源码

[内置盘工程](system) · [TF 差异](tf-overlay) · [刷写器](flasher)


在 Linux 文件系统解压完整源码包，使用 Bash、CMake、Ninja、Python 3、GNU Arm Embedded 工具链（含 newlib）。执行 `bash build-lx7.sh HSD`，可将 HSD 换成 BOE 或 WANG。JOBS 控制并行度。构建不连接硬件。

- system 为内置盘工程，tf-overlay 包含 TF 版本的四个差异文件。脚本分别生成 build-system-屏幕和 build-tf-system-屏幕下的 images。
- gm-net 收录 TLS 和熵源依赖。已将构建路径改为相对路径。flasher 为 Windows 刷写器源代码。
- linux 目录保留 LX7 沿用的两份 LX3 兼容组件、初始化代码、配置和打包脚本。gmlx3 用于内置盘，gmtf3 用于 TF。发布镜像请用对应版本，切勿混用。重新制作兼容组件还需要外部原版根文件系统、内核、设备树和交叉工具链。card 中的制卡脚本是工程参考，依赖原测试目录和 ARM 仿真环境。普通用户直接下载发行包中的成品卡镜像。
- system 内早期版本的项目说明仅作历史参考。第三方代码适用各自的许可。


[返回系统目录](../README.md)
