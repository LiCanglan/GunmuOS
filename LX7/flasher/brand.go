package main

import (
	"fmt"
	"path/filepath"
)

type screenBrand struct{ Code, Name, Folder string }

var brands = []screenBrand{
	{"HSD", "瀚彩 HSD", "2-HSD"},
	{"WANG", "老王 WANG", "1-WANG"},
	{"BOE", "京东方 BOE", "3-BOE"},
}

const tfTag = "GunmuOS7-LX7-TF-"
const bundleTag = "GunmuOS-7.0-LX7-"

func brandFor(code string) (screenBrand, bool) {
	for _, v := range brands {
		if v.Code == code {
			return v, true
		}
	}
	return screenBrand{}, false
}
func brandName(code string) string {
	if b, ok := brandFor(code); ok {
		return b.Name
	}
	return "手动文件"
}
func (b screenBrand) file(dir string, sd bool) string {
	if !sd && b.Code == "HSD" {
		return filepath.Join(dir, "epass-universal.epu")
	}
	ext := ".epu"
	if sd {
		ext = ".img.zip"
	}
	return filepath.Join(dir, "Screens", b.Folder, "GunmuOS-LX7-"+b.Code+ext)
}
func bundledFirmware(dir, code string) (*FirmwarePackage, error) {
	b, ok := brandFor(code)
	if !ok {
		return nil, fmt.Errorf("屏幕型号无效")
	}
	pkg, err := LoadFirmwarePackage(b.file(dir, false))
	if err != nil {
		return nil, err
	}
	tag := bundleTag + code
	spl, bl, fw, err := pkg.ExtractForSoc(0x166300)
	if err != nil || !pkg.IsEPU || len(pkg.Entries) != 1 || len(spl) == 0 || len(bl) < 64 || len(fw) < 64 ||
		pkg.ReleaseTag != tag || cstr(fw[32:64]) != tag || cstr(bl[32:64]) != "Bootloader-"+tag {
		return nil, fmt.Errorf("%s 的固件与屏幕不符，请重新解压完整刷写包", b.Name)
	}
	return pkg, nil
}
func bundledSD(dir, code string) (*SDImageInfo, error) {
	b, ok := brandFor(code)
	if !ok {
		return nil, fmt.Errorf("屏幕型号无效")
	}
	img, err := InspectSDImage(b.file(dir, true))
	if err != nil {
		return nil, err
	}
	tag := tfTag + code
	if !img.HasBL || img.FWTag != tag || img.BLTag != "Bootloader-"+tag || img.Clusters < 65525 || img.SizeBytes != 524*1024*1024 {
		return nil, fmt.Errorf("%s 的制卡镜像与屏幕不符，请重新解压完整刷写包", b.Name)
	}
	return img, nil
}
