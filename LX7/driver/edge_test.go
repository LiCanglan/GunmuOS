package main

import (
	"bytes"
	"fmt"
	"os"
	"runtime"
	"testing"
)

func TestEdges(t *testing.T) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	for _, dim := range [][2]int{{640, 360}, {480, 270}, {320, 180}, {360, 640}, {270, 480}, {180, 320}} {
		w, h := dim[0], dim[1]
		ww, wh, cw := wireGeometry(w, h, 0)
		if ww > wh || cw != (w > h) {
			t.Fatal("axes", dim)
		}
		for ov := 1; ov <= 3; ov++ {
			a, b, r := wireGeometry(w, h, ov)
			if a != w || b != h || r {
				t.Fatal("manual", ov)
			}
		}
		input := make([]byte, w*h*4)
		ref := make([]byte, len(input))
		for y := 0; y < h; y++ {
			for x := 0; x < w; x++ {
				i := 4 * (y*w + x)
				input[i] = byte(x)
				input[i+1] = byte(y)
				input[i+2] = byte(x * y)
				j := i
				if cw {
					j = 4 * (x*h + (h - 1 - y))
				}
				copy(ref[j:j+4], input[i:i+4])
			}
		}
		actual, expected := make([]byte, w*h*3/2), make([]byte, w*h*3/2)
		bgraToNV12(input, ww, wh, actual, cw)
		bgraToNV12(ref, ww, wh, expected, false)
		if !bytes.Equal(actual, expected) {
			t.Fatal("luma/chroma mismatch", dim)
		}
		t.Log(dim, ww, wh, "Y+UV OK")
		if os.Getenv("GN_EDGES") != "1" {
			continue
		}
		clear(input)
		for y := 0; y < h; y++ {
			for x := 0; x < w; x++ {
				if x < 4 || x >= w-4 || y < 4 || y >= h-4 {
					i := (y*w + x) * 4
					input[i] = 255
					input[i+1] = 255
					input[i+2] = 255
				}
			}
		}
		enc, err := NewMFH264Encoder(ww, wh, 60, 5000)
		if err != nil {
			t.Fatal(err)
		}
		var stream []byte
		for k := 0; k < 12; k++ {
			b, e := enc.encodeDesktop(input, cw)
			if e != nil {
				t.Fatal(e)
			}
			stream = append(stream, b...)
		}
		enc.Close()
		if e := os.WriteFile(fmt.Sprintf("edge-%dx%d.h264", w, h), stream, 0600); e != nil {
			t.Fatal(e)
		}
	}
}
