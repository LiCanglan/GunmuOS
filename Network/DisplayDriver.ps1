param([ValidateSet('Install','Remove','Check')][string]$Action='Install')
$ErrorActionPreference='Stop'
$src=Join-Path $PSScriptRoot 'VirtualDisplayDriver'
$dest='C:\VirtualDisplayDriver'
$owner=Join-Path $dest 'Gunmu.id'
if($Action -ne 'Check' -and !([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){
 $proc=Start-Process -FilePath "$env:WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" -Verb RunAs -ArgumentList ('-NoProfile -File "'+$PSCommandPath+'" -Action '+$Action) -WindowStyle Hidden -Wait -PassThru
 exit $proc.ExitCode
}
try{
$h=@{'MttVDD.inf'='550D211FE481E74DFE3F9D724ED78BE48B3A9113405965D683D9373E8D672F5D';'MttVDD.dll'='C9CA837F57A98FBD43BC416A7F535A95843626E7759EAF85CF0CD7CE334DBB05';'mttvdd.cat'='08A0093FC9B2E32B287A6F8A77CA4DE0A31830D29FC33D2B13A918DC859468F6'}
function Confirm-DisplayFiles($dir){
 foreach($n in $h.Keys){if((Get-FileHash -LiteralPath (Join-Path $dir $n)).Hash -ne $h[$n]){throw "Driver mismatch $n"}}
 if((Get-AuthenticodeSignature -LiteralPath (Join-Path $dir 'mttvdd.cat')).Status -ne 'Valid'){throw 'Invalid signature'}
}
function Get-GunmuAdapters {
 Get-PnpDevice -Class Display | Where-Object {$_.InstanceId -like 'ROOT\*' -and ($_.HardwareID -contains 'Root\MttVDD' -or $_.HardwareID -contains 'MttVDD')}
}
Confirm-DisplayFiles $src
Add-Type -Path (Join-Path $PSScriptRoot 'Device.cs')
[xml]$xml=Get-Content -LiteralPath (Join-Path $src 'vdd_settings.xml') -Raw -Encoding UTF8
$xml.vdd_settings.global.InnerXml='<g_refresh_rate>60</g_refresh_rate>'
$xml.vdd_settings.resolutions.InnerXml=(@('640x360','360x640','960x540','1280x720','720x1280','1600x900','1920x1080') | ForEach-Object {$w,$y=$_ -split 'x';"<resolution><width>$w</width><height>$y</height><refresh_rate>60</refresh_rate></resolution>"}) -join ''
$xml.vdd_settings.options.HardwareCursor='false'
if($Action -eq 'Check'){Write-Output 'Verified';return}
if($Action -eq 'Remove'){
 $id=Get-Content -LiteralPath $owner -First 1
 if(!$id -or !((Get-GunmuAdapters).InstanceId -contains $id)){throw 'No managed display'}
 & "$env:WINDIR\system32\pnputil.exe" /remove-device $id
 if($LASTEXITCODE){throw "Remove failed $LASTEXITCODE"}
 Remove-Item -LiteralPath $owner
 return
}
if(Get-GunmuAdapters){throw 'MttVDD already installed. Existing configuration preserved.'}
if(Test-Path -LiteralPath $dest){
 if((Test-Path $owner) -or !(Test-Path (Join-Path $dest 'Gunmu.managed')) -or ((Get-Item $dest).Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'C:\VirtualDisplayDriver already exists.'}
 Confirm-DisplayFiles $dest
}else{
 New-Item -ItemType Directory -Path $dest|Out-Null
 foreach($n in $h.Keys){Copy-Item -LiteralPath (Join-Path $src $n) -Destination $dest}
 Confirm-DisplayFiles $dest
 Set-Content (Join-Path $dest 'Gunmu.managed') 'INTERTIDAL Net'
}
$xml.Save((Join-Path $dest 'vdd_settings.xml'))
$result=[GunmuDev]::Add((Join-Path $dest 'MttVDD.inf'))
Set-Content -LiteralPath $owner $result
if($result.Contains('restart')){throw 'Restart required. No automatic restart.'}
}catch{
 if($Action -eq 'Check'){throw}
 Add-Type -AssemblyName System.Windows.Forms
 [Windows.Forms.MessageBox]::Show($_.Exception.Message,'INTERTIDAL Display')|Out-Null
 exit 1
}
