Set-Location -LiteralPath $PSScriptRoot
$py = (Resolve-Path '.venv/Scripts/python.exe').Path
$ErrorActionPreference='Stop'
& $py -m PyInstaller --noconfirm  --distpath dist --onefile --windowed --noupx --log-level WARN --name EPASS-Eco6.2 --icon device.ico --add-binary ".venv/Lib/site-packages/unicorn/lib/unicorn.dll;unicorn/lib" --add-data "device.ico;." --add-data "rom;rom" --add-data "eco.elf;." --add-data "素材;demo/素材" --hidden-import unicorn.unicorn_py3.arch.arm --hidden-import fractions --hidden-import av._bundle --hidden-import av.about --hidden-import platform --hidden-import uuid --hidden-import queue --hidden-import traceback --hidden-import concurrent.futures --hidden-import logging.handlers --hidden-import codecs --hidden-import numbers --hidden-import xml.etree.ElementTree --hidden-import decimal --hidden-import json main.py >build.log 2>&1
if($LASTEXITCODE -ne 0){Get-Content build.log -Tail 18;throw 'build'}
Get-Content build.log -Tail 7
Get-Item dist/EPASS-Eco6.2.exe |Format-Table Name,Length