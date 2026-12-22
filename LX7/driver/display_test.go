package main

import (
	"fmt"
	"runtime"
	"testing"
	"time"
)

func TestSelection(t *testing.T) {
	v := CastSource{Virtual: true, MonRect: rect{0, 0, 720, 1280}}
	p := CastSource{IsPrimary: true}
	c := CastService{sources: []CastSource{p, v}}
	if !c.configure(preferences{Mode: "extend", Size: "auto", FPS: 25, Kbps: 1500}) || len(c.sources) != 1 || c.cfg.Width != 360 || c.cfg.BitrateK != 1500 {
		t.Fatal(c.cfg)
	}
	c.sources = []CastSource{p}
	if c.configure(preferences{Mode: "extend"}) {
		t.Fatal("unexpected fallback")
	}
	for _, m := range ListCastSources() {
		if m.IsMonitor {
			fmt.Println(m.Device, m.Virtual, m.MonRect)
		}
	}
}
func TestMFDisplay(t *testing.T) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	for _, r := range [][2]int{{640, 360}, {480, 270}, {320, 180}, {360, 640}, {270, 480}, {180, 320}} {
		w, h := r[0], r[1]
		enc, e := NewMFH264Encoder(w, h, 30, 2500)
		if e != nil {
			t.Error(w, h, e)
			continue
		}
		data := make([]byte, w*h*4)
		n := 0
		start := time.Now()
		for i := 0; i < 35; i++ {
			data[i*4] = 255
			b, e := enc.EncodeBGRA(data)
			if e != nil {
				t.Error(w, h, e)
				break
			}
			if len(b) > 4 {
				n++
			}
		}
		enc.Close()
		t.Log(w, h, n, time.Since(start))
		if n == 0 {
			t.Error("no frames")
		}
	}
}
func TestReuse(t *testing.T) {
	var c EPMClient
	for _, n := range []int{0, 24576, 8, 10, 32768, 20} {
		b := make([]byte, n)
		f := c.epmEncodeFrame(78, 42, b)
		typ, id, size, _, err := epmParseHeader(f)
		if err != nil || typ != 78 || id != 42 || int(size) != n {
			t.Fatal(n)
		}
		c.rxBuf = append(c.rxBuf, f...)
		h, _ := c.readExact(24)
		payload, _ := c.readExact(n)
		if len(h) != 24 || len(payload) != n || len(c.rxBuf) != 0 || c.consumed != 0 {
			t.Fatal(n)
		}
	}
	b := make([]byte, 24576)
	if n := testing.AllocsPerRun(100, func() { c.epmEncodeFrame(78, 4, b) }); n != 0 {
		t.Fatal(n)
	}
}
