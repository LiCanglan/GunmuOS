# 潮间带 7 · LX7P GN2

[下载潮间带 完整包](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-2/INTERTIDAL-7-LX7P-Release.zip) · [SHA-256](../INTERTIDAL-SHA256SUMS.txt)

潮间带 · INTERTIDAL 机内名称更新版，已通过离线检查，尚未真机刷测。请先备份。LX7P 采用 GN2 浏览器自动切换版，不含 C3。P9P 为纯 RTOS。两者均包含 HSD、WANG、BOE 的板载和 TF 版本。Eco 采用原版刷写方式，会清空 NAND。旧镜像标识、配置路径和历史附件文件名保留，以兼容升级和下载。

## 历史版本与资料

[LX7P C3 Fast 预览版](C3Fast/README.md) · [下载三屏完整包](https://github.com/LiCanglan/INTERTIDAL/releases/download/lx7p-c3-fast-1.1/GunmuOS-7-LX7P-C3-Fast-1.1-Release.zip)

保留 Linux 应用兼容层，可从应用商店一键导入子系统。 适用于嘉立创 0.3.1、360 × 640、128 MiB W25N01GV，F1C100S 和 F1C200S 共用一个包。

嘉立创 0.3.1、LX7P、瀚彩 HSD、64 MiB 内存机型已完成板载 OTA 和持续桌面投屏实测。P9P、其他屏幕与 TF 构建通过离线检查。

| 下载 | 大小 |
|---|---:|
| [完整包，含潮间带刷写器、板载固件、TF 镜像及潮间带网络](https://github.com/LiCanglan/INTERTIDAL/releases/download/gunmunet-1.4.1/GunmuOS-7-LX7P-GN2-Net1.4.1-Release.zip) | 55.24 MiB |
| [瀚彩 HSD 板载 OTA](https://github.com/LiCanglan/INTERTIDAL/releases/download/gunmunet-1.4.1/GunmuOS-7-LX7P-GN2-HSD.zip) | 4.62 MiB |
| [老王 WANG 板载 OTA](https://github.com/LiCanglan/INTERTIDAL/releases/download/gunmunet-1.4.1/GunmuOS-7-LX7P-GN2-WANG.zip) | 4.62 MiB |
| [京东方 BOE 板载 OTA](https://github.com/LiCanglan/INTERTIDAL/releases/download/gunmunet-1.4.1/GunmuOS-7-LX7P-GN2-BOE.zip) | 4.62 MiB |
| [潮间带网络 Windows x64](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-2/IntertidalNet-1.4.1-Windows-x64.zip) | 2.46 MiB |
| [两套固件、刷写器及旧版网络源码](https://github.com/LiCanglan/INTERTIDAL/releases/download/gn2-cast-1.1.1/Gunmu-GN2-Source.tar.gz) | 218.79 MiB |

[校验清单](SHA256SUMS.txt) · [构建说明和上游来源](../BUILD.md) · [刷写器](../LX7/desktop) · [潮间带网络](../LX7/driver) · [副屏源码](../LX7/cast)

完整包已包含[潮间带网络 1.4.1](../Network/README.md) 和可选虚拟显示驱动。仅修复旧插件 1.1.1 的硬解可单独更新电脑端。启用垂直同步需更新固件和插件。[网络、刷写器与板端更新源码](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-2/IntertidalNet-1.4.1-Source.zip) · [应用开发标准](../SDK/README.md)

## 安装与升级

1. 先备份素材、应用和存档。完整解压，在 Windows x64 运行 IntertidalFlash.exe。板载和 TF 分别选择实际屏幕，默认瀚彩 HSD。刷写器使用 WebView2。
2. 同系列且板载分区兼容时，可将对应屏幕 OTA 中的 EPU 放进内置盘 update 目录，从「应用 → 系统维护」更新。OTA 不能代替首次安装。TF 版请用完整包制卡。
3. FEL 模式下只连接一台待刷设备。全新烧录、批量预配置会清空板载盘，制卡会覆盖目标卡。「保留素材升级」仅适用于兼容分区。RAM 模式显示任务已发送后仍需供电，以设备完成校验并启动为准。

## 一键导入 Linux 子系统

升级到 LX7P 后进入设备管理 WebUSB。关闭其他占用该设备的网页和网络桥，在「应用商店」选择板载或 TF，点「一键导入 Linux 子系统」。工具会选择 linux.gmx 或 linux-tf.gmx。至少预留 4 MiB。相同文件跳过写入。版本不同时先临时上传并回读，再把旧文件保留为 .bak。已有同名备份时需先移走。随包 TF 镜像已保留 Linux 组件。

## USB 副屏投屏 1.1.2

1. 更新对应的 GN2 固件。旧版 GN2 与新版的系统版本号可能相同。
2. 打开新包里的 `IntertidalFlash.exe`，将通行证 USB 模式设为设备管理 WebUSB，在应用商店选择应用所在的板载盘或 TF 卡，安装「USB 副屏投屏」1.1.2。旧用户也需要更新插件。
3. 在 Windows x64 上运行 `IntertidalNet-Setup.exe`，按提示安装或更新。程序使用系统 WinUSB，经确认后为当前用户设置登录自启，再次运行安装程序可卸载。安装程序未签名。
4. 关闭占用设备的网页和旧版网络桥，打开通行证上的「USB 副屏投屏」，用数据线连接电脑，在电脑确认后等待画面自动出现。按 4 退出投屏。

## 其他应用

[潮间带哔哩哔哩 1.3](../Bili/README.md) 支持直接播放和下载。电脑性能监控和拓竹副屏也通过潮间带网络连接。拓竹沿用设备配置，支持 MQTT 与私网 6000 端口，不含 322 端口视频转换。视频、图片和电子书可离线使用。卸载应用会删除相应目录中的数据。

[返回系统目录](../README.md)
