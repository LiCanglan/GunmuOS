package main

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
)

func shortcut(dest string, remove bool) error {
	const script = `
$ErrorActionPreference='Stop'
$path=Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) '潮间带网络.lnk'
$w=New-Object -ComObject WScript.Shell
$s=$w.CreateShortcut($path)
$legacy=Join-Path $env:LOCALAPPDATA 'GunmuOS\Network\GunmuNet.exe'
if((Test-Path -LiteralPath $path) -and $s.TargetPath -ne $env:GM_NET_DEST -and $s.TargetPath -ne $legacy){if($env:GM_NET_REMOVE -eq 'true'){exit};throw 'Shortcut already in use'}
if($env:GM_NET_REMOVE -eq 'true'){
 if(Test-Path -LiteralPath $path){Remove-Item -LiteralPath $path}
}else{
 $s.TargetPath=$env:GM_NET_DEST
 $s.Arguments=''
 $s.WorkingDirectory=Split-Path -Parent $env:GM_NET_DEST
 $s.Description='启动潮间带网络或打开显示设置'
 $s.Save()
}
`
	cmd := exec.Command(filepath.Join(os.Getenv("SystemRoot"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe"), "-NoProfile", "-NonInteractive", "-Command", script)
	cmd.Env = append(os.Environ(), "GM_NET_DEST="+dest, fmt.Sprintf("GM_NET_REMOVE=%t", remove))
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: 0x08000000}
	if err := cmd.Run(); err != nil {
		return fmt.Errorf("无法更新桌面快捷方式，请检查同名文件和桌面权限。%w", err)
	}
	return nil
}
