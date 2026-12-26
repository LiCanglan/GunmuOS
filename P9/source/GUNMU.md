# 临海 OS 7 P9 独立移植

目标为嘉立创 0.3.1，老王 WANG、瀚彩 HSD 或京东方 BOE 的 360×640 屏，F1C100S 和 F1C200S。板载迁移包只认 128 MiB 的 W25N01GV。

本工程从 Rafael-Ikaros/ArkEpass-RTOS v1.0.1 的 9c98b543b11313afb3b93773f07b4eb0311b650f 开始，集成临海 OS 实机渲染、字体图集、主题和功能。第三方依赖已经随源码放入 third_party，固定版本见 validation/deps.json。README.md 和 CHANGELOG.md 是上游资料，功能和刷写说明以本文件、validation 中的三份说明和本次包内说明为准。本次烧录使用 基于上游修改编译的 ArkEPass-Flasher.exe。请以包内 README.txt 为准。请保留所有原作者和依赖声明，发布前自行核对授权范围。

## 构建

在 Linux 或 WSL Ubuntu 24.04 的 Linux 文件系统中解压。准备 gcc-arm-none-eabi、binutils-arm-none-eabi、libnewlib-arm-none-eabi、build-essential、cmake、ninja-build、python3、python3-pil 和 libdrm-dev。执行 bash build_gunmu.sh。ARM 离线用例额外使用 Python unicorn 2.1 和 Pillow。主机构建产物在 host，板载默认瀚彩版在 arm/images，老王和京东方的预设在 wang/images 和 boe/images，TF 隔离版在 tf/images、tfwang/images 和 tfboe/images。板载与 TF 镜像编译选项不同，严禁混刷。请保留 arm 和 tf 为工程根目录的直接子目录，汇编以该结构引用 gm/art.bin。构建脚本不会调用刷写程序。

## 实现位置

- spl/spl_main.c 和 spl/spl_dram.c 负责启动、DDR 探测、加载及校验。主程序从 0x80008000 执行。启动器传递带校验的内存配置，arch/arm926/mmu.c、syscalls.c 和 bsp/suniv/bsp_dma_pool.c 应用相同边界。低 22 或 48 MiB 还包含代码、静态数据和栈，余下的连续 10 或 16 MiB 留给 DMA。恢复程序使用单独的 32 MiB 安全布局。
- bsp/suniv/bsp_cedrus.c、bsp_disp.c、port/mediaplayer_rtos.c 负责硬解、显示和视频校准。省电模式按时间限制送显，参考帧仍须解码。15 Hz 目标不等同于硬解耗电减半。
- port/bootctrl.c、port/ota_updater.c、bootloader/bl_main.c 管理两份启动记录、回读、试启动、恢复。正常 OTA 写入另一槽，最多试启动 3 次。试启动使用 16 秒看门狗，在存储、媒体及界面各阶段刷新，进入 UI 后最少观察 5 秒。要求板载文件系统已挂载、面板初始化成功、事件循环在运行。使用非回退干员时还要求至少 4 帧提交到显示队列。损坏素材可能阻止确认。CRC 不提供来源认证，写入前请核对可信来源和发布哈希。
- gm/panel.c 和 gm/art.bin 来自原有临海 OS 实机界面和预生成图集。gm/platform.c 对接按键队列、目录、全局设置、动画与显示层。gm/game_ports.c 接入四款游戏。文件管理、维护和部分应用通过 RTOS 页面衔接。Linux 应用需单独移植。
- gm/power.c 在空闲钩子等待中断，include/gm_policy.h 按空闲采样、用户输入和传输状态调整 CPU 目标。目标频率为 600、480、336 MHz。未改变供电电压。0.3.1 关机熄屏之后需要实体开关断电。
- GM_SD_ONLY 在 SPL 排除板载路径，在共用 SPI-NAND 驱动禁用探测和解除只读，试用版不会升级板载槽。TF 镜像前 12 MiB 保留启动段。挂载不会自动格式化或扩容。手动格式化仍会删除数据分区文件。

## P9 扩列图、状态栏与按键

gm/gallery.c 替代上游扩列图页面。gm/panel.c 用原有 RGB565 缓冲和图集绘制底图和标题。LVGL 负责静图与 GIF。第 1、2 键切图，第 3 键切换全屏，第 4 键逐级退出。内置盘和 TF 卡分别扫描 dispimg 与 app/dispimg，缓存以完整路径区分，收到传输完成事件后重新打开当前内容。validation/gallery_test.py 覆盖静态图片、GIF、同名文件、重复上传和错误恢复。

按键不再触发右上角硬件电池标，旧状态栏也不再创建电池图标。保留侧栏内斜杠、充电提示、低电告警、自动关机策略和串口手动显示诊断。

嘉立创 0.3.1 的 SW6 将 NAND_CLK 拉低，只能关机后按住再上电进入 FEL。运行中禁止按下。运行时第五项操作为直接回播放。在侧栏、文件管理或扩列图按住返回约 600 毫秒触发一次，松开不再发送返回。未保存的亮度、主题或校准会撤销。独立第五个 LRADC 键的板型也可发送该逻辑事件，串口可用 ui key 5 或 ui key home 测试。固件不会复用 NAND 引脚。第三方应用及维护界面保留原有控制。

## P8 网页应用

从网页应用商店安装后，打开「主菜单 → 应用」。系统维护固定在首位，新增应用紧随其后。安装和删除不需要重启。系统会在开机及传输结束后检查内置盘、TF 卡的 app 和 apps 目录，最多收录 32 项。可通过串口 app list 查看安装目录。
“仅限 Linux”表示设备已识别该包，但 RTOS 无法执行它的 Linux 程序或启动脚本。按确认查看提示，返回键取消提示。“打开内置版”表示系统根据应用标识打开对应的临海 OS 内置功能，网页上传的程序保留在磁盘。支持直接启动 MicroPython 脚本（.py 或兼容的 .mpy，最大 256 KiB）。请只运行来源可信的脚本。

port/mpy_app_host.c 优先解析 appconfig.json，同时接受 app.json、main.py 和 main.mpy。入口可用 executable 或 executable.file 指定。清单上限 8 KiB，嵌套最多 16 层。仅声明 360x640 或未指定屏幕限制的应用有机会启动。port/usb_service.c 接收 epassctl app reload_list 后通知 UI 任务，port/ui_host.c 合并事件并在传输结束后刷新。普通拷贝使用 600 ms 静默期。gm/platform.c 按稳定入口保留选中项。validation/web_apps_test.py 使用 ARM 程序处理模拟 USB 数据包及两种扇区大小的内存盘。测试不会连接 USB 设备。

## P7 屏幕与配色

六份固件分别预置三种屏幕的板载和 TF 版本。port/syscfg.c 使用 reserved[9] 记录保存时的镜像品牌。嘉立创 0.3.1 的旧配置迁移或跨品牌更新时使用镜像预设，保留同一品牌下的手动调整。GM-LCD.TXT 的有效临时覆盖优先。滤镜与菜单色表保持原来顺序。瀚彩 HSD 按用户报告将 TCON0_CTL 第 23 位设为 1，作用于合成输出。老王和京东方的该位仍为 1 和 0。三套 SPI 初始化数据和其余时序沿用原版 a2.1。
旧配置换屏或切换到修正后的瀚彩通道顺序时，白平衡补偿回到中性。无效温度记录也使用中性值。在屏幕校准中核对 R、G、B 色块并按确认键切换红蓝通道，切换会立即保存。恢复默认会一并恢复三个视频参数及当前品牌的红蓝通道预设。离线测试只核对寄存器和数字色块，实际液晶屏颜色待实测。

## P6 左侧面板与系统信息

嘉立创 0.3.1 以挂绳孔朝上，左侧从上至下为 SW5、SW4、SW3、SW2、SW6。前四个操作键仍用于上移、下移、确认、返回。SW6 是硬件 FEL。侧栏只显示设备状态，焦点在右侧菜单列表中移动。

gm/platform.c 在面板打开时读取已有计数器。CPU 为相邻两次采样之间的非空闲时间占比，以 FreeRTOS 的空闲任务时间和同源微秒时钟估算，无法单独区分中断开销。MHz 由时钟寄存器换算。FPS 为成功进入视频显示队列的帧数除以采样时长，不表示面板刷新率或 UI 动画帧率。计数器采用无符号差值，统计窗口不足、停顿超过十秒时用两条短横线占位。RAM 使用 include/gm_memory.h 中的公共函数，统计系统保留低地址区、镜像和静态区、Newlib 已分配堆以及 DMA 池已用字节，分母取自启动时识别的 32 或 64 MiB。应用内部已申请但暂时闲置的缓存仍算占用。设备信息与侧栏采用相同口径。

普通模式每秒更新，省电模式每两秒更新。面板关闭时无需统计，重新展开后建立新的采样窗口。gm/panel.c 的 gm_metrics 在首次绘制和全页切换时画出全部栏目。其余时间只对改变的数字和条形图进行局部更新。无需额外线程和图像缓冲。校准页宽 200 像素，其余面板宽 288 像素。滑入和收起通过 RGB565 源地址与可见宽度裁切，行距为 720 字节。深色主题图层不透明度为 206/255，浅色为 212/255。文件和扩列图通过 port/next_ui/ui_plane_next.c 裁切 ARGB8888 图层。

port/mediaplayer_rtos.c 在普通模式面板关闭时每秒最多采集一次 10 × 16 色样。gm/frost.h 负责低分辨率模糊，显示控制器负责与实时视频混合。省电模式跳过视频取色和滑动。干员翻页只使用现有 UI 扫描缓冲区的后半段。

validation/board_key_test.py 检查 LRADC、按键消抖、菜单响应和 DEBE 混合参数。validation/glass_test.py 覆盖动画反向、局部重画、连续切换、主题和亮度保存撤销。validation/monitor_test.py 运行实际的 Newlib 分配器与 DMA 代码，注入模拟时钟、空闲计数与视频帧数，检查统计、回绕、局部刷新、暂停与机型信息。执行 validation/ota_compat.py 前需将 P9 图形烧录包解压到 validation/release9/nand。

## P3 视频校准

原有打包字段为有符号 8 位锐度、对比度和色温。保留配置格式。bsp/suniv/bsp_disp.c 在新建视频层时同步三个参数，之后通过原有垂直消隐中断检查调节状态。没有变化时直接返回，帧地址更新中跳过本次，滤波 RAM 不可写时释放请求并重试。亮度的两轴各 32 相四抽头，保持直流和一阶矩。白平衡按 G、R、B 三行缩放整个 CSC 矩阵。偏移量用带符号 Q4，系数用带符号 Q10，保留原来的中性对比度曲线。
validation/color_test.py 在固件中通过按键和显示中断验证用户操作。对比数据据寄存器按定点公式推算，不代表屏幕实拍。color-baseline.txt 是旧版 ARM 运行记录。默认只测试当前版本。

## 可复核的离线验证

validation 目录含测试代码、样例读屏和此次测试记录。smoke.py 用 ARM926 执行实际固件的内存、校验、面板、交互和小游戏代码。硬件、时钟、显示、部分服务、堆分配和素材目录使用模拟输入。spl_test.py 模拟存储和按键，执行 SPL 直到跳往主程序或恢复程序之前，检查装载内容和交接块。panel_test.py 在 32/64 MiB 下运行主程序和恢复程序，逐位比对屏幕 SPI 时序数据和 TCON 配置。validation/a21 是从原版 a2.1 的 zImage、原屏幕设备树和模拟的寄存器获得的对照数据。tools/panel_a21.py 可重新生成屏幕初始化表。GM_DEFAULT_LCD 取 0、1、2，分别对应老王、瀚彩、京东方。图形烧录器不写入屏幕记录，首次开机采用所选 EPU 的默认值。已保存的设置优先于出厂预设，TF 根目录 GM-LCD.TXT 优先级最高。

## 图形烧录工具

本版在 Rafael-Ikaros / ArkEpass-RTOS v1.0.1 图形工具基础上修改。validation/github-toolkit/gui 是发布提交 ad297f0fedec83bb618397f36c02663d1d50291e 的原始文件。validation/flasher 提供实际打包的版本。进入后者目录，使用 Go 1.22 及以上版本运行下列命令。

    GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go build -trimpath -ldflags="-s -w -H windowsgui" -o ArkEPass-Flasher.exe .

板载与 TF 页分别有三种屏幕，默认瀚彩。选择品牌后，主系统和恢复程序的标签均须与该品牌对应。缺包或不符时，清除该页的已加载文件。自选文件按原始加载逻辑处理。xfel、DLL 及驱动文件来自 v1.0.1 原包。板载工具只回读恢复程序和 A 槽，不回读 SPL 与擦除区，也不切换原启动槽。板载 A/B OTA 仍只更新主系统。TF 制卡选择随包的压缩镜像，不会操作板载存储。

解压工具包至 validation/release9/nand、TF 独立包至 validation/release9/tf，再在 validation 下运行 python3 test_gui.py，使用模拟设备验证修改后的文件选择逻辑和写入过程。Windows 图形测试从 validation/flasher 使用 go test -c 构建，测试程序放到解压后的刷写器旁，TEST_ROOT 指向该目录，IMAGES 指向输出目录。运行测试程序并传入 -test.run TestSelectorUI -test.v 即可在离屏位图上绘制，测试过程不会调用 xfel。python3 backup_test.py 检查只读备份脚本。

以上测试无法覆盖 BootROM、真实 DDR 训练、屏幕和视频电路、刷写坏块、供电、USB 枚举和实际速度。优先在备用 TF 卡上确认显示、四键、冷启动、连续切换、退出应用、重启和素材兼容后再评估迁移。
