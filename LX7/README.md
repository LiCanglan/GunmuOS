# 滚木 OS 7 · LX7P

保留 Linux 应用兼容层，可从工具箱一键导入子系统。

真机测试版，适用于嘉立创 0.3.1、360 × 640、128 MiB W25N01GV。F1C100S 和 F1C200S 共用一个包。桌面端已离线检查三屏选择、插件装卸及协议编解码，尚未完成真机联调。

| 下载 | 大小 |
|---|---:|
| [完整发行包，含 Windows 工具箱、板载固件、TF 镜像和双端网络桥](https://github.com/LiCanglan/GunmuOS/releases/download/lx7p-p9p/GunmuOS-7-LX7P-Release.zip) | 71.00 MiB |
| [瀚彩 HSD 屏板载 OTA](https://github.com/LiCanglan/GunmuOS/releases/download/lx7p-p9p/GunmuOS-7-LX7P-HSD.zip) | 4.62 MiB |
| [老王 WANG 屏板载 OTA](https://github.com/LiCanglan/GunmuOS/releases/download/lx7p-p9p/GunmuOS-7-LX7P-WANG.zip) | 4.62 MiB |
| [京东方 BOE 屏板载 OTA](https://github.com/LiCanglan/GunmuOS/releases/download/lx7p-p9p/GunmuOS-7-LX7P-BOE.zip) | 4.62 MiB |
| [两套固件与工具箱的完整构建包](https://github.com/LiCanglan/GunmuOS/releases/download/lx7p-p9p/GunmuOS-LX7P-P9P-Source.tar.gz) | 218.80 MiB |

[下载校验清单](SHA256SUMS.txt) · [构建说明及上游来源](../BUILD.md) · [共用工具箱源码](../LX7/flasher)

## 安装与升级

1. 先备份素材、应用和存档。完整解压，在 Windows x64 运行 ArkEPass-Flasher.exe。板载和 TF 分别选择实际屏幕，默认瀚彩 HSD。工具箱使用 WebView2。
2. 同系列且板载分区兼容时，可将对应屏幕 OTA 中的 EPU 放进内置盘 update 目录，从「应用 → 系统维护」更新。OTA 不能代替首次安装。TF 版请用完整包制卡。
3. FEL 模式下只连接一台待刷设备。全新烧录、批量预配置会清空板载盘，制卡会覆盖目标卡。「保留素材升级」仅适用于兼容分区。RAM 模式显示任务已发送后仍需供电，以设备完成校验并启动为准。

## 一键导入 Linux 子系统

升级到 LX7P 后进入设备管理 WebUSB。关闭其他占用该设备的网页和网络桥，在「应用商店与拓竹」选择板载或 TF，点「一键导入 Linux 子系统」。工具会选择 linux.gmx 或 linux-tf.gmx。至少预留 4 MiB。相同文件跳过写入。版本不同时先临时上传并回读，再把旧文件保留为 .bak。已有同名备份时需先移走。随包 TF 镜像已保留 Linux 组件。

## 应用与插件

将 USB 设为设备管理 WebUSB，在「应用商店与拓竹」中选择板载或 TF，勾选应用并安装。TF 独立启动请选 TF。原生插件限定为本版配套的 USB 投屏、电脑性能监控、拓竹副屏、视频播放器、图片查看器和电子书阅读器。投屏与性能监控走 RNDIS。媒体类插件需有可读素材。

哔哩哔哩使用 [滚木版 1.3](../Bili/README.md)。支持直接播放和下载离线播放。升级仅更新 main.gma 和 appconfig.json。卸载会删除目标盘中的应用目录和其中的个人数据。使用电脑联网时请先完成文件操作，再启动滚木网络桥。

[返回系统目录](../README.md)
