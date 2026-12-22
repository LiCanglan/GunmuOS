package main

import (
	"bytes"
	"fmt"
	"os"
	"runtime"
	"syscall"
	"testing"
	"time"
)

func TestHardwareRate(t *testing.T) {
	if os.Getenv("GM_BENCH") != "cast" {
		t.Skip()
	}
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	c, e := OpenEPMClient()
	if e != nil {
		t.Fatal(e)
	}
	defer c.Close()
	if e = c.Hello(); e != nil {
		t.Fatal(e)
	}
	d, e := c.DevInfo()
	if e != nil || d.Runtime != "Gunmu-LX7P-EPAPP1-GMA11-GN2" {
		t.Fatal("runtime")
	}
	timer := syscall.NewLazyDLL("winmm.dll")
	timer.NewProc("timeBeginPeriod").Call(1)
	defer timer.NewProc("timeEndPeriod").Call(1)
	_ = timer
	a, b, e := c.roundtrip(78, nil)
	if e != nil || a != 79 || len(b) < 20 || le.Uint32(b) != gn2 || le.Uint32(b[8:]) != 1 {
		t.Fatal("not cast")
	}
	id, ch := le.Uint32(b[4:]), le.Uint32(b[12:])
	for _, rate := range []int{1000, 3500, 6000} {
		dim := [2]int{640, 360}
		w, h := dim[0], dim[1]
		enc, e := NewMFH264Encoder(w, h, 60, rate)
		if e != nil {
			t.Fatal(e)
		}
		px := make([]byte, w*h*4)
		var stream []byte
		start := time.Now()
		next := start
		wire := start
		total := 0
		raw, _ := os.ReadFile("probe.264")
		aus := bytes.Split(raw, []byte{0, 0, 0, 1, 9})
		n, acks := 0, 0
		for time.Since(start) < 4*time.Second {
			if time.Now().After(next) && len(stream) == 0 {
				for y := 0; y < h; y++ {
					for x := 0; x < w; x++ {
						k := (y*w + x) * 4
						px[k] = byte((x + n*7) * (y/4 + 1) / 16)
						px[k+1] = byte(x + y + n*12)
						px[k+2] = byte((y - n*5) * ((x >> 5) + 1))
					}
				}
				au, err := enc.EncodeBGRA(px)
				if n == 0 && len(au) > 20 {
					fmt.Printf("encoded %x\n", au[:20])
				}
				if os.Getenv("X264") == "1" && len(aus) > 240 {
					au = append([]byte{0, 0, 0, 1, 9}, aus[n%240+1]...)
				}
				if err != nil {
					t.Fatal(err)
				}
				if len(au) > 0 {
					fmtid := uint8(1)
					if os.Getenv("RGB") == "1" {
						fmtid = 2
						au = nil
						px := make([]uint16, 60*64)
						for i := range px {
							px[i] = uint16(n * 111)
						}
						for j := 0; j < dim[0]/160; j++ {
							au = AppendTileRecord(au, uint16(j*60), 20, 60, 64, px)
						}
					}
					hd := EncodeCastHeader(fmtid, 2, 360, 640, uint16(n), uint32(len(au)))
					if fmtid == 1 {
						hd = EncodeCastHeader(fmtid, 2, uint16(w), uint16(h), uint16(n), uint32(len(au)))
					}
					stream = append(hd[:], au...)
					n++
				}
				total += len(stream)
				wire = chargeBytes(wire, time.Now(), len(stream), rate)
				next = next.Add(time.Second / 60)
				if deadline := wire.Add(-50 * time.Millisecond); next.Before(deadline) {
					next = deadline
				}
				if time.Since(next) > time.Second/20 {
					next = time.Now()
				}
			}
			k := min(len(stream), int(le.Uint32(b[16:])), 24576)
			a, b, e = c.roundtrip(78, append(header(gn2, id, 1, ch, 1), stream[:k]...))
			stream = stream[k:]
			if e != nil || a != 79 || len(b) < 20 || le.Uint32(b[4:]) != id {
				t.Fatal("disconnect", e)
			}
			for j := 20; j+8 <= len(b); j += 8 {
				if b[j+2] == 65 && b[j+3] == 1 {
					acks++
				}
			}
			if k == 0 {
				time.Sleep(time.Millisecond)
			}
		}
		fmt.Println("target", rate, "wire kbps", total*8/4000, w, h, "sent", n, "presented", acks, "fps", float64(acks)/time.Since(start).Seconds())
		enc.Close()
		if os.Getenv("X264") == "1" || len(stream) != 0 {
			break
		}
	}
}
