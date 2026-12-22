package main

import (
	"fmt"
	"os"
	"syscall"
	"testing"
	"unsafe"
)

func TestOwn(t *testing.T) {
	var m screenMode
	if unsafe.Sizeof(m) != 220 || unsafe.Offsetof(m.W) != 172 || unsafe.Offsetof(m.Hz) != 184 {
		t.Fatal("ABI", unsafe.Sizeof(m))
	}
	d, edge, ok := findScreen()
	t.Log(ownID(), ok, edge, syscall.UTF16ToString(d.ID[:]), d.Flags)
	if ok && d.Flags&1 != 0 {
		m, _ = queryMode(syscall.UTF16ToString(d.Name[:]), ^uint32(0))
		fmt.Println(m.X, m.Y, m.W, m.H, m.Hz)
	}
}
func TestLayout(t *testing.T) {
	v := os.Getenv("GN_DISPLAY_TEST")
	if v != "attach" && v != "detach" {
		t.Skip()
	}
	if e := switchScreen(v == "attach"); e != nil {
		t.Fatal(e)
	}
	TestOwn(t)
}
func TestPaths(t *testing.T) {
	ps, _, e := queryPaths()
	if e != nil {
		t.Fatal(e)
	}
	for _, p := range ps {
		if p.Available != 0 {
			a, _ := lookup(p.Source)
			_, b := lookup(p.Target)
			fmt.Println(a, b[:min(20, len(b))], p.Flags)
		}
	}
}
