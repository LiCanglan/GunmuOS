package main

import (
	"image"
	"image/png"
	"os"
	"path/filepath"
	"runtime"
	"testing"
	"unsafe"
)

func TestSelectorUI(t *testing.T) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	dir := os.Getenv("TEST_ROOT")
	if dir == "" {
		t.Skip("set TEST_ROOT for staged package")
	}
	for _, dpi := range []int32{96, 144, 192} {
		a := &AppState{dpi: dpi, progressStage: "就绪 · 已加载屏幕预设"}
		a.rebuildFonts()
		w, h := a.sc(860), a.sc(660)
		dc, _, _ := procCreateCompatDC.Call(0)
		var info [10]uint32
		info[0] = 40
		info[1] = uint32(w)
		info[2] = uint32(-h)
		info[3] = 1 | (32 << 16)
		var pp unsafe.Pointer
		bm, _, _ := modGdi32.NewProc("CreateDIBSection").Call(dc, uintptr(unsafe.Pointer(&info[0])), 0, uintptr(unsafe.Pointer(&pp)), 0, 0)
		if bm == 0 || pp == nil {
			t.Fatal("DIB")
		}
		old, _, _ := procSelectObject.Call(dc, bm)
		a.selectBrand(dir, "HSD", false)
		a.selectBrand(dir, "HSD", true)
		for _, sd := range []bool{false, true} {
			if sd {
				a.activeTab = 1
			}
			for _, code := range []string{"WANG", "BOE", "HSD"} {
				a.drawContent(dc, rect{0, 0, w, h})
				hit := false
				for _, r := range a.hits {
					if r.id != "brand_"+code {
						continue
					}
					id, enabled := a.hitTest((r.r.Left+r.r.Right)/2, (r.r.Top+r.r.Bottom)/2)
					if !enabled || id != r.id {
						t.Fatal(id)
					}
					hit = true
					a.onClick(id)
					break
				}
				if !hit {
					t.Fatal("missing hit", code)
				}
				if sd {
					if a.sdImg == nil || a.sdImg.FWTag != tfTag+code || a.sdBrand != code {
						t.Fatal(code, a.sdErr)
					}
				} else if a.fwPkg == nil || a.fwPkg.ReleaseTag != bundleTag+code || a.fwBrand != code {
					t.Fatal(code, a.fwErr)
				}
			}
			a.drawContent(dc, rect{0, 0, w, h})
			if dpi == 96 {
				modGdi32.NewProc("GdiFlush").Call()
				out := image.NewRGBA(image.Rect(0, 0, int(w), int(a.sc(486))))
				b := unsafe.Slice((*byte)(pp), int(w*h*4))
				for i := 0; i < len(out.Pix); i += 4 {
					out.Pix[i], out.Pix[i+1], out.Pix[i+2], out.Pix[i+3] = b[i+2], b[i+1], b[i], 255
				}
				name := "flasher"
				if sd {
					name = "flasher-tf"
				}
				f, err := os.Create(filepath.Join(os.Getenv("IMAGES"), name+".png"))
				if err != nil {
					t.Fatal(err)
				}
				if err = png.Encode(f, out); err != nil {
					t.Fatal(err)
				}
				f.Close()
			}
			a.busy = true
			a.drawContent(dc, rect{0, 0, w, h})
			for _, r := range a.hits {
				if r.id == "brand_BOE" && r.hand {
					t.Fatal("unlocked")
				}
			}
			a.onClick("brand_WANG")
			if a.sdBrand != "HSD" || a.fwBrand != "HSD" {
				t.Fatal("busy change")
			}
			a.busy = false
			a.selectBrand(t.TempDir(), "BOE", sd)
			if sd && a.sdImg != nil || !sd && a.fwPkg != nil {
				t.Fatal("stale package")
			}
			a.selectBrand(dir, "HSD", sd)
		}
		procSelectObject.Call(dc, old)
		procDeleteObject.Call(bm)
		procDeleteDC.Call(dc)
		t.Log("Windows selector PASS", dpi, "DPI, both tabs, brand hit targets, busy lock and missing package")
	}
}
