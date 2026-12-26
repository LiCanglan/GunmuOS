# 潮间带 应用开发标准与工具 · SDK 1.1

目标为 LX7P / P9P GN2 的 F1C100S、F1C200S 通行证，屏幕 360 × 640。独立 C 应用优先选 GMA 1.1。需要直接访问 RTOS 硬件服务的系统插件使用 EPAPP，需要维护者重新构建固件。Linux 二进制仅适用于另行配置的 LX7P Linux 环境。

## 编译第一个应用

在 Linux 或 WSL 安装 Python 3.9+、gcc-arm-none-eabi 和 libnewlib-arm-none-eabi。Windows 也可使用 PATH 中的 Arm GNU Toolchain 与 Python 3。脚本只依赖 Python 标准库。在 SDK 目录执行

~~~sh
python3 intertidal.py build example
python3 intertidal.py check dist/apps/HelloIntertidal/main.gma
python3 -m unittest -v
~~~

将 dist/apps/HelloIntertidal 整个目录复制到内置盘或 TF 卡的 apps 下。也可以把 dist/HelloIntertidal.zip 解压到盘根目录。不要把 ZIP 直接放入应用目录。安全断开传输后重新进入应用列表，必要时重启。若启动时显示联网选择，连接运行潮间带网络的电脑并选择电脑网络桥。示例本身不发网络请求。1 减、2 加、3 清零、4 退出。

复制 example 作为新项目，替换 app.json 的 slug、名称、描述、版本和 UUID。可用 python3 -m uuid 生成 UUID（Python 3.12+）。目录内所有 .c 文件一起编译。发布时保留 slug 和 UUID，递增三段式版本。构建器仅封装程序和元数据，额外资源请单独管理。切勿分发 data.bin 或 .session。更新前备份自己的存档。

## GMA 1.1 接口约定

- 目录为 apps/<应用标识>/，标识使用 1 至 31 位英文、数字或下划线，首位英文。appconfig.json 为 UTF-8，name 最多 47 字节，description 最多 159 字节。工具写入 runtime 为 gma，abi 为 1.1，executable 为 main.gma，screens 为 ["360x640"]。示例 app.json 是构建输入。
- 使用 ARM926EJ-S、小端 ARM 状态、软浮点和位置无关代码。入口为 `void entry(const GMA *api)`。检查 major、minor 和 bytes 后使用 api.h 中的函数指针。保留字段 gate 与固件绑定，普通应用不直接调用。无独立进程隔离，只装可信来源的应用。
- 画布原点在左上。box(x,y,w,h,rgb) 与 text(x,y,右边界,UTF8,rgb,加粗) 使用 0xRRGGBB，文字 y 在 16 至 622。完成一帧后 present(0)。等待输入时使用 key(毫秒)，超时返回 0，短按为 1 到 4，约 600 毫秒长按为 5 到 8。保持 4 和 8 可退出。避免空转和重复提交静止画面。
- alloc 与 release 配对，parse 的根对象交给 drop。file(buf,n,write) 在应用目录读取或覆盖 data.bin，单次最大 131072 字节，返回实际字节数或 -1。退出前释放资源，再从入口返回。不得让任务继续执行已被卸载的代码。
- main.gma 的 32 字节头由 8 个小端 uint32 组成，依次为 GMA1、主版本、次版本、镜像长度、内存长度、入口偏移、重定位数、负载 CRC32。负载为镜像和小端偏移表。内存至多 524288 字节，入口在镜像内且四字节对齐。最多 16384 项 R_ARM_RELATIVE。check 检查结构和 CRC，不执行代码，也不保证运行安全。

## EPAPP 系统插件

SDK 内 mk_epapp.py 沿用 ArkEpass-RTOS 打包工具。运行 python3 mk_epapp.py --help 查看选项。使用同版固件 Ninja 编译参数生成 ARM32 ET_REL 对象，关闭 LTO，入口名最多 23 个 ASCII 字节，slug 最多 19 个 ASCII 字节。示例命令

~~~sh
python3 mk_epapp.py --elf demo.o --slug demo --name Demo --desc Demo --version 1.0.0 --entry app_demo_main --icon icon.png --out-dir apps/demo
~~~

输出 app.epapp、manifest.json 和 icon.png。目录名与 manifest.slug 一致。维护者须核对 epapp_symtab.c 导出符号，把包长度和 SHA-256 登记进对应固件的 port/epass_apps/gm_plugins.inc，重新构建和测试。仅复制未登记插件不能运行。参考 [USB 副屏构建脚本](https://github.com/LiCanglan/INTERTIDAL/blob/main/LX7/cast/build.py) 和 [系统构建说明](https://github.com/LiCanglan/INTERTIDAL/blob/main/BUILD.md)。

发布前分别检查冷启动、返回、重复打开、长按、断网、存档升级及 32 MiB 机型内存。注明实际验证的系统、屏幕、依赖及许可。SDK 提供源码和构建脚本，交叉编译器需另装。
