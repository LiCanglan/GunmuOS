package main

import (
	"encoding/binary"
)

// Constants mirroring port/epass_apps/pcmon_proto.h and cast_proto.h
const (
	DefaultDeviceIP = "192.168.7.1"
	CastTCPPort     = 9000
	PCMonUDPPort    = 9001
	TunnelTCPPort   = 9002

	PCMonPktSize      = 128
	PCMonProtoVer     = 1
	PCMonFlagCPUTemp  = 1 << 0
	PCMonFlagGPU      = 1 << 1
	PCMonFlagGPUTemp  = 1 << 2
	PCMonFlagVRAM     = 1 << 3
	PCMonFlagGPUPower = 1 << 4

	CastHdrSize       = 16
	CastFmtH264       = 1
	CastFmtRGB565Tile = 2
	CastFmtPing       = 0xFE
	CastFlagKeyframe  = 1 << 0
	CastFlagLandscape = 1 << 1
	CastTileCodecRaw  = 0
	CastTileCodecRLE  = 1

	CastCtrlSize        = 8
	CastActToggleOrient = 1
	CastActNextSource   = 2
	CastActTogglePause  = 3
	CastActExit         = 4
)

type PCMonPacket struct {
	Flags         uint8
	Seq           uint16
	CPUPctX10     uint16
	CPUFreqMHz    uint16
	CPUTempX10    int16
	GPUPctX10     uint16
	GPUTempX10    int16
	GPUPowerX10   uint16
	VRAMUsedMB    uint32
	VRAMTotalMB   uint32
	RAMUsedMB     uint32
	RAMTotalMB    uint32
	NetRxKBps     uint32
	NetTxKBps     uint32
	DiskReadKBps  uint32
	DiskWriteKBps uint32
	UptimeSec     uint32
	HH, MM, SS    uint8
	HostName      string
	GPUName       string
}

func crc16CCITT(data []byte) uint16 {
	crc := uint16(0xFFFF)
	for _, b := range data {
		crc ^= uint16(b) << 8
		for i := 0; i < 8; i++ {
			if crc&0x8000 != 0 {
				crc = (crc << 1) ^ 0x1021
			} else {
				crc <<= 1
			}
		}
	}
	return crc
}

func EncodePCMonPacket(p *PCMonPacket) [PCMonPktSize]byte {
	var buf [PCMonPktSize]byte
	copy(buf[0:4], "PCM1")
	buf[4] = PCMonProtoVer
	buf[5] = p.Flags
	binary.LittleEndian.PutUint16(buf[6:8], p.Seq)
	binary.LittleEndian.PutUint16(buf[8:10], p.CPUPctX10)
	binary.LittleEndian.PutUint16(buf[10:12], p.CPUFreqMHz)
	binary.LittleEndian.PutUint16(buf[12:14], uint16(p.CPUTempX10))
	binary.LittleEndian.PutUint16(buf[14:16], p.GPUPctX10)
	binary.LittleEndian.PutUint16(buf[16:18], uint16(p.GPUTempX10))
	binary.LittleEndian.PutUint16(buf[18:20], p.GPUPowerX10)
	binary.LittleEndian.PutUint32(buf[20:24], p.VRAMUsedMB)
	binary.LittleEndian.PutUint32(buf[24:28], p.VRAMTotalMB)
	binary.LittleEndian.PutUint32(buf[28:32], p.RAMUsedMB)
	binary.LittleEndian.PutUint32(buf[32:36], p.RAMTotalMB)
	binary.LittleEndian.PutUint32(buf[36:40], p.NetRxKBps)
	binary.LittleEndian.PutUint32(buf[40:44], p.NetTxKBps)
	binary.LittleEndian.PutUint32(buf[44:48], p.DiskReadKBps)
	binary.LittleEndian.PutUint32(buf[48:52], p.DiskWriteKBps)
	binary.LittleEndian.PutUint32(buf[52:56], p.UptimeSec)
	buf[56] = p.HH
	buf[57] = p.MM
	buf[58] = p.SS

	hn := []byte(p.HostName)
	if len(hn) > 23 {
		hn = hn[:23]
	}
	copy(buf[60:84], hn)

	gn := []byte(p.GPUName)
	if len(gn) > 35 {
		gn = gn[:35]
	}
	copy(buf[84:120], gn)

	crc := crc16CCITT(buf[:124])
	binary.LittleEndian.PutUint16(buf[124:126], crc)
	return buf
}

func EncodeCastHeader(format, flags uint8, width, height, seq uint16, payloadLen uint32) [CastHdrSize]byte {
	var h [CastHdrSize]byte
	copy(h[0:4], "CAST")
	h[4] = format
	h[5] = flags
	binary.LittleEndian.PutUint16(h[6:8], width)
	binary.LittleEndian.PutUint16(h[8:10], height)
	binary.LittleEndian.PutUint16(h[10:12], seq)
	binary.LittleEndian.PutUint32(h[12:16], payloadLen)
	return h
}

// EncodeRLE565 encodes RGB565 pixels using the RLE565 token format defined in cast_proto.h.
func EncodeRLE565(pixels []uint16) []byte {
	n := len(pixels)
	out := make([]byte, 0, n)
	i := 0
	for i < n {
		// Check for repeat run of >= 3 identical pixels
		runLen := 1
		for i+runLen < n && runLen < 128 && pixels[i+runLen] == pixels[i] {
			runLen++
		}
		if runLen >= 3 {
			out = append(out, byte(0x80|(runLen-1)))
			out = append(out, byte(pixels[i]&0xFF), byte(pixels[i]>>8))
			i += runLen
			continue
		}
		// Literal run up to 128 pixels until a repeat run of >= 3 begins
		litStart := i
		for i < n && (i-litStart) < 128 {
			if i+2 < n && pixels[i] == pixels[i+1] && pixels[i] == pixels[i+2] {
				break
			}
			i++
		}
		litLen := i - litStart
		if litLen == 0 {
			litLen = 1
			i++
		}
		out = append(out, byte(litLen-1))
		for k := litStart; k < litStart+litLen; k++ {
			out = append(out, byte(pixels[k]&0xFF), byte(pixels[k]>>8))
		}
	}
	return out
}

func AppendTileRecord(dst []byte, x, y, w, h uint16, pixels []uint16) []byte {
	rle := EncodeRLE565(pixels)
	rawBytes := len(pixels) * 2
	codec := uint8(CastTileCodecRLE)
	data := rle
	if len(rle) >= rawBytes {
		codec = CastTileCodecRaw
		data = make([]byte, rawBytes)
		for i, px := range pixels {
			data[i*2] = byte(px & 0xFF)
			data[i*2+1] = byte(px >> 8)
		}
	}
	var hdr [12]byte
	binary.LittleEndian.PutUint16(hdr[0:2], x)
	binary.LittleEndian.PutUint16(hdr[2:4], y)
	binary.LittleEndian.PutUint16(hdr[4:6], w)
	binary.LittleEndian.PutUint16(hdr[6:8], h)
	hdr[8] = codec
	hdr[9] = 0
	binary.LittleEndian.PutUint16(hdr[10:12], uint16(len(data)))
	dst = append(dst, hdr[:]...)
	dst = append(dst, data...)
	return dst
}

// ---------- Zero-Config, Zero-Firewall REVERSE Outbound TCP Tunnel ----------
// PC dials OUTBOUND to 192.168.7.1:9002 so Windows Defender Firewall NEVER
// blocks inbound connections, NEVER prompts UAC, and NEVER needs ICS!
