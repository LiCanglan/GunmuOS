package main

import (
	"fmt"
	"golang.org/x/sys/windows/registry"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
	"unsafe"
)

var quitting atomic.Bool
var status atomic.Value
var kernel = syscall.NewLazyDLL("kernel32.dll")
var shell = syscall.NewLazyDLL("shell32.dll")

func ask(text string, flags uintptr) uintptr {
	title, _ := syscall.UTF16PtrFromString("潮间带网络  ·  INTERTIDAL Net")
	body, _ := syscall.UTF16PtrFromString(text)
	r, _, _ := modUser32.NewProc("MessageBoxW").Call(0, uintptr(unsafe.Pointer(body)), uintptr(unsafe.Pointer(title)), flags|0x10000)
	return r
}
func confirmCast(desc string) bool {
	return ask(desc+"\n通行证正在请求投屏。允许它查看当前屏幕并使用设备按键切换窗口吗？\n退出投屏后，下次连接将重新询问。", 0x124) == 6
}
func setStatus(s string) { status.Store(s) }
func event(name string) syscall.Handle {
	p, _ := syscall.UTF16PtrFromString("Local\\" + name)
	h, _, _ := kernel.NewProc("OpenEventW").Call(0x100000, 0, uintptr(unsafe.Pointer(p)))
	return syscall.Handle(h)
}
func waiting(name string) bool {
	h := event(name)
	if h == 0 {
		return false
	}
	syscall.CloseHandle(h)
	return true
}
func flashWaiting() bool { return waiting("GunmuFlashIO2") }
func create(name string) (syscall.Handle, bool) {
	p, _ := syscall.UTF16PtrFromString("Local\\" + name)
	h, _, e := kernel.NewProc("CreateEventW").Call(0, 1, 1, uintptr(unsafe.Pointer(p)))
	return syscall.Handle(h), e == syscall.ERROR_ALREADY_EXISTS
}
func start(path string) error {
	c := exec.Command(path, "--background")
	c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	return c.Start()
}
func install() error {
	self, e := os.Executable()
	if e != nil {
		return e
	}
	home, e := os.UserCacheDir()
	if e != nil {
		return e
	}
	legacy := filepath.Join(home, "GunmuOS", "Network", "GunmuNet.exe")
	dest := filepath.Join(home, "INTERTIDAL", "Network", "IntertidalNet.exe")
	if strings.EqualFold(self, dest) {
		if waiting("GunmuNetRunning2") {
			h, _ := create("GunmuOpenSettings14")
			if h != 0 {
				time.Sleep(850 * time.Millisecond)
				syscall.CloseHandle(h)
			}
			return nil
		}
		return start(dest)
	}
	_, e = os.Stat(dest)
	remove := false
	if e == nil {
		answer := ask("潮间带网络已安装。\n\n是　更新并启动\n否　卸载潮间带网络并移除登录自启\n取消　不做更改", 0x23)
		if answer != 6 && answer != 7 {
			return nil
		}
		remove = answer == 7
	} else if ask("安装潮间带网络到当前用户，并在登录时自动启动？\n\n使用 Windows 自带的 WinUSB，连接通行证后按应用请求传输数据。投屏需要单独确认。再次运行安装程序可卸载。", 0x24) != 6 {
		return nil
	}
	if waiting("GunmuNetRunning2") {
		h, _ := create("GunmuNetStop2")
		for i := 0; i < 60 && waiting("GunmuNetRunning2"); i++ {
			time.Sleep(100 * time.Millisecond)
		}
		if h != 0 {
			syscall.CloseHandle(h)
		}
		if waiting("GunmuNetRunning2") {
			return fmt.Errorf("请先从系统托盘退出潮间带网络")
		}
		time.Sleep(250 * time.Millisecond)
	}
	k, _, e := registry.CreateKey(registry.CURRENT_USER, "Software\\Microsoft\\Windows\\CurrentVersion\\Run", registry.SET_VALUE|registry.QUERY_VALUE)
	if e != nil {
		return e
	}
	defer k.Close()
	if remove {
		if e = k.DeleteValue("IntertidalNet"); e != nil && e != registry.ErrNotExist {
			return e
		}
		if e = os.Remove(dest); e != nil && !os.IsNotExist(e) {
			return e
		}
		if err := shortcut(dest, true); err != nil {
			ask(err.Error(), 16)
		}
		ask("潮间带网络已卸载。", 0x40)
		return nil
	}
	if e = os.MkdirAll(filepath.Dir(dest), 0700); e != nil {
		return e
	}
	b, e := os.ReadFile(self)
	if e != nil {
		return e
	}
	tmp, e := os.CreateTemp(filepath.Dir(dest), "install-*.tmp")
	if e != nil {
		return e
	}
	defer os.Remove(tmp.Name())
	_, e = tmp.Write(b)
	closeErr := tmp.Close()
	if e != nil {
		return e
	}
	if closeErr != nil {
		return closeErr
	}
	if e = os.Rename(tmp.Name(), dest); e != nil {
		return e
	}
	if e = k.SetStringValue("IntertidalNet", "\""+dest+"\" --background"); e != nil {
		return e
	}
	if prev, _, err := k.GetStringValue("GunmuNet"); err == nil && strings.EqualFold(prev, "\""+legacy+"\" --background") {
		if err = k.DeleteValue("GunmuNet"); err != nil {
			return err
		}
	}
	if ask("在桌面创建潮间带网络快捷方式？已运行时双击可打开设置。", 0x24) == 6 {
		if err := shortcut(dest, false); err != nil {
			ask(err.Error(), 16)
		}
	}
	if e = start(dest); e != nil {
		return e
	}
	ask("已安装潮间带网络。左键点击托盘图标设置副屏，右键调整帧率和码率。", 0x40)
	return nil
}

type icon struct {
	size                uint32
	window              uintptr
	id, flags, callback uint32
	handle              uintptr
	tip                 [128]uint16
	rest                [680]byte
}

func tray() {
	runtime.LockOSThread()
	var i icon
	notify := func(cmd uintptr) bool {
		copy(i.tip[:], syscall.StringToUTF16("潮间带网络 · "+status.Load().(string)))
		ok, _, _ := shell.NewProc("Shell_NotifyIconW").Call(cmd, uintptr(unsafe.Pointer(&i)))
		return ok != 0
	}
	last := ""
	taskbarName, _ := syscall.UTF16PtrFromString("TaskbarCreated")
	taskbar, _, _ := modUser32.NewProc("RegisterWindowMessageW").Call(uintptr(unsafe.Pointer(taskbarName)))
	registered, opening := false, false
	var nextCheck time.Time
	user := func(n string, a ...uintptr) uintptr { r, _, _ := modUser32.NewProc(n).Call(a...); return r }
	cls, _ := syscall.UTF16PtrFromString("STATIC")
	hwnd, _, _ := modUser32.NewProc("CreateWindowExW").Call(0, uintptr(unsafe.Pointer(cls)), 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
	if hwnd == 0 {
		return
	}
	old := uintptr(0)
	cb := syscall.NewCallback(func(w, msg, wp, lp uintptr) uintptr {
		if taskbar != 0 && msg == taskbar {
			registered = notify(0) || notify(1)
			return 0
		}
		switch msg {
		case 0x8001:
			if lp == 0x202 {
				go settings()
				return 0
			}
			if lp == 0x205 {
				menu(hwnd)
			}
			return 0
		case 0x113:
			if waiting("GunmuNetStop2") {
				user("PostQuitMessage", 0)
				return 0
			}
			if show := waiting("GunmuOpenSettings14"); show != opening {
				opening = show
				if show {
					go settings()
					registered = notify(1) || notify(0)
				}
			}
			if s := status.Load().(string); !registered || last != s || time.Now().After(nextCheck) {
				last = s
				nextCheck = time.Now().Add(15 * time.Second)
				registered = notify(1) || notify(0)
			}
			return 0
		}
		return user("CallWindowProcW", old, w, msg, wp, lp)
	})
	old = user("SetWindowLongPtrW", hwnd, ^uintptr(3), cb)
	if old == 0 {
		return
	}
	i.size = uint32(unsafe.Sizeof(i))
	i.window = hwnd
	i.id = 1
	i.flags = 7
	i.callback = 0x8001
	i.handle = user("LoadIconW", 0, 32516)
	registered = notify(0)
	defer notify(2)
	user("SetTimer", hwnd, 1, 500, 0)
	var msg [64]byte
	get := modUser32.NewProc("GetMessageW")
	translate := modUser32.NewProc("TranslateMessage")
	dispatch := modUser32.NewProc("DispatchMessageW")
	for {
		r, _, _ := get.Call(uintptr(unsafe.Pointer(&msg)), 0, 0, 0)
		if int32(r) <= 0 {
			break
		}
		translate.Call(uintptr(unsafe.Pointer(&msg)))
		dispatch.Call(uintptr(unsafe.Pointer(&msg)))
	}
}
func main() {
	modUser32.NewProc("SetProcessDpiAwarenessContext").Call(^uintptr(3))
	if len(os.Args) < 2 || os.Args[1] != "--background" {
		if e := install(); e != nil {
			ask(e.Error(), 16)
		}
		return
	}
	lock, other := create("GunmuNetRunning2")
	if lock == 0 || other {
		return
	}
	defer syscall.CloseHandle(lock)
	setStatus("等待通行证")
	if err := switchScreen(false); err != nil {
		setStatus(err.Error())
	}
	defer switchScreen(false)
	go func() {
		for !quitting.Load() {
			if browserAttached() {
				setStatus("浏览器模式 · USB 已让出")
				time.Sleep(850 * time.Millisecond)
				continue
			}
			_ = connect()
			setStatus("等待通行证 · 请在设备端打开联网应用")
			time.Sleep(850 * time.Millisecond)
		}
	}()
	tray()
	quitting.Store(true)
}
