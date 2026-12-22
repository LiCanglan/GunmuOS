package main

import (
	"os"
	"path/filepath"
	"syscall"
)

const srcCopy = 0x00CC0020

var (
	modUser32            = syscall.NewLazyDLL("user32.dll")
	procGetSystemMetrics = modUser32.NewProc("GetSystemMetrics")
	modGdi32             = syscall.NewLazyDLL("gdi32.dll")
	procCreateCompatDC   = modGdi32.NewProc("CreateCompatibleDC")
	procSelectObject     = modGdi32.NewProc("SelectObject")
	procBitBlt           = modGdi32.NewProc("BitBlt")
	procDeleteDC         = modGdi32.NewProc("DeleteDC")
	procDeleteObject     = modGdi32.NewProc("DeleteObject")
)

type rect struct {
	Left, Top, Right, Bottom int32
}

func exeDir() string { p, _ := os.Executable(); return filepath.Dir(p) }
