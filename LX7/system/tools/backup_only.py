"""Optional raw main-area backup. No erase, program or reset. Does not run from the GUI."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime

ROOT = Path(__file__).resolve().parent
MIB = 1 << 20
CAPACITY = 128 * MIB
CHUNK = 2 * MIB

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def receive(*cmd):
    if cmd not in (("version",), ("spinand",)) and cmd[:2] != ("spinand", "read"):
        raise ValueError("仅支持探测和只读备份")
    p = subprocess.Popen([str(ROOT / 'xfel.exe'), *cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    start = time.monotonic()
    try:
        while True:
            try:
                out = p.communicate(timeout=5)[0].decode('utf8','replace')
                break
            except subprocess.TimeoutExpired:
                elapsed = int(time.monotonic()-start)
                require(elapsed < 180, '单次读取超时，已停止。请检查 USB 连接。')
                print(f'  本段已用 {elapsed} 秒', flush=True)
    finally:
        if p.poll() is None:
            p.kill()
            p.communicate()
    require(p.returncode == 0 and not re.search(r"can.t|failed|error|not found|usage:|unable|no device",out,re.I),
            '读取失败 '+out[-300:])
    return out.strip()

def backup():
    require(shutil.disk_usage('.').free > 140*MIB, '请至少预留 140 MiB 空闲空间')
    require('ID=0x00166300' in receive('version'), '未发现 F1C100S / F1C200S')
    require("Found spi nand flash 'W25N01GV' with 134217728 bytes" in receive('spinand'),
            '未发现 W25N01GV 128 MiB')
    target = Path(datetime.now().strftime('backup-%Y%m%d-%H%M%S-%f.bin'))
    tmp = target.with_suffix('.partial')
    h = hashlib.sha256()
    blank = zero = True
    print('单次只读备份，不含 OOB、坏块标记。中断的 .partial 文件不完整。',flush=True)
    with tempfile.TemporaryDirectory(dir='.',prefix='read-') as d, tmp.open('xb') as f:
        for off in range(0,CAPACITY,CHUNK):
            piece = Path(d).name + '/part.bin'
            print(f'已读 {off//MIB}/{CAPACITY//MIB} MiB，读取 {off:#x}，请保持连接', flush=True)
            receive('spinand','read',hex(off),hex(CHUNK),piece)
            data = Path(piece).read_bytes()
            require(len(data)==CHUNK, '分段长度不符')
            Path(piece).unlink()
            blank = blank and data.count(255)==CHUNK
            zero = zero and data.count(0)==CHUNK
            h.update(data)
            f.write(data)
            f.flush()
    require(not blank and not zero, '读数全空或全零，请先检查设备。')
    require(tmp.stat().st_size == CAPACITY, '文件长度不符')
    tmp.rename(target)
    target.with_suffix('.bin.sha256').write_text(h.hexdigest()+'  '+target.name+'\n',encoding='ascii')
    print('读取完成，已生成本地文件和哈希。未复读 NAND。',target.resolve())

def main():
    os.chdir(ROOT)
    if sys.argv[1:] != ['--read-only']:
        print('使用 Backup-Only.cmd 进行可选的只读备份。')
        return
    print('请关闭所有烧录器并只连接一台目标 FEL 设备。备份不等于可直接恢复的镜像。')
    if input('输入 READ 开始只读备份，其他输入取消 > ').strip() != 'READ':
        return
    for file in ['libusb-1.0.dll','xfel.exe']:
        require(hashlib.sha256(Path(file).read_bytes()).hexdigest()+'  '+file
                in Path('SHA256SUMS.txt').read_text('ascii').splitlines(), '无法校验 '+file)
    running = subprocess.check_output(['tasklist.exe','/FO','CSV','/NH'],timeout=15).lower()
    require(b'"arkepass-flasher.exe"' not in running and b'"xfel.exe"' not in running, '检测到其他烧录程序，请先关闭。')
    backup()

if __name__ == '__main__':
    try:
        main()
    except (Exception,KeyboardInterrupt) as e:
        print('备份已停止。', e)
        sys.exit(1)

