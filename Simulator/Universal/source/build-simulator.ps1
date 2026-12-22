Set-Location -LiteralPath $PSScriptRoot
$venv = if (Test-Path '.venv/Scripts/python.exe') {'.venv'} else {'../console/.venv'}
$py = (Resolve-Path "$venv/Scripts/python.exe").Path
$ErrorActionPreference='Stop'
$zig = if (Test-Path '../zigcc/ziglang/zig.exe') { (Resolve-Path '../zigcc/ziglang/zig.exe').Path } else { (Get-Command zig -ErrorAction SilentlyContinue).Source }
if ($zig) {
    & $zig cc -target x86_64-windows-gnu -O3 -c -o arm_slice.obj arm_slice.c
    if($LASTEXITCODE){throw 'arm_slice.c'}
    & $zig lld-link /dll /noentry /nodefaultlib /out:arm_slice.dll arm_slice.obj
    if($LASTEXITCODE){throw 'arm_slice.dll'}
}
& $py -m PyInstaller --noconfirm  --distpath dist --onefile --windowed --noupx --log-level WARN --name EPASS-USB --icon device.ico --add-binary "arm_slice.dll;." --add-binary "$venv/Lib/site-packages/unicorn/lib/unicorn.dll;unicorn/lib" --add-data "device.ico;." --add-data "legacy_abi.json;." --add-data "rom;rom" --add-data "eco.elf;." --add-data "素材;demo/素材" --hidden-import lz4.block._block --hidden-import unicorn.unicorn_py3.arch.arm --hidden-import fractions --hidden-import av._bundle --hidden-import av.about --hidden-import platform --hidden-import uuid --hidden-import queue --hidden-import traceback --hidden-import concurrent.futures --hidden-import logging.handlers --hidden-import codecs --hidden-import numbers --hidden-import xml.etree.ElementTree --hidden-import decimal --hidden-import json main.py >build.log 2>&1
if($LASTEXITCODE -ne 0){Get-Content build.log -Tail 18;throw 'build'}
Get-Content build.log -Tail 7
Get-Item dist/EPASS-USB.exe |Format-Table Name,Length