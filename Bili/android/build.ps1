$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
Set-Location $PSScriptRoot
$bt='tools/android-15'
$p='tools/android-35/android.jar'
$apk='build/GunmuBridge-1.3.apk'
New-Item -ItemType Directory -Force -Path build/classes,build/dex,build/gen |Out-Null
& "$bt/aapt2.exe" compile --dir res -o build/res.zip
& "$bt/aapt2.exe" link -I $p --manifest AndroidManifest.xml --java build/gen -o build/base.apk build/res.zip
javac --release 8 -encoding UTF-8 -cp $p -d build/classes src/MainActivity.java src/Bridge.java src/Relay.java build/gen/os/gunmu/usb/R.java
jar cf build/app.jar -C build/classes .
java -cp "$bt/lib/d8.jar" com.android.tools.r8.D8 --lib $p --min-api 26 --output build/dex build/app.jar
py -3.12 -c "import zipfile; z=zipfile.ZipFile('build/base.apk','a',8); z.write('build/dex/classes.dex','classes.dex');z.close()"
& "$bt/zipalign.exe" -f 4 build/base.apk build/aligned.apk
$dir=Join-Path $HOME '.android/gunmu_bridge'
New-Item -ItemType Directory -Path $dir -Force|Out-Null
$ks="$dir/release.p12"
if(!(Test-Path "$dir/pass.xml")){
    $raw=[Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(36))
    ConvertTo-SecureString $raw -AsPlainText -Force|Export-Clixml "$dir/pass.xml"
}
$env:GM_KS_PASS=([System.Net.NetworkCredential]::new('',(Import-Clixml "$dir/pass.xml"))).Password
try {
 if(!(Test-Path $ks)){
    keytool -genkeypair -keystore $ks -alias gunmu -keyalg RSA -keysize 3072 -validity 10000 -dname 'CN=Gunmu USB Bridge' -storepass:env GM_KS_PASS
 }
 java -jar "$bt/lib/apksigner.jar" sign --ks $ks --ks-pass env:GM_KS_PASS --ks-key-alias gunmu --out $apk build/aligned.apk
} finally {Remove-Item Env:GM_KS_PASS}
java -jar "$bt/lib/apksigner.jar" verify --verbose $apk
& "$bt/aapt2.exe" dump badging $apk|Select-String -Pattern "package:|sdkVersion|launchable-activity"
