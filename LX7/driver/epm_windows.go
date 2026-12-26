package main

import (
	"bytes"

	"encoding/binary"

	"fmt"
	"hash/crc32"

	"strconv"
	"strings"

	"syscall"
	"unsafe"
)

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

func (c *EPMClient) epmEncodeFrame(msgType uint16, reqID uint32, payload []byte) []byte {
	n := epmHeaderSize + len(payload)
	if cap(c.tx) < n {
		c.tx = make([]byte, max(n, 24640))
	}
	pkt := c.tx[:n]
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
	devHandle syscall.Handle
	usbHandle uintptr
	reqSeq    uint32
	rxBuf     []byte
	tx        []byte
	scratch   [16384]byte
	consumed  int
}

func browserPath(path string) bool {
	return strings.Contains(strings.ToLower(path), "#epass-web-0203#")
}
func browserAttached() bool {
	for _, p := range FindEPMDevicePaths() {
		if browserPath(p) {
			return true
		}
	}
	return false
}
func OpenEPMClient() (*EPMClient, error) {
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
		if browserPath(p) {
			continue
		}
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
	tmp := c.scratch[:]
	for len(c.rxBuf)-c.consumed < need {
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
	copy(out, c.rxBuf[c.consumed:c.consumed+need])
	c.consumed += need
	if c.consumed == len(c.rxBuf) {
		c.rxBuf = c.rxBuf[:0]
		c.consumed = 0
	}
	return out, nil
}

func (c *EPMClient) roundtrip(msgType uint16, payload []byte) (uint16, []byte, error) {
	reqID := c.reqSeq
	c.reqSeq++
	pkt := c.epmEncodeFrame(msgType, reqID, payload)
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
		Runtime:   kv["app"], Model: kv["model"],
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
