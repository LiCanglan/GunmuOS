# 潮间带网络 1.4.1 · Windows x64

[独立安装包](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-1/IntertidalNet-1.4.1-Windows-x64.zip) · [源码包](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-1/IntertidalNet-1.4.1-Source.zip) · [校验清单](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-1/INTERTIDAL-SHA256SUMS.txt) · [程序源码](../LX7/driver)

支持 LX7P 和 P9P GN2 的 USB 副屏、电脑性能监控、拓竹副屏与潮间带哔哩哔哩网络桥。无需安装刷写器。独立源码包在 Net 目录按 [Go 构建说明](../BUILD.md) 编译。可选显示驱动的签名二进制在 Windows 安装包内。

横屏投屏时，自动方向模式由电脑先旋转再编码，保留 Windows 桌面上沿。手动方向仍由通行证处理。已安装 1.4 的用户只需更新电脑端。

支持 LX7P / P9P GN2。旧插件 1.1.1 可单独更新电脑端以兼容硬解。使用垂直同步须升级对应系统固件并在新版刷写器的应用商店更新 USB 副屏投屏至 1.1.2。按 3 切换投屏状态栏，按 4 退出。
安装或更新时可选择创建桌面快捷方式。双击快捷方式启动后台，后台已运行时打开显示设置。托盘图标可能在 Windows 的隐藏图标区内。支持任务栏重建时自动恢复。
本次升级保留原码率和帧率。目标码率控制平均发送速度，允许短时突发。画面复杂且码率较低时会降低帧率。

1. 退出通行证投屏，完整解压后运行 IntertidalNet-Setup.exe。已有潮间带网络时选“是”更新。“否”会卸载原后台。
2. 首次使用独立桌面时，右键 DisplayDriver.ps1 选择“使用 PowerShell 运行”，按提示确认管理员权限。安装可能短暂闪屏。安装后重新启动潮间带网络。已有其他 MttVDD 的电脑请先核对驱动归属。后台只管理本工具用 Gunmu.id 登记的虚拟屏，请保留实体屏为主屏。
3. 通行证打开 USB 副屏投屏并用数据线连接。自动或扩展模式下，识别副屏请求后才启用扩展桌面。核对来源后在电脑上确认授权。拒绝、退出投屏、拔线或正常退出后台时收回桌面，驱动继续保留。选择主屏镜像时无需扩展桌面。
4. 连接后在 Windows 设置 → 系统 → 屏幕调整位置、分辨率和方向。使用 Win + Shift + 方向键移动窗口。后台保存断开前的布局，重连时请求 60 Hz。实际档位由系统和驱动决定。
5. 右键托盘图标即可调整目标帧率和码率，设置自动保存。左键或“显示来源与分辨率”可调整其他参数，修改来源后请重新进入投屏。新配置默认 60 FPS、3500 kbps。
6. H.264 没有收到设备出画确认时自动切换到 RGB565 增量传输。可勾选“仅用 RGB565 兼容模式”直接使用。分辨率选项用于 H.264，RGB565 按原生尺寸传输变化区域，目标码率用于控制平均发送节奏。大面积运动时实际帧率可能降低。
7. 如需移除虚拟屏，在解压目录的 Windows PowerShell 运行 .\DisplayDriver.ps1 -Action Remove 。此操作保留驱动缓存和配置。

潮间带网络安装器和脚本未签名。虚拟显示驱动使用 VirtualDrivers 的 MttVDD 25.7.23（Beta），安装前请核对哈希和目录签名。
https://github.com/VirtualDrivers/Virtual-Display-Driver/releases/tag/25.7.23
USB 通信、屏幕采集和投屏部分基于 ArkEpass-RTOS 适配。各组件按原作者许可使用。
