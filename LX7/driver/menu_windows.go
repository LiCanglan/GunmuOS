package main

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"sync/atomic"
	"syscall"
	"unsafe"
)

var refreshEncoder atomic.Uint64
var rates = []int{500, 1000, 1500, 2000, 2500, 3000, 3500, 4000, 5000, 6000, 8000, 10000, 12000}
var speeds = []int{15, 20, 24, 25, 30, 40, 50, 60}

func menuProc(name string, args ...uintptr) uintptr {
	v, _, _ := modUser32.NewProc(name).Call(args...)
	return v
}
func menuLine(handle, flags, id uintptr, title string) {
	p, _ := syscall.UTF16PtrFromString(title)
	modUser32.NewProc("AppendMenuW").Call(handle, flags, id, uintptr(unsafe.Pointer(p)))
}
func menu(hwnd uintptr) {
	p := readPrefs()
	root := menuProc("CreatePopupMenu")
	if root == 0 {
		return
	}
	defer menuProc("DestroyMenu", root)
	menuLine(root, 1, 0, status.Load().(string))
	menuLine(root, 0x800, 0, "")
	sub := func(name string, val int, list []int, base int) {
		m := menuProc("CreatePopupMenu")
		for i, n := range list {
			var flags uintptr
			if n == val {
				flags = 8
			}
			menuLine(m, flags, uintptr(i+base), fmt.Sprint(n))
		}
		menuLine(root, 16, m, fmt.Sprintf("%s    %d", name, val))
	}
	sub("目标码率 (kbps)", p.Kbps, rates, 100)
	sub("目标帧率 (FPS)", p.FPS, speeds, 200)
	menuLine(root, 0, 1, "显示来源与分辨率…")
	menuLine(root, 0x800, 0, "")
	menuLine(root, 0, 2, "退出潮间带网络")
	var pt [2]int32
	modUser32.NewProc("GetCursorPos").Call(uintptr(unsafe.Pointer(&pt)))
	menuProc("SetForegroundWindow", hwnd)
	choice := int(menuProc("TrackPopupMenu", root, 0x102, uintptr(pt[0]), uintptr(pt[1]), 0, hwnd, 0))
	menuProc("PostMessageW", hwnd, 0, 0, 0)
	switch {
	case choice == 1:
		go settings()
		return
	case choice == 2:
		menuProc("PostQuitMessage", 0)
		return
	case choice >= 100 && choice < 100+len(rates):
		p.Kbps = rates[choice-100]
	case choice >= 200 && choice < 200+len(speeds):
		p.FPS = speeds[choice-200]
	default:
		return
	}
	b, _ := json.Marshal(p)
	if e := os.WriteFile(filepath.Join(exeDir(), "cast.json"), b, 0600); e != nil {
		ask(e.Error(), 16)
		return
	}
	refreshEncoder.Add(1)
}
