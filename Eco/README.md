# 临海 OS Eco 6.1 R7T · Linux 5.4.302

[下载临海 OS 完整包](https://github.com/LiCanglan/LittoralOS/releases/download/littoral-1/LittoralOS-Eco6.1-R7T.zip) · [SHA-256](../Littoral-SHA256SUMS.txt)

临海 OS · LITTORAL OS 首次更名构建，已通过离线检查，尚未真机刷测。请先备份。LX7P 采用 GN2 浏览器自动切换版，不含 C3。P9P 为纯 RTOS。两者均包含 HSD、WANG、BOE 的板载和 TF 版本。Eco 采用原版刷写方式，会清空 NAND。旧镜像标识、配置路径和历史附件文件名保留，以兼容升级和下载。

## 历史版本与资料

原版 a2.1 播放器与 Linux，低内存启动测试版。

适合保留 a2.1 安装方式的设备。32 MiB 机型使用 RGB565 启动缓冲，64 MiB 机型保留 32 位启动缓冲。

**原刷机程序会清空 NAND。** 先备份，再阅读压缩包中的安装说明。源码包含内核与补丁，播放器仍依赖原版二进制。独立重建还需要原版及 R2 镜像。测试日志不随本次公开归档分发。

| 下载 | 大小 |
|---|---:|
| [原装方式刷机包](https://github.com/LiCanglan/LittoralOS/releases/download/eco-6.1-r7t/GunmuOS-Eco6.1-R7T.zip) | 42.62 MiB |
| [内核源码、补丁和构建脚本](https://github.com/LiCanglan/LittoralOS/releases/download/eco-6.1-r7t/GunmuOS-Eco6.1-R7T-Source.zip) | 108.85 MiB |

[SHA-256 校验清单](SHA256SUMS.txt)

[开发说明](source/README.md) · [内核配置及补丁](source)

[返回系统目录](../README.md)
