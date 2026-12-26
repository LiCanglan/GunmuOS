# LX7P C3 Fast

[完整刷写包](https://github.com/LiCanglan/INTERTIDAL/releases/download/lx7p-c3-fast-1.1/GunmuOS-7-LX7P-C3-Fast-1.1-Release.zip)

LX7P ESP32-C3 Fast 预览版，支持 HSD、BOE、WANG 的内置盘和 TF 版。完整解压后运行 GunmuFlash.exe，先备份数据。全新烧录会清空内置盘，TF 制卡会覆盖目标卡。

选择哔哩哔哩第三种网络连接。已刷 TCP2 的 C3 可继续使用，其他版本请按 ESP32-C3 目录内说明升级。C3 的 BIN 仅适用于默认分区且从 app0 启动的 4 MB 板，写入地址为 0x10000。

增加 2 KiB TCP 预读，TLS 握手后启用高速接收，首块最多尝试三次。已通过离线传输和 HTTP 分段测试，未测新版真机吞吐量。

## 源码构建

在本仓库的干净 LX7 目录下执行以下命令。补丁仅应用一次，会修改 system 下的文件。构建依赖沿用 LX7 主工程。

    python3 C3Fast/LX7/apply.py system
    bash C3Fast/test.sh
    bash build-lx7.sh HSD

屏幕参数亦可选 BOE、WANG。C3 端源码位于 GunmuC3Bridge，编译和连接方法见使用说明.txt。

修正经典 FEL 刷写在 82% 全量回读超时的问题。Slot A 按 512 KiB 分段回读，逐段和整体校验。关闭旧版刷写器，完整解压后运行 GunmuFlash.exe。已正常启动 Fast 1 的设备无需重刷。
