# 潮间带 7 LX7P / P9P · 潮间带刷写器及潮间带网络 GN2

## 固件

请将 [GN2 完整源码包](https://github.com/LiCanglan/INTERTIDAL/releases/download/gn2-cast-1.1.1/Gunmu-GN2-Source.tar.gz) 解压到 Linux 文件系统，安装 CMake、Ninja、Python 3、gcc-arm-none-eabi、newlib 和原工程使用的 Python 工具依赖。以下命令均从解压根目录开始。仓库中的 LX7/desktop、LX7/driver 和 LX7/cast 分别对应压缩包根目录下的 desktop、driver 和 cast。构建 1.4.1 时，先解压[增量源码包](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-2/IntertidalNet-1.4.1-Source.zip)。把其中 fw-src/system、fw-src/cast 和 desktop 合并覆盖到同名目录，并将 fw-src/p9/port/usb_epm_responder.c 同步到 p9-overlay/port/usb_epm_responder.c。两个脚本从 system 生成其他目标。运行下列任一命令，屏幕可选 HSD、WANG 或 BOE。每条命令同时编译板载和 TF 目标。两个脚本共用 gm-net，请依次运行。

```sh
bash build-lx7.sh HSD
bash build-p9.sh HSD
python3 verify_gn2.py build-system-HSD/epass-rtos.elf
python3 verify_gn2.py build-p9-HSD/epass-rtos.elf
```

system 是共用源树和 LX7P 板载配置。tf-overlay 覆盖 LX7P 的 TF 启动文件。p9-overlay 只编译 RTOS 路径，去掉 Linux 跳转与主板校准入口。构建目录分别为 build-system、build-tf-system、build-p9 和 build-p9-tf 加上屏幕后缀。NAND 使用对应 images 下的 epass-universal.epu。默认构建的 TF 空白数据区与发行镜像不同，发行版使用原 LX7 / P9 对应屏幕的 512 MiB FAT32 数据分区，替换分区前的 SPL、EPFW 和 Bootloader。成品请使用对应发行包，切勿把 TF 构建用于内置盘。

linux 下保留原版 LX3 兼容组件，重新制作需要外部根文件系统、内核、设备树和交叉工具链。gmlx3/linux.gmx 用于板载，gmtf3/linux.gmx 发布时须改名为 linux-tf.gmx。潮间带哔哩哔哩应用与网络桥源码见 INTERTIDAL 的 bili-1.3 发行版。

## Windows 端

在 desktop 目录下使用 Go 1.22 或兼容工具链，首次构建需下载 go.sum 中的模块。依次执行以下命令，分别把结果放到对应发行包内，命名为 IntertidalFlash.exe。运行需要 WebView2。

```sh
export GOOS=windows GOARCH=amd64 CGO_ENABLED=0
go build -trimpath -ldflags="-s -w -H=windowsgui" -o LX7P.exe .
go build -tags p9 -trimpath -ldflags="-s -w -H=windowsgui" -o P9P.exe .
go test -c -o test-lx.exe .
go test -c -tags p9 -o test-p9.exe .
```

在 Windows 将 TEST_ROOT 设为对应解压后的刷写包根目录，运行测试程序加参数 `-test.run "TestGunmu|TestLoadAppCatalogEmbedded|TestBuildRamFlashJob|TestEPMFrameAndKVCodec"`。不需要连接设备。不要在未备份的机器上启用上游 Live 测试。

## 上游与适配范围

- 上游 [ArkEpass-RTOS v1.1.0](https://github.com/Rafael-Ikaros/ArkEpass-RTOS/releases/tag/v1.1.0)，基于提交 b474914f6acc8851cd4882ad9e0631acdaa3abff。复用其部分桌面模块、RFJ1、EPM、加载器及五个预编译插件，USB 副屏基于上游源码重编。随包 xfel、libusb、Zadig 来自该版刷写工具。各依赖和素材保留原作者权利及许可。
- 运行库仅接受本版打包的六个原生插件。更新原生插件时应重新生成符号表、核对 ABI 并更新 gm_plugins.inc 中的包大小和摘要。verify_gn2.py 检查实际固件 ELF 符号、插件摘要、重定位与残缺包拒绝，不执行 ARM 指令。
- 第七款为潮间带版 GunmuBili 1.3，使用原 GMA 1.1 安装目录。上游同名原生应用不随包发布。拓竹副屏使用 GN2 限定目标隧道。
- LX7P HSD 64 MiB 已通过机内 OTA 和 USB 副屏投屏真机联调。先备份，再在对应屏幕的 TF 卡上试用。


## 应用开发

[SDK 1.1](SDK/README.md) 可独立构建 GMA 应用。

## INTERTIDAL Net

原 GN2 完整源码包内的 driver 为历史版本。编译 1.4.1 时请改用仓库 LX7/driver 或[潮间带网络独立源码包](Network/README.md)内的 Net 目录。

在 driver 目录下沿用 GOOS=windows、GOARCH=amd64 和 CGO_ENABLED=0，执行以下命令。测试程序在 Windows x64 上运行，无需安装。

```sh
go build -trimpath -ldflags="-s -w -H=windowsgui" -o IntertidalNet-Setup.exe .
go test -c -o test-net.exe .
```

安装器显式确认后为当前用户安装托盘应用并写入登录启动项。底层使用系统 WinUSB。再次运行安装器可更新或卸载。发起投屏时需在本机确认，打印机由板端提供配置，只转发指定端口的原始连接。1.4.1 支持按需启用虚拟屏，不含打印机登录管理和 RTSPS 转换。手机 APK 仍仅支持哔哩哔哩。

在源码根目录运行 python3 verify_transport.py 可在 Linux 上以地址和未定义行为检测器验证板端传输逻辑。verify_gn2.py 需指向编译好的 ELF。新固件通过 EPM DevInfo 的 -GN2 标记识别，保留原有 EPU/TF 版本标记以维持兼容。板端 gmnet.inc 和桌面 driver/plugins.go 复用 EPM 78/79。GN2 使用五个小端 32 位字，依次为魔数、会话号、功能编号、通道代号、剩余空间。电脑应答末字为等待、已连接或关闭，取值 0、1、2。GN1 仅供原有潮间带哔哩哔哩。桌面商店打开设备时持有命名事件 GunmuFlashIO2，空闲的网络程序检测后释放接口。

## USB 副屏 1.1.2

在源码根目录先执行 bash build-lx7.sh HSD，随后执行 python3 cast/build.py。该脚本取 build-system-HSD 的 Ninja 编译参数，重编独立插件并更新 system 中的插件清单。构建产物已随源码放入 desktop/bundled_apps/usb_cast。更改插件后重新编译板端及刷写器，运行 verify_gn2.py 核对符号与摘要。板端保留原 1.1.0 的加载兼容性，商店安装 1.1.2 需要 EPM 设备信息 cast_ver=112。升级固件后需要在商店更新插件，电脑端也应更新安装。

副屏使用 GN2 会话，设备接收线程在超时后丢弃未完成的旧帧，重新分配会话及通道编号。电脑确认后先发 RGB565 画面。板端用 CK 动作 65 回报提交的画面类型，1 是 H.264，2 是 RGB565。Windows 编码器无输出或一段时间未收到硬解显示确认时，自动使用增量 RGB565。

### 横屏边界回归测试

在 Windows x64 的潮间带网络源码目录编译 test-net.exe。安装 FFmpeg、FFprobe 和 Python 3，确保它们可从命令行运行。用 PowerShell 运行以下命令生成并检查六档分辨率的边框测试码流。

~~~powershell
$env:GN_EDGES = '1'
.\test-net.exe -test.run TestEdges -test.v
python check.py
~~~
