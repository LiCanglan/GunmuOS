# 潮间带 · INTERTIDAL

潮间带 · INTERTIDAL 机内名称更新版，已通过离线检查，尚未真机刷测。请先备份。LX7P 采用 GN2 浏览器自动切换版，不含 C3。P9P 为纯 RTOS。两者均包含 HSD、WANG、BOE 的板载和 TF 版本。Eco 采用原版刷写方式，会清空 NAND。旧镜像标识、配置路径和历史附件文件名保留，以兼容升级和下载。 [校验清单](INTERTIDAL-SHA256SUMS.txt)

升级时先更新电脑端潮间带网络，再用同包刷写器升级固件。LX7P 需重新导入 Linux 子系统才能更新启动和返回日志。旧组件可继续使用。

面向 F1C100S / F1C200S 电子通行证的固件、应用和开发工具。每条产品线收录一个版本。点击名称查看安装说明、分屏升级包、源码及校验值。

| 系统与工具 | 用途 | 主下载 |
|---|---|---|
| [潮间带网络 1.4.1](Network/README.md) | Windows x64 独立应用，修复横屏投屏上沿裁切，支持 H.264 硬解和托盘调节码率。 | [下载](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-2/IntertidalNet-1.4.1-Windows-x64.zip) |
| [潮间带 应用开发标准与 SDK 1.1](SDK/README.md) | GMA 编译、校验、示例与 EPAPP 打包工具。 | [下载](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-2/IntertidalSDK-1.1.zip) |
| [潮间带 7 LX7P · RTOS 与 Linux](LX7/README.md) | GN2 副屏 1.1.2，支持一键导入 Linux 子系统。 | [下载](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-2/INTERTIDAL-7-LX7P-Release.zip) |
| [潮间带 7 P9P · RTOS](P9/README.md) | GN2 副屏 1.1.2，支持 GMA 1.1。 | [下载](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-2/INTERTIDAL-7-P9P-Release.zip) |
| [潮间带 Eco 6.1 R7T · Linux 5.4.302](Eco/README.md) | 原版 a2.1 播放器与 Linux，低内存启动测试版。 | [下载](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-2/INTERTIDAL-Eco6.1-R7T.zip) |
| [潮间带哔哩哔哩 1.3 · LX7](Bili/README.md) | GMA 独立应用，支持直接播放、下载到本地和 USB 网络桥。 | [下载](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-2/IntertidalBili-1.3-LX7.zip) |
| [EPASS · Windows 模拟器](Simulator/README.md) | Eco 6.2 播放器模拟器与双主控 Linux 通用模拟器。 | [下载](https://github.com/LiCanglan/INTERTIDAL/releases/download/epass-simulators/EPASS-Universal.zip) |
| [F1Base 1.0 · ARM 开发组件](F1Base/README.md) | F1C 系列系统移植和播放器底层开发资料。 | [下载](https://github.com/LiCanglan/INTERTIDAL/releases/download/f1base-1.0/F1Base-1.0-Source-ARM.zip) |

## 选用和升级

[潮间带发行说明](https://github.com/LiCanglan/INTERTIDAL/releases/tag/intertidal-2) · [潮间带网络 Windows x64](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-2/IntertidalNet-1.4.1-Windows-x64.zip)

从旧版 GN2 升级时，请依次更新对应固件、应用商店中的 USB 副屏投屏插件和电脑上的潮间带网络。

- 想运行 Linux 兼容应用，选 [LX7P](LX7/README.md)。只使用 RTOS 的设备可查看 [P9P](P9/README.md)。沿用原 a2.1 安装流程可查看 [Eco](Eco/README.md)。
- 确认主板、屏幕品牌和存储介质。不同系统的 OTA 不可混刷。首次全新烧写和制卡前，请单独备份素材、存档、应用和设置。
- 源码目录用于在线阅读。需要第三方依赖、字库或预编译组件时，请下载对应源码包。各版本的构建范围和外部依赖见子目录。

## 项目来源

RTOS 部分基于 [ArkEpass-RTOS](https://github.com/Rafael-Ikaros/ArkEpass-RTOS) 继续开发，潮间带刷写器沿用上游部分代码和五款插件，USB 副屏经适配后重新编译，哔哩哔哩使用潮间带版 1.3 和自有网络桥。Linux 播放器基于原版 a2.1。各组件、素材及第三方工具保留原有权利与许可，详见各自目录和压缩包。请勿在公开问题中上传账号会话、个人闪存或私钥。

