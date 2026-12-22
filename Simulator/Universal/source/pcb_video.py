"""Capacity checks for the external video plane; PyAV is still the codec."""
from dataclasses import dataclass
from board import decode_period
from chip import Chip

class Incompatible(ValueError):pass

@dataclass(frozen=True)
class Demand:
    surface:int
    slots:int
    required:int
    period:float
    note:str

def h264_refs(extra):
    # SPS in ISO/IEC 14496-15 AVCDecoderConfigurationRecord. Only the
    # portion through max_num_ref_frames is needed. Bound all variable reads.
    if len(extra)<10 or extra[0]!=1 or not extra[5]&31:return None
    n=int.from_bytes(extra[6:8],'big')
    if not 4<n<=len(extra)-8 or extra[8]&31!=7:return None
    s=extra[9:8+n].replace(b'\0\0\3',b'\0\0')
    pos=24
    def bit():
        nonlocal pos
        pos+=1
        return (s[(pos-1)//8]>>(8-pos%8 if pos%8 else 0))&1
    def ue():
        z=0
        while bit()==0:
            z+=1
            if z>23:raise ValueError('invalid SPS')
        v=1
        for i in range(z):v=v*2+bit()
        return v-1
    try:
        ue()
        if s[0] in (100,110,122,244,44,83,86,118,128,138,139,134,135):
            if ue()!=1 or ue() or ue():return None
            bit()
            if bit():return None # use conservative fallback for scaling lists
        ue()
        poc=ue()
        if poc==0:ue()
        elif poc==1:
            bit();ue();ue()
            for i in range(min(256,ue())):ue()
        return ue()
    except (IndexError,ValueError):return None

def assess(chip,codec,w,h,pix,rate,cma=None,extra=b'',calibrated=False,bit_rate=0,spi=0,lanes=1):
    if codec not in ('h264','mpeg1video','mpeg2video','mpeg4'):
        raise Incompatible('硬解格式不匹配 '+codec)
    if pix not in ('yuv420p','yuvj420p') or w%2 or h%2 or min(w,h)<16:
        raise Incompatible('需要 8 位 YUV 4:2:0 偶数尺寸')
    limit=(1280,720) if chip is Chip.F1C100S else (1920,1080)
    if max(w,h)>limit[0] or min(w,h)>limit[1]:
        raise Incompatible(chip.name+' 视频尺寸超限')
    refs=h264_refs(extra) if codec=='h264' else 2
    if refs is None:refs=5
    if refs>16:raise Incompatible('H.264 参考帧过多')
    # Keep reference frames and decode/display queue. Alignment follows
    # the 384x640 NV12 buffers in the guest. CMA scan used a 512K stride.
    size=((w+31)&~31)*((h+15)&~15)*3//2
    surface=1<<(size-1).bit_length()
    slots=max(5,refs+3)
    # Existing console, DRM/UI, stream and DMA reservations from the
    # AutoRAM probe. Do not debit Linux a second time for these objects.
    required=(6<<20)+surface*slots+((4*524288) if calibrated else 0)
    if cma is not None and required>cma:
        raise Incompatible(f'连续内存不足 需 {required>>10} KiB 可用 {cma>>10} KiB')
    ve=decode_period(w,h,chip)
    # For files outside the guest filesystem include estimated page fetch
    # and bus bandwidth. The VE can overlap I/O with the next picture.
    io=0.
    if bit_rate and spi:
        io=(bit_rate/8/rate)*(.000060/2048+8/(spi*lanes))
    period=max(ve,io)
    note=f'{codec} {w}x{h} {rate:.2f}fps refs={refs} CMA-est={required>>10}KiB VE={ve*1000:.2f}ms IO={io*1000:.2f}ms'
    if rate*period>1.001:note+=' [over throughput; limited]'
    return Demand(surface,slots,required,period,note)
