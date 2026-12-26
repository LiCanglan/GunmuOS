param([switch]$Check)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()
$path=Join-Path $PSScriptRoot 'cast.json'
$p=@{Mode='auto';Size='auto';FPS=60;Kbps=3500;Cursor=$true;Tiles=$false}
if(Test-Path $path){$p=Get-Content $path -Raw -Encoding UTF8|ConvertFrom-Json}
$f=New-Object Windows.Forms.Form
$f.Text='潮间带网络 · 显示来源与分辨率'
$f.ClientSize=New-Object Drawing.Size(454,455)
$f.Font=New-Object Drawing.Font('Microsoft YaHei UI',10)
$f.StartPosition='Manual'
$area=[Windows.Forms.Screen]::PrimaryScreen.WorkingArea
$f.Location=New-Object Drawing.Point(($area.X+[math]::Max(0,[int](($area.Width-$f.Width)/2))),($area.Y+[math]::Max(0,[int](($area.Height-$f.Height)/2))))
$f.ShowInTaskbar=$true
$f.Add_Shown({$f.TopMost=$true;$f.Activate();$f.BringToFront();$f.TopMost=$false})
$f.FormBorderStyle='FixedDialog'
$f.MaximizeBox=$false
function New-Field($type,$text,$x,$y,$w,$h=32){
 $c=New-Object ("Windows.Forms."+$type)
 $c.Text=$text
 $c.SetBounds($x,$y,$w,$h)
 $f.Controls.Add($c)
 return $c
}
function New-Choice($title,$y,$list,$val){
 $null=New-Field Label $title 24 ($y+3) 135
 $c=New-Field ComboBox '' 165 $y 261
 $c.DropDownStyle='DropDownList'
 foreach($i in $list){$null=$c.Items.Add([string]$i)}
 $c.SelectedIndex=[math]::Max(0,$c.Items.IndexOf([string]$val))
 return $c
}
$names=@('自动按需接入副屏','只用扩展屏','镜像主屏')
$keys=@('auto','extend','primary')
$mode=New-Choice '显示来源' 23 $names $names[[array]::IndexOf($keys,$p.Mode)]
$size=New-Choice '传输分辨率' 72 @('auto','640x360','480x270','320x180','360x640','270x480','180x320') $p.Size
$fps=New-Choice '目标帧率' 121 @(15,20,24,25,30,40,50,60) $p.FPS
$null=New-Field Label '码率  kbps' 24 173 130
$rate=New-Field NumericUpDown '' 165 170 261
$rate.Maximum=12000
$rate.Minimum=500
$rate.Increment=250
$rate.Value=$p.Kbps
$cursor=New-Field CheckBox '显示鼠标' 24 210 128
$cursor.Checked=$p.Cursor
$tiles=New-Field CheckBox '仅用 RGB565 兼容模式' 165 210 260
$tiles.Checked=$p.Tiles


$null=New-Field Label 'auto 跟随屏幕方向。兼容模式按面板分辨率传输，动态码率允许短时突发。码率和帧率立即生效。修改其他选项后，请重新打开副屏。

Windows 显示设置中可选择扩展、排列和桌面分辨率。' 24 258 404 126
$win=New-Field Button 'Windows 显示设置' 24 392 199 42
$win.Add_Click({Start-Process 'ms-settings:display'})
$save=New-Field Button '保存设置' 239 392 187 42
$save.Add_Click({
 $data=@{Mode=$keys[$mode.SelectedIndex];Size=$size.Text;FPS=[int]$fps.Text;Kbps=[int]$rate.Value;Cursor=$cursor.Checked;Tiles=$tiles.Checked}|ConvertTo-Json
 $temp=Join-Path $PSScriptRoot 'cast.new'
 [IO.File]::WriteAllText($temp,$data)
 [IO.File]::Copy($temp,$path,$true);[IO.File]::Delete($temp)
 $f.Close()
})
if($Check){Write-Output "$($mode.Text) $($size.Text) $($fps.Text) $($rate.Value)";return}
$null=$f.ShowDialog()
