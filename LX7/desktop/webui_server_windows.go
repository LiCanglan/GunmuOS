//go:build windows

package main

import (
	"embed"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"

	"os"

	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
	"unsafe"
)

//go:embed webui/*
var webuiFS embed.FS

var (
	modUser32            = syscall.NewLazyDLL("user32.dll")
	modComdlg32          = syscall.NewLazyDLL("comdlg32.dll")
	procGetOpenFileNameW = modComdlg32.NewProc("GetOpenFileNameW")
)

type rect struct {
	Left, Top, Right, Bottom int32
}

type openFileNameW struct {
	LStructSize       uint32
	HwndOwner         uintptr
	HInstance         uintptr
	LpstrFilter       *uint16
	LpstrCustomFilter *uint16
	NMaxCustFilter    uint32
	NFilterIndex      uint32
	LpstrFile         *uint16
	NMaxFile          uint32
	LpstrFileTitle    *uint16
	NMaxFileTitle     uint32
	LpstrInitialDir   *uint16
	LpstrTitle        *uint16
	Flags             uint32
	NFileOffset       uint16
	NFileExtension    uint16
	LpstrDefExt       *uint16
	LCustData         uintptr
	LpfnHook          uintptr
	LpTemplateName    *uint16
	PvReserved        unsafe.Pointer
	DwReserved        uint32
	FlagsEx           uint32
}

func openFileDialog(title, filter string) string {
	filterRunes := strings.ReplaceAll(filter, "|", "\x00") + "\x00\x00"
	filterUTF16 := syscall.StringToUTF16(filterRunes)
	titleUTF16, _ := syscall.UTF16PtrFromString(title)
	fileBuf := make([]uint16, 4096)

	ofn := openFileNameW{
		LStructSize: uint32(unsafe.Sizeof(openFileNameW{})),
		LpstrFilter: &filterUTF16[0],
		LpstrFile:   &fileBuf[0],
		NMaxFile:    uint32(len(fileBuf)),
		LpstrTitle:  titleUTF16,
		Flags:       0x00001000 | 0x00000800 | 0x00000008, // FILEMUSTEXIST | PATHMUSTEXIST | NOCHANGEDIR
	}
	r, _, _ := procGetOpenFileNameW.Call(uintptr(unsafe.Pointer(&ofn)))
	if r == 0 {
		return ""
	}
	return syscall.UTF16ToString(fileBuf)
}

func openURLInDefaultBrowser(rawURL string) {
	verb, _ := syscall.UTF16PtrFromString("open")
	target, _ := syscall.UTF16PtrFromString(rawURL)
	procShellExecuteW.Call(0, uintptr(unsafe.Pointer(verb)), uintptr(unsafe.Pointer(target)), 0, 0, 1)
}

type logEntry struct {
	Seq  int    `json:"seq"`
	Line string `json:"line"`
}

type AppState struct {
	mu sync.Mutex

	busy          bool
	isAdmin       bool
	progressPct   int
	progressStage string

	appStore *AppStoreService
	// Device discovery
	felStatus FelDeviceStatus
	// Firmware & NAND flash
	fwPkg            *FirmwarePackage
	fwBrand, sdBrand string
	fwErr            string
	factoryClean     bool
	turboRAM         bool

	// Batch preconfig
	preBoardRev  uint8
	preScreen    uint8
	preSwapBR    bool
	preBootMode  uint8
	batchActive  bool
	batchWaiting bool
	batchOK      int
	batchFail    int
	batchStatus  string

	// SD writer
	usbDisks     []USBDisk
	selectedDisk int
	sdImg        *SDImageInfo
	sdErr        string

	// Incremental logs
	logSeq int
	logs   []logEntry

	// Optional shutdown hook (e.g. close WebView2 window on elevate)
	onQuit func()
}

func newAppState() *AppState {
	return &AppState{isAdmin: IsRunningAsAdmin(), appStore: NewAppStoreService(), turboRAM: true, preBoardRev: 1, preScreen: 1, preSwapBR: true, preBootMode: 2, progressStage: "就绪", batchStatus: "等待启动"}
}
func (a *AppState) startBackgroundMonitors(stop chan struct{}) {
	a.autoDiscoverFiles()
	a.refreshFelAsync(false)
	go func() {
		t := time.NewTicker(5 * time.Second)
		defer t.Stop()
		for {
			select {
			case <-stop:
				return
			case <-t.C:
				a.mu.Lock()
				active := a.busy || a.batchActive
				a.mu.Unlock()
				if !active {
					a.refreshFelAsync(false)
				}
			}
		}
	}()
}
func (a *AppState) appendLog(line string) {
	ts := time.Now().Format("15:04:05")
	a.mu.Lock()
	a.logSeq++
	a.logs = append(a.logs, logEntry{Seq: a.logSeq, Line: "[" + ts + "] " + line})
	if len(a.logs) > 600 {
		a.logs = a.logs[len(a.logs)-600:]
	}
	a.mu.Unlock()
}

func (a *AppState) setProgress(pct int, stage, logLine string) {
	a.mu.Lock()
	if pct >= 0 {
		a.progressPct = pct
	}
	if stage != "" {
		a.progressStage = stage
	}
	a.mu.Unlock()
	if logLine != "" {
		a.appendLog(logLine)
	}
}

func (a *AppState) autoDiscoverFiles() {
	for _, sd := range []bool{false, true} {
		if err := a.loadBrand(exeDir(), "HSD", sd); err != nil {
			a.appendLog(err.Error())
		}
	}
}
func (a *AppState) loadBrand(dir, code string, sd bool) error {
	a.mu.Lock()
	defer a.mu.Unlock()
	if a.busy || a.batchActive {
		return fmt.Errorf("任务进行中，无法切换")
	}
	var err error
	if sd {
		a.sdImg, err = bundledSD(dir, code)
		a.sdBrand = code
		a.sdErr = ""
		if err != nil {
			a.sdErr = err.Error()
		}
	} else {
		a.fwPkg, err = bundledFirmware(dir, code)
		a.fwBrand = code
		a.fwErr = ""
		a.preScreen = screenID(code)
		a.preSwapBR = code != "BOE"
		if err != nil {
			a.fwErr = err.Error()
		}
	}
	return err
}
func (a *AppState) refreshFelAsync(verbose bool) {
	go func() {
		a.mu.Lock()
		busy := a.busy
		a.mu.Unlock()
		if busy {
			return
		}
		st := ProbeFelDevice()
		a.mu.Lock()
		a.felStatus = st
		a.mu.Unlock()
		if verbose {
			if st.Connected {
				a.appendLog(fmt.Sprintf("已检测到 FEL 设备: %s | NAND: %s", st.SocName, st.NandInfo))
			} else {
				a.appendLog("未检测到 FEL 设备: " + st.RawError)
			}
		}
	}()
}

func (a *AppState) probeEpmAsync(verbose bool) {
	go func() {
		dev, err := a.appStore.Probe()
		if verbose {
			if err != nil {
				a.appendLog("[EPM] " + err.Error())
			} else if dev != nil && dev.Connected {
				a.appendLog(fmt.Sprintf("[EPM] 已连接: %s (%s) Flash可用 %.1f MB",
					dev.Model, dev.Kernel, float64(dev.NANDFreeBytes)/(1024*1024)))
			}
		}
	}()
}

func (a *AppState) refreshDisksAsync(verbose bool) {
	go func() {
		disks, err := ListUSBDisks()
		a.mu.Lock()
		a.usbDisks = disks
		if a.selectedDisk >= len(disks) {
			a.selectedDisk = 0
		}
		a.mu.Unlock()
		if verbose {
			if err != nil {
				a.appendLog("刷新 USB 磁盘失败: " + err.Error())
			} else {
				a.appendLog(fmt.Sprintf("已发现 %d 个可移动 USB 磁盘。", len(disks)))
			}
		}
	}()
}

func (a *AppState) currentBatchOpts() FlashOptions {
	a.mu.Lock()
	defer a.mu.Unlock()
	return FlashOptions{
		TurboRAM:     true,
		FactoryClean: true,
		Preconfig:    true,
		BoardRev:     a.preBoardRev,
		ScreenType:   a.preScreen,
		SwapBR:       a.preSwapBR,
		BootMode:     a.preBootMode,
		Brightness:   6,
	}
}

func (a *AppState) startBatchSingle() {
	a.mu.Lock()
	if a.batchActive || a.busy || a.fwBrand == "" || a.fwPkg == nil {
		a.mu.Unlock()
		return
	}
	pkg := a.fwPkg
	a.busy = true
	a.progressPct = 1
	a.progressStage = "正在执行单次预配置烧录..."
	a.mu.Unlock()

	opts := a.currentBatchOpts()
	a.appendLog(fmt.Sprintf("[批量预配置] 单次烧录: 主板=%s 屏幕=%s 红蓝反转=%v 开机=%s",
		BoardRevName(opts.BoardRev), ScreenName(opts.ScreenType), opts.SwapBR, BootModeName(opts.BootMode)))

	go func() {
		err := FlashSpinandOpts(pkg, opts, a.setProgress)
		a.mu.Lock()
		a.busy = false
		if err != nil {
			a.batchFail++
			a.progressStage = "单次预配置烧录失败: " + err.Error()
			a.batchStatus = "上次烧录失败: " + err.Error()
		} else {
			a.batchOK++
			a.batchStatus = fmt.Sprintf("已累计发送 %d 台。", a.batchOK)
		}
		a.mu.Unlock()
		if err != nil {
			a.appendLog("[错误] " + err.Error())
		}
		a.refreshFelAsync(false)
	}()
}

func (a *AppState) toggleBatchMode() {
	a.mu.Lock()
	if a.batchActive {
		a.batchActive = false
		a.batchWaiting = false
		a.batchStatus = fmt.Sprintf("已停止自动连刷（发送 %d / 失败 %d）", a.batchOK, a.batchFail)
		a.mu.Unlock()
		a.appendLog("[批量连刷] 已停止自动连刷。")
		return
	}
	if a.busy || a.fwBrand == "" || a.fwPkg == nil {
		a.mu.Unlock()
		a.appendLog("[批量连刷] 批量预配置请先选择随包屏幕。")
		return
	}
	a.batchActive = true
	a.batchWaiting = false
	a.batchStatus = "等待接入下一台 FEL 设备（插机即自动开刷）..."
	a.mu.Unlock()
	a.appendLog("[批量连刷] 自动连刷模式已启动！")

	go func() {
		for {
			a.mu.Lock()
			active := a.batchActive
			busy := a.busy
			waiting := a.batchWaiting
			pkg := a.fwPkg
			a.mu.Unlock()
			if !active {
				return
			}
			if busy {
				time.Sleep(300 * time.Millisecond)
				continue
			}
			st := ProbeFelDevice()
			a.mu.Lock()
			a.felStatus = st
			a.mu.Unlock()

			if !st.Connected {
				if waiting {
					a.mu.Lock()
					a.batchWaiting = false
					a.batchStatus = "上一台已拔出，等待接入下一台 FEL 设备..."
					a.mu.Unlock()
				}
				time.Sleep(700 * time.Millisecond)
				continue
			}
			if waiting {
				time.Sleep(500 * time.Millisecond)
				continue
			}

			opts := a.currentBatchOpts()
			a.mu.Lock()
			if !a.batchActive || a.busy || a.batchWaiting || pkg != a.fwPkg {
				a.mu.Unlock()
				continue
			}
			a.busy = true
			a.progressPct = 2
			a.progressStage = "检测到新设备，自动烧录中..."
			a.batchStatus = fmt.Sprintf("正在自动烧录第 %d 台 (%s)...", a.batchOK+a.batchFail+1, st.SocName)
			a.mu.Unlock()

			err := FlashSpinandOpts(pkg, opts, a.setProgress)
			a.mu.Lock()
			a.busy = false
			a.batchWaiting = true
			if err != nil {
				a.batchFail++
				a.progressStage = "失败: " + err.Error()
				a.batchStatus = fmt.Sprintf("失败（%s），请拔出后接入下一台...", err.Error())
			} else {
				a.batchOK++
				a.batchStatus = fmt.Sprintf("已发送第 %d 台。请等设备校验并启动后再换机。", a.batchOK)
			}
			a.mu.Unlock()
			time.Sleep(1500 * time.Millisecond)
		}
	}()
}

func writeJSON(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	_ = json.NewEncoder(w).Encode(v)
}

func readJSON(r *http.Request, dst any) {
	defer r.Body.Close()
	_ = json.NewDecoder(io.LimitReader(r.Body, 1<<20)).Decode(dst)
}

func (a *AppState) startHTTPServer() (string, *http.Server, error) {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return "", nil, err
	}
	mux := http.NewServeMux()
	if edition == "LX7P" {
		mux.HandleFunc("/api/linux/import", a.importLinux)
	}

	// Serve embedded single-page WebUI
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/" && r.URL.Path != "/index.html" {
			http.NotFound(w, r)
			return
		}
		data, err := webuiFS.ReadFile("webui/index.html")
		if err != nil {
			http.Error(w, err.Error(), 500)
			return
		}
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Cache-Control", "no-store")
		_, _ = w.Write(data)
	})

	// App Store icon endpoint
	mux.HandleFunc("/api/apps/icon/", func(w http.ResponseWriter, r *http.Request) {
		slug := strings.TrimPrefix(r.URL.Path, "/api/apps/icon/")
		cat, _, _, _, _ := a.appStore.Snapshot()
		for _, c := range cat {
			if c.Manifest.Slug == slug && len(c.IconPNG) > 0 {
				w.Header().Set("Content-Type", "image/png")
				w.Header().Set("Cache-Control", "max-age=3600")
				_, _ = w.Write(c.IconPNG)
				return
			}
		}
		http.NotFound(w, r)
	})

	// Unified live state polling endpoint
	mux.HandleFunc("/api/state", func(w http.ResponseWriter, r *http.Request) {
		since, _ := strconv.Atoi(r.URL.Query().Get("log_since"))

		cat, epmDev, toSD, installing, status := a.appStore.Snapshot()
		xfelPath, libusbOK := FindXfel()
		zadigPath := FindZadig()

		a.mu.Lock()
		var newLogs []logEntry
		for _, e := range a.logs {
			if e.Seq > since {
				newLogs = append(newLogs, e)
			}
		}
		fwSum := ""
		if a.fwPkg != nil {
			fwSum = a.fwPkg.Summary()
		}
		sdSum := ""
		if a.sdImg != nil {
			sdSum = a.sdImg.Summary()
		}
		disks := make([]map[string]any, 0, len(a.usbDisks))
		for _, d := range a.usbDisks {
			disks = append(disks, map[string]any{"label": d.Label(), "number": d.Number})
		}
		resp := map[string]any{
			"busy":     a.busy,
			"is_admin": a.isAdmin,
			"progress": map[string]any{"pct": a.progressPct, "stage": a.progressStage},
			"fel": map[string]any{
				"connected":   a.felStatus.Connected,
				"soc":         a.felStatus.SocName,
				"raw_version": fmt.Sprintf("0x%08x", a.felStatus.ChipID),
				"nand":        a.felStatus.NandInfo,
				"err":         a.felStatus.RawError,
			},
			"epm": map[string]any{
				"connected":  epmDev.Connected,
				"model":      epmDev.Model,
				"kernel":     epmDev.Kernel,
				"arch":       epmDev.Arch,
				"sd_mounted": epmDev.SDMounted,
				"nand_total": epmDev.NANDTotalBytes,
				"nand_free":  epmDev.NANDFreeBytes,
			},
			"flash": map[string]any{
				"edition": edition, "brand": a.fwBrand, "has_fw": a.fwPkg != nil,
				"fw_summary":    fwSum,
				"fw_err":        a.fwErr,
				"factory_clean": a.factoryClean,
				"turbo_ram":     a.turboRAM,
			},
			"batch": map[string]any{
				"pre_board_rev": a.preBoardRev,
				"pre_screen":    a.preScreen,
				"pre_swap_br":   a.preSwapBR,
				"pre_boot_mode": a.preBootMode,
				"active":        a.batchActive,
				"ok":            a.batchOK,
				"fail":          a.batchFail,
				"status":        a.batchStatus,
			},
			"sd": map[string]any{
				"brand": a.sdBrand, "has_img": a.sdImg != nil,
				"summary":  sdSum,
				"err":      a.sdErr,
				"disks":    disks,
				"selected": a.selectedDisk,
			},
			"env": map[string]any{
				"xfel_ok":  xfelPath != "" && libusbOK,
				"zadig_ok": zadigPath != "",
			},
			"logs": newLogs,
		}
		a.mu.Unlock()

		catOut := make([]map[string]any, 0, len(cat))
		for _, c := range cat {
			catOut = append(catOut, map[string]any{
				"slug":            c.Manifest.Slug,
				"name":            c.Manifest.Name,
				"desc":            c.Manifest.Desc,
				"version":         c.Manifest.Version,
				"size":            len(c.EpappBin),
				"selected":        c.Selected,
				"installed_flash": epmDev.InstalledFlash[c.Manifest.Slug],
				"installed_sd":    epmDev.InstalledSD[c.Manifest.Slug],
			})
		}
		resp["apps"] = map[string]any{"to_sd": toSD, "busy": installing, "status": status, "catalog": catOut}

		writeJSON(w, resp)
	})

	mux.HandleFunc("/api/fel/probe", func(w http.ResponseWriter, r *http.Request) {
		a.refreshFelAsync(true)
		writeJSON(w, map[string]any{"ok": true})
	})
	mux.HandleFunc("/api/fel/reset", func(w http.ResponseWriter, r *http.Request) {
		go func() {
			xfel, ok := FindXfel()
			if xfel == "" || !ok {
				a.appendLog("未找到完整的 xfel.exe / libusb-1.0.dll")
				return
			}
			if _, err := runXfelHidden(xfel, "reset"); err != nil {
				a.appendLog("复位失败: " + err.Error())
			} else {
				a.appendLog("已发送 FEL 软件复位命令。")
			}
			a.refreshFelAsync(false)
		}()
		writeJSON(w, map[string]any{"message": "已发送复位命令"})
	})
	mux.HandleFunc("/api/flash/pick-fw", func(w http.ResponseWriter, r *http.Request) {
		p := openFileDialog("选择 滚木 OS 固件包 (.epu / .epfw)", "滚木 OS 固件 (*.epu;*.epfw)|*.epu;*.epfw|所有文件 (*.*)|*.*")
		if p == "" {
			writeJSON(w, map[string]any{"ok": true})
			return
		}
		pkg, err := LoadFirmwarePackage(p)
		a.mu.Lock()
		if a.busy || a.batchActive {
			a.mu.Unlock()
			writeJSON(w, map[string]any{"error": "任务进行中"})
			return
		}
		if err == nil {
			a.fwBrand = ""
			a.fwPkg = pkg
			a.fwErr = ""
		} else {
			a.fwPkg = nil
			a.fwErr = err.Error()
		}
		a.mu.Unlock()
		if err != nil {
			a.appendLog("固件校验失败: " + err.Error())
			writeJSON(w, map[string]any{"error": err.Error()})
			return
		}
		a.appendLog("已加载固件: " + p + " (" + pkg.Summary() + ")")
		writeJSON(w, map[string]any{"message": "已加载固件: " + filepath.Base(p)})
	})
	mux.HandleFunc("/api/flash/config", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			FactoryClean *bool `json:"factory_clean"`
			TurboRAM     *bool `json:"turbo_ram"`
		}
		readJSON(r, &req)
		a.mu.Lock()
		if req.FactoryClean != nil {
			a.factoryClean = *req.FactoryClean
		}
		if req.TurboRAM != nil {
			a.turboRAM = *req.TurboRAM
		}
		a.mu.Unlock()
		writeJSON(w, map[string]any{"ok": true})
	})
	mux.HandleFunc("/api/flash/start", func(w http.ResponseWriter, r *http.Request) {
		a.mu.Lock()
		if a.batchActive || a.busy || a.fwPkg == nil {
			a.mu.Unlock()
			writeJSON(w, map[string]any{"error": "请先加载固件或等待当前任务结束"})
			return
		}
		pkg := a.fwPkg
		clean := a.factoryClean
		turbo := a.turboRAM
		a.busy = true
		a.progressPct = 1
		a.progressStage = "准备开始烧录 SPI-NAND..."
		a.mu.Unlock()
		go func() {
			err := FlashSpinandOpts(pkg, FlashOptions{TurboRAM: turbo, FactoryClean: clean}, a.setProgress)
			a.mu.Lock()
			a.busy = false
			if err != nil {
				a.progressStage = "烧录失败: " + err.Error()
			}
			a.mu.Unlock()
			if err != nil {
				a.appendLog("[烧录失败] " + err.Error())
			}
			a.refreshFelAsync(false)
		}()
		writeJSON(w, map[string]any{"message": "已开始烧录 SPI-NAND..."})
	})

	// Batch preconfig
	mux.HandleFunc("/api/brand", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Code string
			SD   bool
		}
		readJSON(r, &req)
		if err := a.loadBrand(exeDir(), req.Code, req.SD); err != nil {
			writeJSON(w, map[string]any{"error": err.Error()})
			return
		}
		writeJSON(w, map[string]any{"ok": true})
	})
	mux.HandleFunc("/api/batch/toggle", func(w http.ResponseWriter, r *http.Request) {
		a.toggleBatchMode()
		writeJSON(w, map[string]any{"ok": true})
	})
	mux.HandleFunc("/api/batch/single", func(w http.ResponseWriter, r *http.Request) {
		a.startBatchSingle()
		writeJSON(w, map[string]any{"ok": true})
	})
	mux.HandleFunc("/api/batch/reset-count", func(w http.ResponseWriter, r *http.Request) {
		a.mu.Lock()
		a.batchOK, a.batchFail = 0, 0
		a.mu.Unlock()
		writeJSON(w, map[string]any{"message": "批量计数已清零"})
	})

	// SD card writer
	mux.HandleFunc("/api/sd/refresh", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Quiet bool `json:"quiet"`
		}
		readJSON(r, &req)
		a.refreshDisksAsync(!req.Quiet)
		writeJSON(w, map[string]any{"ok": true})
	})
	mux.HandleFunc("/api/sd/pick-img", func(w http.ResponseWriter, r *http.Request) {
		p := openFileDialog("选择 TF 卡冷启镜像 (.img / .img.zip)", "TF 卡镜像 (*.img;*.zip)|*.img;*.zip|所有文件 (*.*)|*.*")
		if p == "" {
			writeJSON(w, map[string]any{"ok": true})
			return
		}
		info, err := InspectSDImage(p)
		a.mu.Lock()
		if err == nil {
			a.sdBrand = ""
			a.sdImg = info
			a.sdErr = ""
		} else {
			a.sdImg = nil
			a.sdErr = err.Error()
		}
		a.mu.Unlock()
		if err != nil {
			writeJSON(w, map[string]any{"error": err.Error()})
			return
		}
		a.appendLog("已加载 TF 卡镜像: " + p)
		writeJSON(w, map[string]any{"message": "已加载镜像: " + filepath.Base(p)})
	})
	mux.HandleFunc("/api/sd/select", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Index int `json:"index"`
		}
		readJSON(r, &req)
		a.mu.Lock()
		a.selectedDisk = req.Index
		a.mu.Unlock()
		writeJSON(w, map[string]any{"ok": true})
	})
	mux.HandleFunc("/api/sd/elevate", func(w http.ResponseWriter, r *http.Request) {
		exe, err := os.Executable()
		if err != nil {
			writeJSON(w, map[string]any{"error": err.Error()})
			return
		}
		if err := ShellExecuteRunAs(exe, "--tab=sd"); err != nil {
			writeJSON(w, map[string]any{"error": err.Error()})
			return
		}
		writeJSON(w, map[string]any{"message": "正在以管理员身份重启..."})
		go func() {
			time.Sleep(250 * time.Millisecond)
			if a.onQuit != nil {
				a.onQuit()
			}
		}()
	})
	mux.HandleFunc("/api/sd/write", func(w http.ResponseWriter, r *http.Request) {
		a.mu.Lock()
		if a.busy || a.batchActive || a.sdImg == nil || len(a.usbDisks) == 0 {
			a.mu.Unlock()
			writeJSON(w, map[string]any{"error": "请先选择镜像与目标磁盘"})
			return
		}
		img := a.sdImg
		var req struct{ Label string }
		readJSON(r, &req)
		if a.selectedDisk < 0 || a.selectedDisk >= len(a.usbDisks) || a.usbDisks[a.selectedDisk].Label() != req.Label {
			a.mu.Unlock()
			writeJSON(w, map[string]any{"error": "磁盘列表有变，请重新确认目标盘"})
			return
		}
		disk := a.usbDisks[a.selectedDisk]
		a.busy = true
		a.progressPct = 1
		a.progressStage = "正在写入 TF 卡..."
		a.mu.Unlock()
		go func() {
			actual, err := ListUSBDisks()
			match := false
			for _, item := range actual {
				if item.Number == disk.Number && item.Label() == disk.Label() {
					match = true
				}
			}
			if err == nil && !match {
				err = fmt.Errorf("请重新选择存储卡")
			}
			if err == nil {
				err = WriteSDImageToDisk(img, disk, a.setProgress)
			}
			a.mu.Lock()
			a.busy = false
			if err != nil {
				a.progressStage = "TF 卡写入失败: " + err.Error()
			}
			a.mu.Unlock()
			if err != nil {
				a.appendLog("[TF 卡失败] " + err.Error())
			}
		}()
		writeJSON(w, map[string]any{"message": "开始写入 TF 卡..."})
	})

	// App Store endpoints
	mux.HandleFunc("/api/epm/probe", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Quiet bool `json:"quiet"`
		}
		readJSON(r, &req)
		a.probeEpmAsync(!req.Quiet)
		writeJSON(w, map[string]any{"ok": true})
	})
	mux.HandleFunc("/api/apps/target", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			ToSD bool `json:"to_sd"`
		}
		readJSON(r, &req)
		a.appStore.SetTargetSD(req.ToSD)
		writeJSON(w, map[string]any{"ok": true})
	})
	mux.HandleFunc("/api/apps/toggle", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Index int `json:"index"`
		}
		readJSON(r, &req)
		a.appStore.ToggleSelect(req.Index)
		writeJSON(w, map[string]any{"ok": true})
	})
	mux.HandleFunc("/api/apps/select-all", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Selected bool `json:"selected"`
		}
		readJSON(r, &req)
		a.appStore.SelectAll(req.Selected)
		writeJSON(w, map[string]any{"ok": true})
	})
	mux.HandleFunc("/api/apps/install", func(w http.ResponseWriter, r *http.Request) {
		a.appStore.InstallSelected(a.setProgress, func() {})
		writeJSON(w, map[string]any{"message": "已开始安装选中应用..."})
	})
	mux.HandleFunc("/api/apps/uninstall", func(w http.ResponseWriter, r *http.Request) {
		a.appStore.UninstallSelected(a.setProgress, func() {})
		writeJSON(w, map[string]any{"message": "已开始卸载选中应用..."})
	})

	mux.HandleFunc("/api/tools/zadig", func(w http.ResponseWriter, r *http.Request) {
		z := FindZadig()
		if z == "" {
			writeJSON(w, map[string]any{"error": "未找到 Drivers\\zadig-2.9.exe"})
			return
		}
		if err := ShellExecuteRunAs(z, ""); err != nil {
			writeJSON(w, map[string]any{"error": err.Error()})
			return
		}
		a.appendLog("已以管理员权限启动 Zadig: " + z)
		writeJSON(w, map[string]any{"message": "已启动 Zadig"})
	})
	mux.HandleFunc("/api/logs/clear", func(w http.ResponseWriter, r *http.Request) {
		a.mu.Lock()
		a.logs = nil
		a.mu.Unlock()
		writeJSON(w, map[string]any{"ok": true})
	})

	srv := &http.Server{Handler: localOnly(ln.Addr().String(), mux), ReadHeaderTimeout: 5 * time.Second}
	go func() { _ = srv.Serve(ln) }()
	return "http://" + ln.Addr().String(), srv, nil
}

func localOnly(host string, m http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		p := r.URL.Path
		read := p == "/" || p == "/index.html" || p == "/api/state" || strings.HasPrefix(p, "/api/apps/icon/")
		if r.Host != host || r.Header.Get("Sec-Fetch-Site") == "cross-site" || (!read && (r.Method != "POST" || r.Header.Get("Origin") != "http://"+host)) {
			http.Error(w, "Forbidden", 403)
			return
		}
		w.Header().Set("X-Frame-Options", "DENY")
		m.ServeHTTP(w, r)
	})
}
