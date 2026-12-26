package main

import (
	"bytes"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

type linuxFS interface {
	PutFile(string, []byte) error
	statFile(string) (int64, error)
	readRange(string, int, int) ([]byte, error)
	moveFile(string, string) error
}

func (c *EPMClient) statFile(name string) (int64, error) {
	_, b, e := c.roundtrip(epmMsgFileStat, epmEncodeKV([]epmKV{{"path", name}}))
	if e != nil {
		if strings.Contains(e.Error(), "stat failed: not found") {
			return -1, nil
		}
		return 0, e
	}
	kv, e := epmDecodeKV(b)
	if e != nil {
		return 0, e
	}
	if kv["type"] != "file" {
		return 0, fmt.Errorf("%s 不是普通文件", name)
	}
	return strconv.ParseInt(kv["size"], 10, 64)
}
func (c *EPMClient) readRange(name string, off, n int) ([]byte, error) {
	_, b, e := c.roundtrip(epmMsgFileGet, epmEncodeKV([]epmKV{{"path", name}, {"offset", strconv.Itoa(off)}, {"length", strconv.Itoa(n)}}))
	return b, e
}
func (c *EPMClient) moveFile(from, to string) error {
	_, _, e := c.roundtrip(epmMsgFileRename, epmEncodeKV([]epmKV{{"from", from}, {"to", to}}))
	return e
}

func matchLinux(c linuxFS, name string, b []byte, progress func(int)) (bool, error) {
	size, err := c.statFile(name)
	if err != nil || size != int64(len(b)) {
		return false, err
	}
	for i := 0; i < len(b); i += 32768 {
		end := min(i+32768, len(b))
		data, err := c.readRange(name, i, end-i)
		if err != nil {
			return false, err
		}
		if !bytes.Equal(data, b[i:end]) {
			return false, nil
		}
		progress(end * 100 / len(b))
	}
	return true, nil
}
func installLinux(c linuxFS, d *EPMDeviceInfo, sd bool, b []byte, progress func(int, string)) (string, error) {
	if edition != "LX7P" || d == nil || strings.TrimSuffix(d.Runtime, "-GN2") != "INTERTIDAL-LX7P-EPAPP1-GMA11" {
		return "", fmt.Errorf("请先升级至潮间带新版 LX7P 固件，再导入配套 Linux")
	}
	if err := compatible(d, sd); err != nil {
		return "", err
	}
	dest, space, digest := "linux.gmx", d.NANDFreeBytes, "680843e49b886c87150340bc0cb2d5d690f9332e966af4ced166685e657f443c"
	if sd {
		dest, space, digest = "sd/linux-tf.gmx", d.SDFreeBytes, "142c94977ae86c32420f58482589cf5e5acdebb0cde1b3130c15186bab336a74"
	}
	if sha256Hex(b) != digest {
		return "", fmt.Errorf("组件与目标盘不匹配，请重新解压 LX7P 完整包")
	}
	size, err := c.statFile(dest)
	if err != nil {
		return "", err
	}
	if size >= 0 {
		same, e := matchLinux(c, dest, b, func(v int) { progress(v/5, "正在核对已有组件") })
		if e != nil {
			return "", e
		}
		if same {
			return "组件已是相同版本，未重复写入", nil
		}
		if old, e := c.statFile(dest + ".bak"); e != nil {
			return "", e
		} else if old >= 0 {
			return "", fmt.Errorf("请先移走已有备份 %s.bak", dest)
		}
	}
	if space < uint64(len(b))+65536 {
		return "", fmt.Errorf("目标盘可用空间不足，至少需要 4 MiB")
	}
	tmp := dest + ".incoming"
	progress(24, "正在上传 "+dest)
	if err := c.PutFile(tmp, b); err != nil {
		return "", err
	}
	ok, err := matchLinux(c, tmp, b, func(v int) { progress(60+v*37/100, "正在逐字节回读 "+dest) })
	if err != nil {
		return "", err
	}
	if !ok {
		return "", fmt.Errorf("回读不一致，未替换原组件")
	}
	note := "已导入并回读 " + dest
	if size >= 0 {
		if err := c.moveFile(dest, dest+".bak"); err != nil {
			return "", err
		}
		note += "，旧文件已保留为 " + dest + ".bak"
	}
	if err := c.moveFile(tmp, dest); err != nil {
		if size >= 0 {
			if restore := c.moveFile(dest+".bak", dest); restore != nil {
				return "", fmt.Errorf("恢复失败，原组件保留在 %s.bak，%v", dest, restore)
			}
		}
		return "", err
	}
	return note, nil
}
func (a *AppState) importLinux(w http.ResponseWriter, r *http.Request) {
	var req struct{ SD bool }
	readJSON(r, &req)
	a.mu.Lock()
	if a.busy || a.batchActive || edition != "LX7P" {
		a.mu.Unlock()
		writeJSON(w, map[string]any{"error": "需要 LX7P，请等待当前任务结束"})
		return
	}
	a.busy = true
	a.mu.Unlock()
	go func() {
		defer func() { a.mu.Lock(); a.busy = false; a.mu.Unlock() }()
		a.appStore.ioMu.Lock()
		defer a.appStore.ioMu.Unlock()
		run := func() (string, error) {
			file := "linux.gmx"
			if req.SD {
				file = "linux-tf.gmx"
			}
			b, e := os.ReadFile(filepath.Join(exeDir(), file))
			if e != nil {
				return "", e
			}
			c, e := OpenEPMClient()
			if e != nil {
				return "", e
			}
			defer c.Close()
			if e = c.Hello(); e != nil {
				return "", e
			}
			d, e := c.DevInfo()
			if e != nil {
				return "", e
			}
			return installLinux(c, d, req.SD, b, func(v int, msg string) { a.setProgress(v, msg, "") })
		}
		note, e := run()
		if e != nil {
			a.setProgress(0, "Linux 导入失败 · "+e.Error(), e.Error())
			return
		}
		a.setProgress(100, note, note)
	}()
	writeJSON(w, map[string]any{"message": "正在核对设备与 Linux 组件"})
}
