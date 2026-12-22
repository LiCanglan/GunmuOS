package main

import (
	"fmt"
	"strings"
	"syscall"
	"unsafe"
)

type pair struct{ Lo, Hi uint32 }
type endpoint struct {
	Adapter  pair
	ID, Mode uint32
}
type path struct {
	Source                                                           endpoint
	SourceFlags                                                      uint32
	Target                                                           endpoint
	Tech, Rotation, Scale, N, D, Scan, Available, TargetFlags, Flags uint32
}
type modeEntry struct {
	Type, ID uint32
	Adapter  pair
	Value    [12]uint32
}
type infoHeader struct {
	Type, Size uint32
	Adapter    pair
	ID         uint32
}
type srcName struct {
	Header infoHeader
	Name   [32]uint16
}
type tgtName struct {
	Header   infoHeader
	Extra    [4]uint32
	Friendly [64]uint16
	Name     [128]uint16
}

func lookup(e endpoint) (string, string) {
	var a srcName
	var b tgtName
	a.Header = infoHeader{1, uint32(unsafe.Sizeof(a)), e.Adapter, e.ID}
	b.Header = infoHeader{2, uint32(unsafe.Sizeof(b)), e.Adapter, e.ID}
	proc := modUser32.NewProc("DisplayConfigGetDeviceInfo")
	proc.Call(uintptr(unsafe.Pointer(&a)))
	proc.Call(uintptr(unsafe.Pointer(&b)))
	return syscall.UTF16ToString(a.Name[:]), syscall.UTF16ToString(b.Name[:])
}
func queryPaths() ([]path, []modeEntry, error) {
	var n, m uint32
	r, _, _ := modUser32.NewProc("GetDisplayConfigBufferSizes").Call(1, uintptr(unsafe.Pointer(&n)), uintptr(unsafe.Pointer(&m)))
	if r != 0 || n == 0 || m == 0 {
		return nil, nil, fmt.Errorf("paths %d", r)
	}
	ps := make([]path, n)
	ms := make([]modeEntry, m+1)
	r, _, _ = modUser32.NewProc("QueryDisplayConfig").Call(1, uintptr(unsafe.Pointer(&n)), uintptr(unsafe.Pointer(&ps[0])), uintptr(unsafe.Pointer(&m)), uintptr(unsafe.Pointer(&ms[0])), 0)
	if r != 0 {
		return nil, nil, fmt.Errorf("display query %d", r)
	}
	return ps[:n], ms[:m], nil
}
func attachPath(name string, mode screenMode) error {
	ps, ms, e := queryPaths()
	if e != nil {
		return e
	}
	var active []path
	var extra path
	for _, p := range ps {
		if p.Flags&1 != 0 {
			active = append(active, p)
			continue
		}
		if p.Available == 0 {
			continue
		}
		src, _ := lookup(p.Source)
		_, dst := lookup(p.Target)
		if strings.EqualFold(src, name) && strings.Contains(strings.ToUpper(dst), "#MTT1337#") {
			extra = p
		}
	}
	if len(active) == 0 || extra.Available == 0 {
		return fmt.Errorf("未找到匹配的副屏路径")
	}
	extra.Flags = 1
	extra.Source.Mode = uint32(len(ms))
	extra.Target.Mode = ^uint32(0)
	extra.N = 60
	extra.D = 1
	extra.Rotation = 1 + mode.Rotate
	ms = append(ms, modeEntry{1, extra.Source.ID, extra.Source.Adapter, [12]uint32{mode.W, mode.H, 4, uint32(mode.X), uint32(mode.Y)}})
	active = append(active, extra)
	proc := modUser32.NewProc("SetDisplayConfig")
	r, _, _ := proc.Call(uintptr(len(active)), uintptr(unsafe.Pointer(&active[0])), uintptr(len(ms)), uintptr(unsafe.Pointer(&ms[0])), 0x20|0x80|0x200|0x400)
	if r == 0 {
		return nil
	}
	for i := range active {
		active[i].Source.Mode = ^uint32(0)
		active[i].Target.Mode = ^uint32(0)
	}
	r, _, _ = proc.Call(uintptr(len(active)), uintptr(unsafe.Pointer(&active[0])), 0, 0, 0x10|0x80|0x2000)
	if r != 0 {
		return fmt.Errorf("连接副屏失败 %d", r)
	}
	return nil
}
