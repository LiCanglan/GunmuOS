package main

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

//go:embed settings.ps1
var panel []byte

type preferences struct {
	Mode, Size    string
	FPS, Kbps     int
	Cursor, Tiles bool
}

func readPrefs() preferences {
	p := preferences{"auto", "auto", 60, 3500, true, false}
	data, _ := os.ReadFile(filepath.Join(exeDir(), "cast.json"))
	json.Unmarshal(data, &p)
	if p.Kbps < 500 || p.Kbps > 12000 {
		p.Kbps = 3500
	}
	if p.FPS < 15 || p.FPS > 60 {
		p.FPS = 60
	}
	return p
}
func settings() {
	h, exists := create("GunmuSettings14")
	if h == 0 {
		return
	}
	defer syscall.CloseHandle(h)
	if exists {
		title, _ := syscall.UTF16PtrFromString("潮间带网络 · 显示来源与分辨率")
		if w, _, _ := modUser32.NewProc("FindWindowW").Call(0, uintptr(unsafe.Pointer(title))); w != 0 {
			menuProc("ShowWindow", w, 9)
			menuProc("SetForegroundWindow", w)
		}
		return
	}
	before := readPrefs()
	file := filepath.Join(exeDir(), "settings.ps1")
	if err := os.WriteFile(file, append([]byte{239, 187, 191}, panel...), 0600); err != nil {
		ask(err.Error(), 16)
		return
	}
	cmd := exec.Command(filepath.Join(os.Getenv("SystemRoot"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe"), "-NoProfile", "-STA", "-File", file)
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: 0x08000000}
	if err := cmd.Run(); err == nil {
		if before != readPrefs() {
			refreshEncoder.Add(1)
		}
	} else {
		ask("无法打开投屏设置。请检查 Windows PowerShell 执行策略。", 16)
	}
}

type displayInfo struct {
	Size    uint32
	Name    [32]uint16
	Desc    [128]uint16
	Flags   uint32
	ID, Key [128]uint16
}

func adapter(name string) bool {
	for i := 0; i < 128; i++ {
		var d displayInfo
		d.Size = uint32(unsafe.Sizeof(d))
		r, _, _ := modUser32.NewProc("EnumDisplayDevicesW").Call(0, uintptr(i), uintptr(unsafe.Pointer(&d)), 0)
		if r == 0 {
			return false
		}
		if strings.EqualFold(syscall.UTF16ToString(d.Name[:]), name) {
			return belongs(d, ownID())
		}
	}
	return false
}
func (c *CastService) configure(p preferences) bool {
	idx, pri := -1, -1
	for i, v := range c.sources {
		if v.IsPrimary {
			pri = i
		}
		if v.Virtual {
			idx = i
		}
	}
	if p.Mode == "primary" {
		idx = pri
	}
	if idx < 0 && p.Mode == "extend" {
		return false
	}
	if idx < 0 {
		idx = pri
	}
	if idx < 0 {
		return false
	}
	src := c.sources[idx]
	if src.Virtual {
		c.sources = []CastSource{src}
		idx = 0
	}
	c.cfg.SourceIdx = idx
	c.cfg.TargetFPS = p.FPS
	c.cfg.BitrateK = p.Kbps
	c.cfg.ShowCursor = p.Cursor
	c.cfg.UseH264 = !p.Tiles
	c.cfg.Width, c.cfg.Height = 640, 360
	switch p.Size {
	case "320x180", "480x270", "640x360", "360x640", "270x480", "180x320":
		fmt.Sscanf(p.Size, "%dx%d", &c.cfg.Width, &c.cfg.Height)
	case "auto":
		if src.MonRect.Bottom-src.MonRect.Top > src.MonRect.Right-src.MonRect.Left {
			c.cfg.Width, c.cfg.Height = 360, 640
		}
	}
	c.cfg.Landscape = c.cfg.Width > c.cfg.Height
	return true
}
func (c *CastService) validSource(s CastSource) bool {
	if !s.Virtual {
		return true
	}
	if time.Since(c.checked) < 500*time.Millisecond {
		return true
	}
	c.checked = time.Now()
	var mi monitorInfoWin
	mi.Size = uint32(unsafe.Sizeof(mi))
	ok, _, _ := procGetMonitorInfoW.Call(s.Monitor, uintptr(unsafe.Pointer(&mi)))
	return ok != 0 && mi.Monitor == s.MonRect && syscall.UTF16ToString(mi.Device[:]) == s.Device && adapter(s.Device)
}
func (c *CastService) description() string {
	mode := "镜像"
	if c.sources[c.cfg.SourceIdx].Virtual {
		mode = "扩展屏"
	}
	return fmt.Sprintf("%s %d×%d · %d FPS · %d kbps", mode, c.cfg.Width, c.cfg.Height, c.cfg.TargetFPS, c.cfg.BitrateK)
}
