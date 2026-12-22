"""Real FEL has no LCD output. All transfer state lives outside the emulated panel."""
import os,subprocess
from PIL import Image
from connect import Session,devices,ready,FEL_ID,SERIAL

def available(s):
    return (not s.done and not s.error and not s.cancel.is_set() and s.fel
            and not s.fel.ddr and not s.fel.flash.dirty and s.active==FEL_ID+'\\'+SERIAL)

def draw_screen():
    return Image.new('RGB',(360,640),'black')

def open_flasher(home,session,tool):
    """The flasher chooses the first VID/PID match, so enforce one local device."""
    expected=FEL_ID+'\\'+SERIAL
    if not (session.active==expected and session.server and session.server.connected.is_set()
            and devices()==[expected] and ready(expected)):
        raise ValueError('请先拔掉真机，等待虚拟 FEL 设备连接。')
    exe=home/('刷机程序'+tool)/'epass_flasher.exe'
    if not exe.is_file():raise ValueError(f'请把原装刷机程序解压到模拟器旁的“刷机程序{tool}”目录。')
    env=dict(os.environ,PYINSTALLER_RESET_ENVIRONMENT='1')
    flags=subprocess.CREATE_NEW_CONSOLE if tool=='a1.4' else 0
    return subprocess.Popen([str(exe)],cwd=exe.parent,env=env,creationflags=flags)
