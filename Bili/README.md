# 潮间带哔哩哔哩 1.3 · LX7、LX7P、P9P

GMA 独立应用，支持直接播放、下载到本地和 USB 网络桥。

适用于带 GMA 1.1 的 LX7、LX7P 和 P9P。LX7P 和 P9P 可从新版刷写器的「应用商店与拓竹」安装。用压缩包内两个应用文件更新原 GunmuBili，保留 .session 和 data.bin。请勿公开会话文件。手机 APK 与电脑桥均使用「电脑网络桥 / USB」。原安卓以太网共享仍可选择 ECM 或 RNDIS。

直接播放使用 128 KiB 缓冲。离线视频从主菜单的文件页打开。仅支持当前账号可访问的兼容单段 H.264 MP4。

| 下载 | 大小 |
|---|---:|
| [通行证应用及双端网络桥](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-1/IntertidalBili-1.3-LX7.zip) | 17.47 MiB |
| [Android 网络桥 APK](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-1/IntertidalBridge-1.3.apk) | 0.02 MiB |
| [Windows 网络桥](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-1/IntertidalBridge-Windows.exe) | 17.68 MiB |
| [应用及网络桥源码](https://github.com/LiCanglan/INTERTIDAL/releases/download/intertidal-1/IntertidalBili-1.3-Source.zip) | 0.07 MiB |

[SHA-256 校验清单](SHA256SUMS.txt)

## 开发

[安装、登录与按键](install.md) · [应用](app) · [Windows 中继](windows) · [Android 中继](android)

先解压并构建 LX7 的 HSD 源码，再在 Linux 运行 `python3 app/build.py /路径/LX7`。Windows 使用 Python 3.12 安装 windows/requirements.txt 后，在 windows 目录运行 `python -m PyInstaller --onefile --windowed --name IntertidalBridge relay.py`。安卓构建使用 Windows PowerShell 7、JDK、Python 3.12，Android SDK 平台放在 android/tools/android-35，Build Tools 35 放在 android/tools/android-15。在 android 目录运行 build.ps1，本地生成自己的签名。

[返回系统目录](../README.md)
