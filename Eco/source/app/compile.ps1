param([string]$Zig='zig')
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
foreach($unit in 'type','tune','ui','meter','panel','display','ticks'){
    & $Zig cc -target arm-freestanding-eabi -mcpu=arm926ej_s -marm -Oz -fno-stack-protector -fno-sanitize=all -ffreestanding -fno-unwind-tables -fno-asynchronous-unwind-tables -fno-pic -c "$unit.c" -o "$unit.o"
    if($LASTEXITCODE){throw $unit}
}
& $Zig ld.lld -T link.ld -o core.elf type.o tune.o ui.o meter.o panel.o display.o ticks.o
if($LASTEXITCODE){throw 'link'}
