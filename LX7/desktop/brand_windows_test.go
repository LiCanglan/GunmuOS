package main

import (
	"bytes"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

type disk struct {
	files  map[string][]byte
	fail   string
	writes int
}

func (d disk) ListDirs(name string) (out []string, e error) {
	for n := range d.files {
		if strings.HasPrefix(n, name+"/") {
			out = append(out, strings.Split(strings.TrimPrefix(n, name+"/"), "/")[0])
		}
	}
	return
}
func (d disk) Mkdir(s string) error { return nil }
func (d disk) DeletePath(s string) error {
	for k := range d.files {
		if strings.HasPrefix(k, s+"/") {
			delete(d.files, k)
		}
	}
	return nil
}
func (d *disk) PutFile(n string, b []byte) error {
	d.writes++
	if d.fail == "write" {
		return errors.New("USB disconnected")
	}
	d.files[n] = b
	return nil
}
func (d disk) statFile(n string) (int64, error) {
	b, ok := d.files[n]
	if !ok {
		return -1, nil
	}
	return int64(len(b)), nil
}
func (d disk) readRange(n string, i, z int) ([]byte, error) {
	if d.fail == "verify" {
		return nil, nil
	}
	return d.files[n][i : i+z], nil
}
func (d disk) moveFile(a, b string) error {
	if d.fail == "switch" && strings.HasSuffix(a, ".incoming") {
		return fmt.Errorf("rename")
	}
	d.files[b] = d.files[a]
	delete(d.files, a)
	return nil
}
func TestGunmuApps(t *testing.T) {
	cat := LoadAppCatalog()
	d := &disk{files: map[string][]byte{"apps/GunmuBili/.session": []byte("keep")}}
	for _, sd := range []bool{false, true} {
		for _, app := range cat {
			if err := putApp(d, app, sd); err != nil {
				t.Fatal(err)
			}
		}
	}
	if string(d.files["apps/GunmuBili/.session"]) != "keep" || len(d.files["sd/app/GunmuBili/main.gma"]) == 0 || len(d.files["apps/GunmuBili/main.gma"]) == 0 || len(d.files) != 41 {
		t.Fatal("install layout", len(d.files))
	}
	for _, app := range cat {
		if err := removeApp(d, app.Manifest.Slug, true); err != nil {
			t.Fatal(err)
		}
	}
	if len(d.files) != 21 || len(d.files["apps/usb_cast/app.epapp"]) == 0 {
		t.Fatal("cross-drive removal")
	}
	if compatible(&EPMDeviceInfo{NANDTotalBytes: 9000}, false) == nil {
		t.Fatal("old runtime")
	}
}
func TestGunmuLinux(t *testing.T) {
	root := os.Getenv("TEST_ROOT")
	if edition != "LX7P" {
		t.Skip("pure RTOS")
	}
	if root == "" {
		t.Skip("set TEST_ROOT to LX7P release folder")
	}
	for _, sd := range []bool{false, true} {
		name, dest := "linux.gmx", "linux.gmx"
		if sd {
			name, dest = "linux-tf.gmx", "sd/linux-tf.gmx"
		}
		b, e := os.ReadFile(filepath.Join(root, name))
		if e != nil {
			t.Fatal(e)
		}
		for _, fail := range []string{"write", "verify", "switch", "space", "wrong", "p9", "noTF", "backup", "same", "new", ""} {
			info := &EPMDeviceInfo{Runtime: "INTERTIDAL-LX7P-EPAPP1-GMA11", NANDTotalBytes: 80 << 20, NANDFreeBytes: 16 << 20, SDMounted: true, SDFreeBytes: 16 << 20}
			old := []byte("original")
			d := &disk{files: map[string][]byte{dest: old}, fail: fail}
			upload := b
			switch fail {
			case "same":
				d.files[dest] = b
			case "new":
				delete(d.files, dest)
			case "space":
				info.NANDFreeBytes = 0
				info.SDFreeBytes = 0
			case "p9":
				info.Runtime = "INTERTIDAL-P9P-EPAPP1-GMA11"
			case "wrong":
				upload = old
			case "noTF":
				if !sd {
					continue
				}
				info.SDMounted = false
			case "backup":
				d.files[dest+".bak"] = old
			}
			_, err := installLinux(d, info, sd, upload, func(int, string) {})
			if fail == "same" || fail == "new" || fail == "" {
				if err != nil || !bytes.Equal(d.files[dest], b) || fail == "same" && d.writes > 0 || fail == "" && !bytes.Equal(old, d.files[dest+".bak"]) {
					t.Fatal(sd, fail, err)
				}
			} else if err == nil || !bytes.Equal(d.files[dest], old) {
				t.Fatal(sd, fail, err)
			}
		}
	}
}
func TestGunmuKits(t *testing.T) {
	root := os.Getenv("TEST_ROOT")
	if root == "" {
		t.Skip("release test")
	}
	for _, b := range brands {
		pkg, err := bundledFirmware(root, b.Code)
		if err != nil {
			t.Fatal(b, err)
		}
		opts := FlashOptions{FactoryClean: true, Preconfig: true, BoardRev: 1, ScreenType: screenID(b.Code), BootMode: 2}
		if !turboOK(pkg, opts) {
			t.Fatal(b, "missing RFJ1 support")
		}
		if _, _, _, err := pkg.ExtractForSoc(socF1C200S); err != nil {
			t.Fatal(err)
		}
		opts.ScreenType = (opts.ScreenType + 1) % 3
		if turboOK(pkg, opts) {
			t.Fatal("wrong preset")
		}
		if _, err := bundledSD(root, b.Code); err != nil {
			t.Fatal(b, err)
		}
		t.Log(b.Name, pkg.ReleaseTag)
	}
}
func TestGunmuLocalOnly(t *testing.T) {
	host := "127.0.0.1:18000"
	h := localOnly(host, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(200) }))
	for _, origin := range []string{"", "https://example.com", "http://" + host} {
		req := httptest.NewRequest("POST", "http://"+host+"/api/linux/import", nil)
		req.Header.Set("Origin", origin)
		w := httptest.NewRecorder()
		h.ServeHTTP(w, req)
		if (w.Code == 200) != (origin == "http://"+host) {
			t.Fatal(origin, w.Code)
		}
	}
}

func TestIntertidalNames(t *testing.T) {
	cat := LoadAppCatalog()
	if len(cat) != 7 {
		t.Fatal(len(cat))
	}
	for _, a := range cat {
		if len(a.Manifest.Name) < len("潮间带") || a.Manifest.Name[:len("潮间带")] != "潮间带" {
			t.Fatal(a.Manifest.Name)
		}
	}
	for _, rt := range []string{"Gunmu-LX7P-EPAPP1-GMA11-GN2", "INTERTIDAL-LX7P-EPAPP1-GMA11-GN2", "INTERTIDAL-P9P-EPAPP1-GMA11-GN2"} {
		if e := compatible(&EPMDeviceInfo{Runtime: rt, NANDTotalBytes: 1}, false); e != nil {
			t.Fatal(e)
		}
	}
}
