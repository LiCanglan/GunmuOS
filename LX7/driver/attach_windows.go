package main

import (
	"encoding/json"
	"fmt"
	"golang.org/x/sys/windows/registry"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"unsafe"
)

type screenMode struct {
	Name                   [32]uint16
	Spec, Ver, Size, Extra uint16
	Fields                 uint32
	X, Y                   int32
	Rotate, Fixed          uint32
	Padding                [76]byte
	Bpp, W, H, Flags, Hz   uint32
	Tail                   [32]byte
}

var displayLock sync.Mutex

func ownID() string {
	b, e := os.ReadFile("C:\\VirtualDisplayDriver\\Gunmu.id")
	if e != nil {
		return ""
	}
	id := strings.ToUpper(strings.TrimSpace(strings.Split(string(b), "\n")[0]))
	const prefix = "ROOT\\DISPLAY\\"
	if !strings.HasPrefix(id, prefix) || len(id) != len(prefix)+4 {
		return ""
	}
	key, e := registry.OpenKey(registry.LOCAL_MACHINE, "SYSTEM\\CurrentControlSet\\Enum\\"+id, registry.QUERY_VALUE)
	if e != nil {
		return ""
	}
	defer key.Close()
	ids, _, _ := key.GetStringsValue("HardwareID")
	for _, v := range ids {
		if strings.EqualFold(v, "Root\\MttVDD") {
			return id
		}
	}
	return ""
}
func queryMode(name string, num uint32) (screenMode, bool) {
	var m screenMode
	m.Size = uint16(unsafe.Sizeof(m))
	key, _ := syscall.UTF16PtrFromString(name)
	ok, _, _ := modUser32.NewProc("EnumDisplaySettingsExW").Call(uintptr(unsafe.Pointer(key)), uintptr(num), uintptr(unsafe.Pointer(&m)), 0)
	return m, ok != 0
}
func findScreen() (d displayInfo, edge int32, ok bool) {
	id := ownID()
	if id == "" {
		return
	}
	for i := 0; i < 128; i++ {
		var v displayInfo
		v.Size = uint32(unsafe.Sizeof(v))
		r, _, _ := modUser32.NewProc("EnumDisplayDevicesW").Call(0, uintptr(i), uintptr(unsafe.Pointer(&v)), 0)
		if r == 0 {
			break
		}
		if belongs(v, id) {
			d = v
			ok = true
			continue
		}
		if v.Flags&1 != 0 {
			if m, yes := queryMode(syscall.UTF16ToString(v.Name[:]), ^uint32(0)); yes && m.X+int32(m.W) > edge {
				edge = m.X + int32(m.W)
			}
		}
	}
	return
}
func applyMode(name string, m screenMode) error {
	key, _ := syscall.UTF16PtrFromString(name)
	m.Size = uint16(unsafe.Sizeof(m))
	m.Extra = 0
	r, _, _ := modUser32.NewProc("ChangeDisplaySettingsExW").Call(uintptr(unsafe.Pointer(key)), uintptr(unsafe.Pointer(&m)), 0, 1, 0)
	if int32(r) != 0 {
		return fmt.Errorf("Windows 显示变更失败 %d", int32(r))
	}
	return nil
}
func switchScreen(on bool) error {
	displayLock.Lock()
	defer displayLock.Unlock()
	d, edge, ok := findScreen()
	if !ok {
		if !on {
			return nil
		}
		return fmt.Errorf("未安装潮间带虚拟屏")
	}
	name := syscall.UTF16ToString(d.Name[:])
	if (d.Flags&1 != 0) == on {
		return nil
	}
	if d.Flags&4 != 0 || edge <= 0 {
		return fmt.Errorf("保留主显示器")
	}
	path := filepath.Join(exeDir(), "layout.json")
	const pos = 0x20 | 0x80000 | 0x100000
	if !on {
		m, valid := queryMode(name, ^uint32(0))
		if !valid || m.W == 0 {
			return fmt.Errorf("无法读取布局")
		}
		b, _ := json.Marshal(m)
		if err := os.WriteFile(path, b, 0600); err != nil {
			return err
		}
		return applyMode(name, screenMode{Fields: pos})
	}
	var m screenMode
	b, _ := os.ReadFile(path)
	if json.Unmarshal(b, &m) != nil || m.W == 0 || m.H == 0 || m.W > 4096 || m.H > 4096 {
		m = screenMode{X: edge, W: 640, H: 360}
	}
	mode := screenMode{Fields: pos | 0x400000 | 0x80, X: m.X, Y: m.Y, W: m.W, H: m.H, Rotate: m.Rotate, Hz: 60}
	if err := applyMode(name, mode); err == nil {
		return nil
	}
	return attachPath(name, mode)
}

func belongs(v displayInfo, id string) bool {
	if id == "" {
		return false
	}
	if strings.EqualFold(syscall.UTF16ToString(v.ID[:]), id) {
		return true
	}
	if syscall.UTF16ToString(v.Desc[:]) != "Virtual Display Driver" {
		return false
	}
	key, e := registry.OpenKey(registry.LOCAL_MACHINE, "SYSTEM\\CurrentControlSet\\Enum\\"+id+"\\Device Parameters", registry.QUERY_VALUE)
	if e != nil {
		return false
	}
	defer key.Close()
	guid, _, e := key.GetStringValue("VideoID")
	return e == nil && len(guid) > 30 && strings.Contains(strings.ToUpper(syscall.UTF16ToString(v.Key[:])), strings.ToUpper(guid))
}
