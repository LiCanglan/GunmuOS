"""Factory LCD choice stored in both Gunmu P2 bootctrl pages."""
import struct, zlib

def check(condition, message):
    if not condition:
        raise RuntimeError(message)

PANELS={'1':'老王 WANG','2':'瀚彩 HSD','3':'京东方 BOE'}
def factory_record(choice,seq):
    # Identical format to epass_bootctrl_t, used only for tests of factory metadata.
    check(choice in PANELS and seq in (1,2),'无效的屏幕选择或启动序号')
    bc=bytearray(64)
    struct.pack_into('<III',bc,0,0x43425045,1,seq)
    struct.pack_into('<I',bc,32,0x41323100+(int(choice)-1))
    struct.pack_into('<I',bc,60,zlib.crc32(bc[:60]))
    return bytes(bc).ljust(2048,b'\xff')
