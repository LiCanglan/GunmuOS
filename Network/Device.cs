using System;
using System.Text;
using System.ComponentModel;
using System.Runtime.InteropServices;
public static class GunmuDev {
 [StructLayout(LayoutKind.Sequential)] struct Info {public int cb;public Guid guid;public uint dev;public IntPtr reserved;}
 [DllImport("setupapi.dll",SetLastError=true)]static extern IntPtr SetupDiCreateDeviceInfoList(ref Guid c,IntPtr p);
 [DllImport("setupapi.dll",CharSet=CharSet.Unicode,SetLastError=true)]static extern bool SetupDiCreateDeviceInfoW(IntPtr set,string name,ref Guid c,string desc,IntPtr p,int flags,ref Info d);
 [DllImport("setupapi.dll",CharSet=CharSet.Unicode,SetLastError=true)]static extern bool SetupDiSetDeviceRegistryPropertyW(IntPtr set,ref Info d,int prop,byte[] val,int len);
 [DllImport("setupapi.dll",SetLastError=true)]static extern bool SetupDiCallClassInstaller(int mode,IntPtr set,ref Info d);
 [DllImport("setupapi.dll")]static extern bool SetupDiDestroyDeviceInfoList(IntPtr s);
 [DllImport("setupapi.dll",CharSet=CharSet.Unicode,SetLastError=true)]static extern bool SetupDiGetDeviceInstanceIdW(IntPtr s,ref Info d,StringBuilder text,int size,out int need);
 [DllImport("newdev.dll",CharSet=CharSet.Unicode,SetLastError=true)]static extern bool UpdateDriverForPlugAndPlayDevicesW(IntPtr p,string hw,string inf,int flags,out bool reboot);
 static void Must(bool ok){if(!ok)throw new Win32Exception(Marshal.GetLastWin32Error());}
 public static string Add(string inf) {
 Guid g=new Guid("4D36E968-E325-11CE-BFC1-08002BE10318");
 var s=SetupDiCreateDeviceInfoList(ref g,IntPtr.Zero);Must(s!=new IntPtr(-1));Info d=new Info();d.cb=Marshal.SizeOf(d);
 bool registered=false;
 try {
 Must(SetupDiCreateDeviceInfoW(s,"Display",ref g,"INTERTIDAL USB Display",IntPtr.Zero,1,ref d));
 byte[] b=Encoding.Unicode.GetBytes("Root\\MttVDD\0\0");
 Must(SetupDiSetDeviceRegistryPropertyW(s,ref d,1,b,b.Length));
 Must(SetupDiCallClassInstaller(0x19,s,ref d));registered=true;
 StringBuilder id=new StringBuilder(512);int n;Must(SetupDiGetDeviceInstanceIdW(s,ref d,id,512,out n));
 bool restart;Must(UpdateDriverForPlugAndPlayDevicesW(IntPtr.Zero,"Root\\MttVDD",inf,0,out restart));
 return id.ToString()+(restart?"\nrestart":"");
 } catch{if(registered)SetupDiCallClassInstaller(5,s,ref d);throw;}finally{SetupDiDestroyDeviceInfoList(s);}
 }
}
