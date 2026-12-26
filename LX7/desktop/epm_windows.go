package main

import (
	"bytes"
	"embed"
	"encoding/binary"
	"encoding/json"
	"fmt"
	"hash/crc32"
	"io/fs"
	"sort"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
	"unsafe"
)

//go:embed bundled_apps/*/*
var embeddedAppsFS embed.FS

// Pure-Go Zero-CGO ePass Device Manager (epm.iccmc.cc) WinUSB Protocol Client.
// Discovers ArkEPass in WebUSB/EPASS mode (VID=0x1D6B, PID=0x0203) using the exact
// MS OS 1.0 WCID DeviceInterfaceGUID {0D8E9A49-5DB7-4D38-88A0-5A8C5A9A6401},
// queries HELLO + DEVINFO identically to epm.iccmc.cc, and hot-installs /
// uninstalls dynamic ".epapp" native app packages over Bulk OUT 0x02 / IN 0x81.

const (
	epmMagic      = 0x45504153 // "EPAS" LE ("SAPE" on wire)
	epmVersion    = 1
	epmHeaderSize = 24

	epmMsgHello        = 1
	epmMsgStatus       = 2
	epmMsgError        = 3
	epmMsgFilePutBegin = 10
	epmMsgFilePutChunk = 11
	epmMsgFilePutEnd   = 12
	epmMsgFileGet      = 13
	epmMsgFileList     = 14
	epmMsgFileDelete   = 15
	epmMsgFileRename   = 16
	epmMsgFileMkdir    = 17
	epmMsgFileStat     = 18
	epmMsgCommandExec  = 20
	epmMsgCommandRes   = 21
	epmMsgDevInfo      = 30

	epmPipeOut = 0x02
	epmPipeIn  = 0x81

	digcfPresent         = 0x02
	digcfDeviceInterface = 0x10
	pipeTransferTimeout  = 0x03
)

var (
	// Exact ePass WebUSB WCID Interface GUID: {0D8E9A49-5DB7-4D38-88A0-5A8C5A9A6401}
	epmInterfaceGUID = guid{
		0x0D8E9A49, 0x5DB7, 0x4D38,
		[8]byte{0x88, 0xA0, 0x5A, 0x8C, 0x5A, 0x9A, 0x64, 0x01},
	}

	modSetupAPI = syscall.NewLazyDLL("setupapi.dll")
	modWinUSB   = syscall.NewLazyDLL("winusb.dll")

	procSetupDiGetClassDevsW             = modSetupAPI.NewProc("SetupDiGetClassDevsW")
	procSetupDiEnumDeviceInterfaces      = modSetupAPI.NewProc("SetupDiEnumDeviceInterfaces")
	procSetupDiGetDeviceInterfaceDetailW = modSetupAPI.NewProc("SetupDiGetDeviceInterfaceDetailW")
	procSetupDiDestroyDeviceInfoList     = modSetupAPI.NewProc("SetupDiDestroyDeviceInfoList")

	procWinUsbInitialize    = modWinUSB.NewProc("WinUsb_Initialize")
	procWinUsbFree          = modWinUSB.NewProc("WinUsb_Free")
	procWinUsbSetPipePolicy = modWinUSB.NewProc("WinUsb_SetPipePolicy")
	procWinUsbWritePipe     = modWinUSB.NewProc("WinUsb_WritePipe")
	procWinUsbReadPipe      = modWinUSB.NewProc("WinUsb_ReadPipe")
	procWinUsbResetPipe     = modWinUSB.NewProc("WinUsb_ResetPipe")
	procWinUsbFlushPipe     = modWinUSB.NewProc("WinUsb_FlushPipe")
)

type spDeviceInterfaceData struct {
	CbSize             uint32
	InterfaceClassGuid guid
	Flags              uint32
	Reserved           uintptr
}

// ---------- EPM Binary Frame & KV Codec (100% compatible with usb_epm_responder.c) ----------

type epmKV struct {
	Key string
	Val string
}

func epmEncodeKV(kvs []epmKV) []byte {
	var buf bytes.Buffer
	var tmp [4]byte
	binary.LittleEndian.PutUint16(tmp[0:2], uint16(len(kvs)))
	buf.Write(tmp[0:2])
	for _, kv := range kvs {
		binary.LittleEndian.PutUint16(tmp[0:2], uint16(len(kv.Key)))
		binary.LittleEndian.PutUint16(tmp[2:4], uint16(len(kv.Val)))
		buf.Write(tmp[0:4])
		buf.WriteString(kv.Key)
		buf.WriteString(kv.Val)
	}
	return buf.Bytes()
}

func epmDecodeKV(data []byte) (map[string]string, error) {
	if len(data) < 2 {
		return nil, fmt.Errorf("kv payload too short")
	}
	cnt := int(binary.LittleEndian.Uint16(data[0:2]))
	off := 2
	out := make(map[string]string, cnt)
	for i := 0; i < cnt; i++ {
		if off+4 > len(data) {
			return nil, fmt.Errorf("kv truncated at entry %d", i)
		}
		kl := int(binary.LittleEndian.Uint16(data[off : off+2]))
		vl := int(binary.LittleEndian.Uint16(data[off+2 : off+4]))
		off += 4
		if off+kl+vl > len(data) {
			return nil, fmt.Errorf("kv value truncated at entry %d", i)
		}
		k := string(data[off : off+kl])
		off += kl
		v := string(data[off : off+vl])
		off += vl
		out[k] = v
	}
	return out, nil
}

func epmEncodeFrame(msgType uint16, reqID uint32, payload []byte) []byte {
	pkt := make([]byte, epmHeaderSize+len(payload))
	binary.LittleEndian.PutUint32(pkt[0:4], epmMagic)
	binary.LittleEndian.PutUint16(pkt[4:6], epmVersion)
	binary.LittleEndian.PutUint16(pkt[6:8], msgType)
	binary.LittleEndian.PutUint32(pkt[8:12], 0)
	binary.LittleEndian.PutUint32(pkt[12:16], reqID)
	binary.LittleEndian.PutUint32(pkt[16:20], uint32(len(payload)))
	var crc uint32
	if len(payload) > 0 {
		crc = crc32.ChecksumIEEE(payload)
		copy(pkt[epmHeaderSize:], payload)
	}
	binary.LittleEndian.PutUint32(pkt[20:24], crc)
	return pkt
}

func epmParseHeader(hdr []byte) (msgType uint16, reqID, payloadLen, payloadCRC uint32, err error) {
	if len(hdr) < epmHeaderSize {
		return 0, 0, 0, 0, fmt.Errorf("short epm header")
	}
	magic := binary.LittleEndian.Uint32(hdr[0:4])
	ver := binary.LittleEndian.Uint16(hdr[4:6])
	if magic != epmMagic || ver != epmVersion {
		return 0, 0, 0, 0, fmt.Errorf("bad epm magic/ver: 0x%08X v%d", magic, ver)
	}
	msgType = binary.LittleEndian.Uint16(hdr[6:8])
	reqID = binary.LittleEndian.Uint32(hdr[12:16])
	payloadLen = binary.LittleEndian.Uint32(hdr[16:20])
	payloadCRC = binary.LittleEndian.Uint32(hdr[20:24])
	return msgType, reqID, payloadLen, payloadCRC, nil
}

// ---------- WinUSB Device Discovery & Transport ----------

// FindEPMDevicePaths discovers all connected ArkEPass devices exposing the epm.iccmc.cc WinUSB interface.
func FindEPMDevicePaths() []string {
	var paths []string
	devInfo, _, _ := procSetupDiGetClassDevsW.Call(
		uintptr(unsafe.Pointer(&epmInterfaceGUID)),
		0, 0,
		digcfPresent|digcfDeviceInterface,
	)
	if devInfo == 0 || devInfo == ^uintptr(0) {
		return paths
	}
	defer procSetupDiDestroyDeviceInfoList.Call(devInfo)

	for idx := uint32(0); idx < 16; idx++ {
		var ifData spDeviceInterfaceData
		ifData.CbSize = uint32(unsafe.Sizeof(ifData))
		ok, _, _ := procSetupDiEnumDeviceInterfaces.Call(
			devInfo, 0,
			uintptr(unsafe.Pointer(&epmInterfaceGUID)),
			uintptr(idx),
			uintptr(unsafe.Pointer(&ifData)),
		)
		if ok == 0 {
			break
		}
		var reqSize uint32
		procSetupDiGetDeviceInterfaceDetailW.Call(
			devInfo,
			uintptr(unsafe.Pointer(&ifData)),
			0, 0,
			uintptr(unsafe.Pointer(&reqSize)),
			0,
		)
		if reqSize < 8 || reqSize > 4096 {
			continue
		}
		buf := make([]byte, reqSize)
		// SP_DEVICE_INTERFACE_DETAIL_DATA_W.cbSize = 8 on amd64, 6 on 386
		cbSize := uint32(8)
		if unsafe.Sizeof(uintptr(0)) == 4 {
			cbSize = 6
		}
		binary.LittleEndian.PutUint32(buf[0:4], cbSize)
		ok2, _, _ := procSetupDiGetDeviceInterfaceDetailW.Call(
			devInfo,
			uintptr(unsafe.Pointer(&ifData)),
			uintptr(unsafe.Pointer(&buf[0])),
			uintptr(reqSize),
			0, 0,
		)
		if ok2 == 0 {
			continue
		}
		u16 := unsafe.Slice((*uint16)(unsafe.Pointer(&buf[4])), (len(buf)-4)/2)
		p := syscall.UTF16ToString(u16)
		if p != "" {
			paths = append(paths, p)
		}
	}
	return paths
}

type EPMClient struct {
	busyEvent syscall.Handle
	devHandle syscall.Handle
	usbHandle uintptr
	reqSeq    uint32
	rxBuf     []byte
}

// The companion detects the request and yields idle WinUSB handles.
func OpenEPMClient() (*EPMClient, error) {
	name, _ := syscall.UTF16PtrFromString("Local\\GunmuFlashIO2")
	h, _, e := syscall.NewLazyDLL("kernel32.dll").NewProc("CreateEventW").Call(0, 1, 1, uintptr(unsafe.Pointer(name)))
	if h == 0 {
		return nil, e
	}
	var err error
	for i := 0; i < 12; i++ {
		c, e := openWinUSB()
		if e == nil {
			c.busyEvent = syscall.Handle(h)
			return c, nil
		}
		err = e
		if len(FindEPMDevicePaths()) == 0 {
			break
		}
		time.Sleep(90 * time.Millisecond)
	}
	syscall.CloseHandle(syscall.Handle(h))
	return nil, err
}
func openWinUSB() (*EPMClient, error) {
	if err := modWinUSB.Load(); err != nil {
		return nil, fmt.Errorf("winusb.dll 不可用: %w", err)
	}
	paths := FindEPMDevicePaths()
	if len(paths) > 1 {
		return nil, fmt.Errorf("发现多个设备管理接口，请只连接一台通行证")
	}
	if len(paths) == 0 {
		return nil, fmt.Errorf("未检测到 ePass 设备管理器 (WebUSB) 设备")
	}

	var lastErr error
	for _, p := range paths {
		pUTF16, err := syscall.UTF16PtrFromString(p)
		if err != nil {
			continue
		}
		const (
			genericRead        = 0x80000000
			genericWrite       = 0x40000000
			fileShareRead      = 0x01
			fileShareWrite     = 0x02
			openExisting       = 3
			fileFlagOverlapped = 0x40000000
		)
		h, err := syscall.CreateFile(
			pUTF16,
			genericRead|genericWrite,
			0,
			nil,
			openExisting,
			fileFlagOverlapped,
			0,
		)
		if err != nil || h == syscall.InvalidHandle {
			lastErr = fmt.Errorf("打开 WinUSB 设备失败: %w", err)
			continue
		}
		var uh uintptr
		ok, _, e2 := procWinUsbInitialize.Call(uintptr(h), uintptr(unsafe.Pointer(&uh)))
		if ok == 0 || uh == 0 {
			_ = syscall.CloseHandle(h)
			lastErr = fmt.Errorf("WinUsb_Initialize 失败: %v", e2)
			continue
		}
		timeout := uint32(5000)
		procWinUsbSetPipePolicy.Call(uh, epmPipeOut, pipeTransferTimeout, 4, uintptr(unsafe.Pointer(&timeout)))
		procWinUsbSetPipePolicy.Call(uh, epmPipeIn, pipeTransferTimeout, 4, uintptr(unsafe.Pointer(&timeout)))
		procWinUsbFlushPipe.Call(uh, epmPipeIn)

		c := &EPMClient{
			devHandle: h,
			usbHandle: uh,
			reqSeq:    1,
		}
		return c, nil
	}
	if lastErr == nil {
		lastErr = fmt.Errorf("无法打开 ePass WebUSB 设备")
	}
	return nil, lastErr
}

func (c *EPMClient) Close() {
	if c.usbHandle != 0 {
		procWinUsbFree.Call(c.usbHandle)
		c.usbHandle = 0
	}
	if c.devHandle != 0 && c.devHandle != syscall.InvalidHandle {
		_ = syscall.CloseHandle(c.devHandle)
		c.devHandle = 0
	}
	if c.busyEvent != 0 {
		syscall.CloseHandle(c.busyEvent)
		c.busyEvent = 0
	}
}

func (c *EPMClient) writeAll(data []byte) error {
	for off := 0; off < len(data); {
		chunk := data[off:]
		if len(chunk) > 32768 {
			chunk = chunk[:32768]
		}
		var sent uint32
		ok, _, err := procWinUsbWritePipe.Call(
			c.usbHandle, epmPipeOut,
			uintptr(unsafe.Pointer(&chunk[0])),
			uintptr(len(chunk)),
			uintptr(unsafe.Pointer(&sent)),
			0,
		)
		if ok == 0 {
			return fmt.Errorf("WinUsb_WritePipe 失败: %v", err)
		}
		if sent == 0 {
			return fmt.Errorf("WinUsb_WritePipe 写入 0 字节")
		}
		off += int(sent)
	}
	return nil
}

func (c *EPMClient) readExact(need int) ([]byte, error) {
	tmp := make([]byte, 16384)
	for len(c.rxBuf) < need {
		var got uint32
		ok, _, err := procWinUsbReadPipe.Call(
			c.usbHandle, epmPipeIn,
			uintptr(unsafe.Pointer(&tmp[0])),
			uintptr(len(tmp)),
			uintptr(unsafe.Pointer(&got)),
			0,
		)
		if ok == 0 {
			return nil, fmt.Errorf("WinUsb_ReadPipe 失败: %v", err)
		}
		if got == 0 {
			return nil, fmt.Errorf("WinUSB 读取中断")
		}
		c.rxBuf = append(c.rxBuf, tmp[:got]...)
	}
	out := make([]byte, need)
	copy(out, c.rxBuf[:need])
	c.rxBuf = c.rxBuf[need:]
	return out, nil
}

func (c *EPMClient) roundtrip(msgType uint16, payload []byte) (uint16, []byte, error) {
	reqID := c.reqSeq
	c.reqSeq++
	pkt := epmEncodeFrame(msgType, reqID, payload)
	if err := c.writeAll(pkt); err != nil {
		return 0, nil, err
	}
	hdr, err := c.readExact(epmHeaderSize)
	if err != nil {
		return 0, nil, err
	}
	rt, rid, plen, pcrc, err := epmParseHeader(hdr)
	if err != nil {
		return 0, nil, err
	}
	if plen > 8*1024*1024 {
		return 0, nil, fmt.Errorf("EPM 数据长度异常")
	}
	if rid != reqID {
		return 0, nil, fmt.Errorf("reqID 不匹配: got %d want %d", rid, reqID)
	}
	var body []byte
	if plen > 0 {
		body, err = c.readExact(int(plen))
		if err != nil {
			return 0, nil, err
		}
		if crc32.ChecksumIEEE(body) != pcrc {
			return 0, nil, fmt.Errorf("EPM 响应 CRC32 校验失败")
		}
	}
	if rt == epmMsgError {
		kv, _ := epmDecodeKV(body)
		msg := kv["message"]
		if msg == "" {
			msg = "device error"
		}
		return rt, body, fmt.Errorf("设备返回错误: %s", msg)
	}
	return rt, body, nil
}

type EPMDeviceInfo struct {
	CastVer        string
	Runtime        string
	Connected      bool
	Model          string
	Kernel         string
	Platform       string
	Arch           string
	SDMounted      bool
	NANDTotalBytes uint64
	NANDFreeBytes  uint64
	SDTotalBytes   uint64
	SDFreeBytes    uint64
	InstalledFlash map[string]bool
	InstalledSD    map[string]bool
}

func (c *EPMClient) Hello() error {
	_, _, err := c.roundtrip(epmMsgHello, nil)
	return err
}

func (c *EPMClient) DevInfo() (*EPMDeviceInfo, error) {
	_, body, err := c.roundtrip(epmMsgDevInfo, nil)
	if err != nil {
		return nil, err
	}
	kv, err := epmDecodeKV(body)
	if err != nil {
		return nil, err
	}
	info := &EPMDeviceInfo{
		Connected: true,
		CastVer:   kv["cast_ver"], Runtime: kv["app"], Model: kv["model"],
		Kernel:         kv["kernel"],
		Platform:       kv["platform"],
		Arch:           kv["arch"],
		SDMounted:      kv["sd_mounted"] == "1",
		InstalledFlash: map[string]bool{},
		InstalledSD:    map[string]bool{},
	}
	info.NANDTotalBytes, _ = strconv.ParseUint(kv["nand_total_bytes"], 10, 64)
	info.NANDFreeBytes, _ = strconv.ParseUint(kv["nand_free_bytes"], 10, 64)
	info.SDTotalBytes, _ = strconv.ParseUint(kv["sd_total_bytes"], 10, 64)
	info.SDFreeBytes, _ = strconv.ParseUint(kv["sd_free_bytes"], 10, 64)
	return info, nil
}

func (c *EPMClient) ListDirs(path string) ([]string, error) {
	_, body, err := c.roundtrip(epmMsgFileList, epmEncodeKV([]epmKV{{Key: "path", Val: path}}))
	if err != nil {
		return nil, err
	}
	kv, err := epmDecodeKV(body)
	if err != nil {
		return nil, err
	}
	raw := strings.TrimSpace(kv["dirs"])
	if raw == "" {
		return nil, nil
	}
	var dirs []string
	for _, line := range strings.Split(raw, "\n") {
		s := strings.TrimSpace(line)
		if s != "" {
			dirs = append(dirs, s)
		}
	}
	return dirs, nil
}

func (c *EPMClient) Mkdir(path string) error {
	_, _, err := c.roundtrip(epmMsgFileMkdir, epmEncodeKV([]epmKV{
		{Key: "path", Val: path},
		{Key: "parents", Val: "1"},
	}))
	return err
}

func (c *EPMClient) DeletePath(path string) error {
	_, _, err := c.roundtrip(epmMsgFileDelete, epmEncodeKV([]epmKV{
		{Key: "path", Val: path},
	}))
	return err
}

func (c *EPMClient) PutFile(relPath string, data []byte) error {
	tid := c.reqSeq
	_, _, err := c.roundtrip(epmMsgFilePutBegin, epmEncodeKV([]epmKV{
		{Key: "path", Val: relPath},
		{Key: "perm", Val: "0644"},
	}))
	if err != nil {
		return err
	}

	const chunkSz = 16384
	for off := 0; off < len(data); off += chunkSz {
		end := off + chunkSz
		if end > len(data) {
			end = len(data)
		}
		payload := make([]byte, 4+(end-off))
		binary.LittleEndian.PutUint32(payload[0:4], tid)
		copy(payload[4:], data[off:end])
		if _, _, err := c.roundtrip(epmMsgFilePutChunk, payload); err != nil {
			return err
		}
	}

	var endBuf [4]byte
	binary.LittleEndian.PutUint32(endBuf[0:4], tid)
	_, _, err = c.roundtrip(epmMsgFilePutEnd, endBuf[:])
	return err
}

func (c *EPMClient) ExecCommand(cmd string) (string, error) {
	payload := make([]byte, 16+len(cmd))
	binary.LittleEndian.PutUint32(payload[0:4], 10000) // timeout_ms
	binary.LittleEndian.PutUint32(payload[4:8], 4096)  // max_stdout
	binary.LittleEndian.PutUint32(payload[8:12], 0)
	binary.LittleEndian.PutUint32(payload[12:16], uint32(len(cmd)))
	copy(payload[16:], cmd)
	_, body, err := c.roundtrip(epmMsgCommandExec, payload)
	if err != nil {
		return "", err
	}
	if len(body) >= 20 {
		outLen := int(binary.LittleEndian.Uint32(body[12:16]))
		if 20+outLen <= len(body) {
			return string(body[20 : 20+outLen]), nil
		}
	}
	return "", nil
}

// ---------- App Store Catalog & Hot-Install Manager ----------

type AppPkgManifest struct {
	Slug        string   `json:"slug"`
	Name        string   `json:"name"`
	Desc        string   `json:"desc"`
	Version     string   `json:"version"`
	Entry       string   `json:"entry"`
	NeedsFile   bool     `json:"needs_file"`
	Exts        []string `json:"exts"`
	DefaultFile string   `json:"default_file"`
	Size        int      `json:"size"`
	CRC32       string   `json:"crc32"`
}

type AppCatalogEntry struct {
	GMAConfig    []byte
	Manifest     AppPkgManifest
	ManifestJSON []byte
	IconPNG      []byte
	EpappBin     []byte
	Selected     bool
}

func LoadAppCatalog() []AppCatalogEntry {
	bySlug := map[string]AppCatalogEntry{}

	// 1. Load embedded official optional .epapp packages
	entries, err := fs.ReadDir(embeddedAppsFS, "bundled_apps")
	if err == nil {
		for _, de := range entries {
			if !de.IsDir() {
				continue
			}
			slug := de.Name()
			mBytes, err1 := embeddedAppsFS.ReadFile("bundled_apps/" + slug + "/manifest.json")
			iBytes, err2 := embeddedAppsFS.ReadFile("bundled_apps/" + slug + "/icon.png")
			entry := "app.epapp"
			var config []byte
			if slug == "GunmuBili" {
				entry = "main.gma"
				config, err = embeddedAppsFS.ReadFile("bundled_apps/GunmuBili/appconfig.json")
				if err != nil {
					continue
				}
			}
			bBytes, err3 := embeddedAppsFS.ReadFile("bundled_apps/" + slug + "/" + entry)
			if err1 != nil || err2 != nil || err3 != nil {
				continue
			}
			var man AppPkgManifest
			if json.Unmarshal(mBytes, &man) != nil {
				continue
			}
			if man.Slug == "" {
				man.Slug = slug
			}
			man.Size = len(bBytes)
			bySlug[man.Slug] = AppCatalogEntry{
				Manifest:     man,
				ManifestJSON: mBytes,
				IconPNG:      iBytes,
				EpappBin:     bBytes, GMAConfig: config,
				Selected: false,
			}
		}
	}

	order := map[string]int{
		"GunmuBili":    1,
		"usb_cast":     2,
		"pc_monitor":   3,
		"bambu_panel":  4,
		"video_player": 5,
		"image_viewer": 6,
		"ebook_reader": 7,
	}
	list := make([]AppCatalogEntry, 0, len(bySlug))
	for _, e := range bySlug {
		list = append(list, e)
	}
	sort.Slice(list, func(i, j int) bool {
		oi, okI := order[list[i].Manifest.Slug]
		oj, okJ := order[list[j].Manifest.Slug]
		if okI && okJ {
			return oi < oj
		}
		if okI != okJ {
			return okI
		}
		return list[i].Manifest.Slug < list[j].Manifest.Slug
	})
	return list
}

type AppStoreService struct {
	mu      sync.Mutex
	ioMu    sync.Mutex
	catalog []AppCatalogEntry
	devInfo EPMDeviceInfo
	toSD    bool
	busy    bool
	status  string
}

func NewAppStoreService() *AppStoreService {
	return &AppStoreService{
		catalog: LoadAppCatalog(),
		status:  "请将通行证切到「ePass 设备管理 (WebUSB)」模式，自动按 epm.iccmc.cc 协议识别",
	}
}

func (s *AppStoreService) Snapshot() (catalog []AppCatalogEntry, dev EPMDeviceInfo, toSD, busy bool, status string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	cp := make([]AppCatalogEntry, len(s.catalog))
	copy(cp, s.catalog)
	d := s.devInfo
	d.InstalledFlash = map[string]bool{}
	for k, v := range s.devInfo.InstalledFlash {
		d.InstalledFlash[k] = v
	}
	d.InstalledSD = map[string]bool{}
	for k, v := range s.devInfo.InstalledSD {
		d.InstalledSD[k] = v
	}
	return cp, d, s.toSD, s.busy, s.status
}

func (s *AppStoreService) ToggleSelect(idx int) {
	s.mu.Lock()
	if idx >= 0 && idx < len(s.catalog) {
		s.catalog[idx].Selected = !s.catalog[idx].Selected
	}
	s.mu.Unlock()
}

func (s *AppStoreService) SelectAll(sel bool) {
	s.mu.Lock()
	for i := range s.catalog {
		s.catalog[i].Selected = sel
	}
	s.mu.Unlock()
}

func (s *AppStoreService) SetTargetSD(toSD bool) {
	s.mu.Lock()
	s.toSD = toSD
	s.mu.Unlock()
}

func (s *AppStoreService) Probe() (*EPMDeviceInfo, error) {
	s.ioMu.Lock()
	defer s.ioMu.Unlock()
	c, err := OpenEPMClient()
	if err != nil {
		s.mu.Lock()
		s.devInfo = EPMDeviceInfo{}
		s.status = "未检测到 ePass WebUSB 设备（请在通行证「设置 → USB」切至 ePass 设备管理）"
		s.mu.Unlock()
		return nil, err
	}
	defer c.Close()

	if err := c.Hello(); err != nil {
		return nil, err
	}
	info, err := c.DevInfo()
	if err != nil {
		return nil, err
	}
	for _, prefix := range []string{"app", "apps"} {
		for _, sd := range []bool{false, true} {
			if sd && !info.SDMounted {
				continue
			}
			path, installed := prefix, info.InstalledFlash
			if sd {
				path = "sd/" + prefix
				installed = info.InstalledSD
			}
			if dirs, e := c.ListDirs(path); e == nil {
				for _, d := range dirs {
					installed[d] = true
				}
			}
		}
	}
	s.mu.Lock()
	s.devInfo = *info
	s.status = fmt.Sprintf("已连接 %s · %s", info.Model, info.Kernel)
	s.mu.Unlock()
	return info, nil
}

func (s *AppStoreService) InstallSelected(onProgress func(int, string, string), onDone func()) {
	s.mu.Lock()
	if s.busy {
		s.mu.Unlock()
		return
	}
	var todo []AppCatalogEntry
	for _, e := range s.catalog {
		if e.Selected {
			todo = append(todo, e)
		}
	}
	toSD := s.toSD
	s.busy = true
	s.mu.Unlock()

	go func() {
		defer func() {
			s.mu.Lock()
			s.busy = false
			s.mu.Unlock()
			_, _ = s.Probe()
			if onDone != nil {
				onDone()
			}
		}()

		if len(todo) == 0 {
			if onProgress != nil {
				onProgress(0, "请先勾选至少一个要安装的应用", "[应用商店] 未勾选任何应用。")
			}
			return
		}
		s.ioMu.Lock()
		defer s.ioMu.Unlock()
		c, err := OpenEPMClient()
		if err != nil {
			if onProgress != nil {
				onProgress(0, "连接 ePass WebUSB 失败", "[应用商店] "+err.Error())
			}
			return
		}
		defer c.Close()
		if err := c.Hello(); err != nil {
			if onProgress != nil {
				onProgress(0, "EPM 握手失败", "[应用商店] "+err.Error())
			}
			return
		}

		info, err := c.DevInfo()
		if err == nil {
			err = compatible(info, toSD)
		}
		if err != nil {
			if onProgress != nil {
				onProgress(0, err.Error(), err.Error())
			}
			return
		}
		for _, app := range todo {
			if app.Manifest.Slug == "usb_cast" && info.CastVer != "112" {
				if onProgress != nil {
					onProgress(0, "请先升级支持副屏 1.1.2 的 GN2 固件", "旧版固件无法加载新版 USB 副屏，请先完成固件更新。")
				}
				return
			}
		}
		for idx, app := range todo {
			pct := idx * 90 / len(todo)
			if onProgress != nil {
				onProgress(pct, "正在安装 "+app.Manifest.Name, app.Manifest.Slug)
			}
			if err := putApp(c, app, toSD); err != nil {
				if onProgress != nil {
					onProgress(pct, "写入失败", err.Error())
				}
				return
			}
		}
		out, err := c.ExecCommand("app reload")
		if err != nil {
			if onProgress != nil {
				onProgress(98, "已写入，热刷新提示", "[应用商店] app reload: "+err.Error())
			}
		} else if onProgress != nil {
			onProgress(100, fmt.Sprintf("已写入 %d 个应用，已请求刷新菜单", len(todo)),
				"[应用商店] 热刷新完成: "+strings.TrimSpace(out))
		}
	}()
}

func (s *AppStoreService) UninstallSelected(onProgress func(int, string, string), onDone func()) {
	s.mu.Lock()
	if s.busy {
		s.mu.Unlock()
		return
	}
	var todo []AppCatalogEntry
	for _, e := range s.catalog {
		if e.Selected {
			todo = append(todo, e)
		}
	}
	toSD := s.toSD
	s.busy = true
	s.mu.Unlock()

	go func() {
		defer func() {
			s.mu.Lock()
			s.busy = false
			s.mu.Unlock()
			_, _ = s.Probe()
			if onDone != nil {
				onDone()
			}
		}()

		if len(todo) == 0 {
			if onProgress != nil {
				onProgress(0, "请先勾选要卸载的应用", "[应用商店] 未勾选任何应用。")
			}
			return
		}
		s.ioMu.Lock()
		defer s.ioMu.Unlock()
		c, err := OpenEPMClient()
		if err != nil {
			if onProgress != nil {
				onProgress(0, "连接 ePass WebUSB 失败", "[应用商店] "+err.Error())
			}
			return
		}
		defer c.Close()
		if err := c.Hello(); err != nil {
			if onProgress != nil {
				onProgress(0, "握手失败", err.Error())
			}
			return
		}
		info, err := c.DevInfo()
		if err == nil {
			err = compatible(info, toSD)
		}
		if err != nil {
			if onProgress != nil {
				onProgress(0, err.Error(), err.Error())
			}
			return
		}

		for idx, app := range todo {
			pct := ((idx + 1) * 90) / len(todo)
			if err := removeApp(c, app.Manifest.Slug, toSD); err != nil {
				if onProgress != nil {
					onProgress(pct, "卸载未完成", err.Error())
				}
				return
			}
			if onProgress != nil {
				onProgress(pct, fmt.Sprintf("已卸载 %s", app.Manifest.Name),
					fmt.Sprintf("[应用商店] 已移除 %s", app.Manifest.Slug))
			}
		}
		out, _ := c.ExecCommand("app reload")
		if onProgress != nil {
			onProgress(100, fmt.Sprintf("已卸载 %d 个应用并释放空间", len(todo)),
				"[应用商店] 热刷新完成: "+strings.TrimSpace(out))
		}
	}()
}

type appFS interface {
	ListDirs(string) ([]string, error)
	PutFile(string, []byte) error
	Mkdir(string) error
	DeletePath(string) error
}

func compatible(d *EPMDeviceInfo, sd bool) error {
	if d == nil || (strings.TrimSuffix(strings.Replace(d.Runtime, "Gunmu-", "INTERTIDAL-", 1), "-GN2") != "INTERTIDAL-LX7P-EPAPP1-GMA11" && strings.TrimSuffix(strings.Replace(d.Runtime, "Gunmu-", "INTERTIDAL-", 1), "-GN2") != "INTERTIDAL-P9P-EPAPP1-GMA11") {
		return fmt.Errorf("请先升级到潮间带 LX7P 或 P9P")
	}
	if sd && !d.SDMounted {
		return fmt.Errorf("TF 卡未挂载")
	}
	if !sd && d.NANDTotalBytes == 0 {
		return fmt.Errorf("板载盘未挂载，请选择 TF 卡")
	}
	return nil
}
func appBase(c appFS, slug string, sd bool) (string, bool, error) {
	root := ""
	if sd {
		root = "sd/"
	}
	dirs := []string{"apps", "app"}
	if slug == "GunmuBili" {
		dirs = []string{"app", "apps"}
	}
	for _, p := range dirs {
		names, err := c.ListDirs(root + p)
		if err != nil {
			continue
		}
		for _, n := range names {
			if strings.EqualFold(n, slug) {
				return root + p, true, nil
			}
		}
	}
	return root + dirs[0], false, nil
}
func putApp(c appFS, a AppCatalogEntry, sd bool) error {
	slug := a.Manifest.Slug
	base, exists, err := appBase(c, slug, sd)
	if err != nil {
		return err
	}
	dir := base + "/" + slug
	if !exists {
		if err := c.Mkdir(base); err != nil {
			return err
		}
		if err := c.Mkdir(dir); err != nil {
			return err
		}
	}
	write := func(name string, b []byte) error { return c.PutFile(dir+"/"+name, b) }
	if slug == "GunmuBili" {
		if len(a.GMAConfig) == 0 || !bytes.HasPrefix(a.EpappBin, []byte("GMA1")) {
			return fmt.Errorf("GMA 无效")
		}
		if err := write("main.gma", a.EpappBin); err != nil {
			return err
		}
		return write("appconfig.json", a.GMAConfig)
	}
	if err := write("icon.png", a.IconPNG); err != nil {
		return err
	}
	if err := write("app.epapp", a.EpappBin); err != nil {
		return err
	}
	return write("manifest.json", a.ManifestJSON)
}
func removeApp(c appFS, slug string, sd bool) error {
	base, found, err := appBase(c, slug, sd)
	if err != nil {
		return err
	}
	if !found {
		return fmt.Errorf("目标盘未找到 %s", slug)
	}
	return c.DeletePath(base + "/" + slug)
}
