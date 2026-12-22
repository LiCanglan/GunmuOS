# 滚木 OS 7 LX7P / P9P · 桌面工具箱与插件版

## 固件

请把完整源码压缩包解压到 Linux 文件系统，安装 CMake、Ninja、Python 3、gcc-arm-none-eabi、newlib 和原工程使用的 Python 工具依赖。在本目录中运行下列任一命令，屏幕可选 HSD、WANG 或 BOE。每条命令同时编译板载和 TF 目标。两个脚本共用 gm-net，请依次运行。

```sh
bash build-lx7.sh HSD
bash build-p9.sh HSD
python3 verify_plugins.py build-system-HSD/epass-rtos.elf
python3 verify_plugins.py build-p9-HSD/epass-rtos.elf
```

system 是共用源树和 LX7P 板载配置。tf-overlay 覆盖 LX7P 的 TF 启动文件。p9-overlay 只编译 RTOS 路径，去掉 Linux 跳转与主板校准入口。构建目录分别为 build-system、build-tf-system、build-p9 和 build-p9-tf 加上屏幕后缀。NAND 使用对应 images 下的 epass-universal.epu。默认构建的 TF 空白数据区与发行镜像不同，发行版使用原 LX7 / P9 对应屏幕的 512 MiB FAT32 数据分区，替换分区前的 SPL、EPFW 和 Bootloader。成品请使用对应发行包，切勿把 TF 构建用于内置盘。

linux 下保留原版 LX3 兼容组件，重新制作需要外部根文件系统、内核、设备树和交叉工具链。gmlx3/linux.gmx 用于板载，gmtf3/linux.gmx 发布时须改名为 linux-tf.gmx。滚木哔哩哔哩应用与网络桥源码见 GunmuOS 的 bili-1.3 发行版。

## Windows 端

在 flasher 目录下使用 Go 1.22 或兼容工具链，首次构建需下载 go.sum 中的模块。依次执行以下命令，分别把结果放到对应发行包内，命名为 ArkEPass-Flasher.exe。运行需要 WebView2。

```sh
export GOOS=windows GOARCH=amd64 CGO_ENABLED=0
go build -trimpath -ldflags="-s -w -H=windowsgui" -o LX7P.exe .
go build -tags p9 -trimpath -ldflags="-s -w -H=windowsgui" -o P9P.exe .
go test -c -o test-lx.exe .
go test -c -tags p9 -o test-p9.exe .
```

在 Windows 将 TEST_ROOT 设为对应解压后的工具箱根目录，运行测试程序加参数 `-test.run "TestGunmu|TestLoadAppCatalogEmbedded|TestBuildRamFlashJob|TestEPMFrameAndKVCodec"`。不需要连接设备。不要在未备份的机器上启用上游 Live 测试。

## 上游与适配范围

- 上游 [ArkEpass-RTOS v1.1.0](https://github.com/Rafael-Ikaros/ArkEpass-RTOS/releases/tag/v1.1.0)，基于提交 b474914f6acc8851cd4882ad9e0631acdaa3abff。复用其桌面工具箱、RFJ1、EPM、RNDIS、加载器及六个预编译插件。随包 xfel、libusb、Zadig 来自该版刷写工具。各依赖和素材保留原作者权利及许可。
- 运行库仅接受本版打包的六个原生插件。更新原生插件时应重新生成符号表、核对 ABI 并更新 gm_plugins.inc 中的包大小和摘要。verify_plugins.py 检查实际固件 ELF 符号、插件摘要、重定位与残缺包拒绝，不执行 ARM 指令。
- 第七款为滚木版 GunmuBili 1.3，使用原 GMA 1.1 安装目录。上游同名原生应用不随包发布。拓竹隧道默认关闭。LX7P 和 P9P 都使用滚木网络桥。
- 桌面工具箱和板端尚未完成真机联调。先备份，再在对应屏幕的 TF 卡上试用。
