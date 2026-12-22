package main

import (
	"os"
	"path/filepath"
	"runtime"
	"testing"
	"time"
)

func TestBitrate(t *testing.T) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	px := make([]byte, 640*360*4)
	prev := 0
	for _, rate := range []int{1000, 3500, 6000} {
		e, err := NewMFH264Encoder(640, 360, 60, rate)
		if err != nil {
			t.Fatal(err)
		}
		n := 0
		start := time.Now()
		wire := start
		for f := 0; f < 180; f++ {
			for i := 0; i < 640*360; i++ {
				x := i % 640
				y := i / 640
				px[i*4] = byte((x + f*7) * (y/4 + 1) / 16)
				px[i*4+1] = byte(x + y + f*12)
				px[i*4+2] = byte((y - f*5) * ((x >> 5) + 1))
			}
			au, err := e.EncodeBGRA(px)
			if err != nil {
				t.Fatal(err)
			}
			n += len(au)
			wire = chargeBytes(wire, start.Add(time.Duration(f)*time.Second/60), len(au), rate)
		}
		e.Close()
		t.Log("target", rate, "kbps, encoded", n*8/3000, "kbps")
		actual := int(float64(n) * 8 / 1000 / wire.Sub(start).Seconds())
		t.Log("paced kbps", actual)
		if actual > rate+1 || actual <= prev {
			t.Error("bitrate did not increase")
		}
		prev = actual
	}
}
func TestShortcut(t *testing.T) {
	if os.Getenv("GM_LINK") != "create" {
		t.Skip()
	}
	dst := filepath.Join(os.Getenv("LOCALAPPDATA"), "GunmuOS", "Network", "GunmuNet.exe")
	if err := shortcut(dst, false); err != nil {
		t.Fatal(err)
	}
}
