"""Eco 5 ARM926 UI. Map the two pinned segments and bridge external calls."""
from chip import Chip
import struct, zlib, re
from collections import deque
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm_const import *
RAM_KIB=64*1024
SP,END=0x410000,0x420000
R=list(range(UC_ARM_REG_R0,UC_ARM_REG_R12+1))
def pack(*v):return struct.pack('<'+'I'*len(v),*(i&0xffffffff for i in v))
BX=bytes.fromhex('1eff2fe1')
IMPORTS=['signal', 'pthread_cond_init', 'pthread_mutex_lock', 'pthread_mutex_init', '__aeabi_uldivmod', 'fsync', 'rand', '__aeabi_dcmpeq', 'pthread_rwlock_destroy', 'gettimeofday', 'pthread_cond_destroy', 'DestroyVideoDecoder', 'drmModeSetPlane', 'strnlen', 'strtol', 'VideoStreamDataSize', 'free', 'drmModeFreeResources', 'fseek', 'pthread_mutexattr_init', 'pthread_mutexattr_destroy', '__aeabi_i2f', 'strncmp', '__aeabi_dcmpge', 'pthread_exit', '__aeabi_dmul', '__aeabi_uidivmod', 'pthread_join', 'fgetc', 'ReturnPicture', 'AddVDPlugin', 'inotify_rm_watch', 'closedir', 'RequestPicture', 'png_image_finish_read', 'printf', 'strerror', 'vprintf', 'inotify_add_watch', '__aeabi_i2d', 'feof', 'pthread_cond_signal', 'MemAdapterGetOpsS', 'atoi', 'readdir64', 'DecodeVideoStream', '__aeabi_f2d', 'strftime', 'memset', '__fxstat64', 'opendir', 'InitializeVideoDecoder', 'pthread_rwlock_rdlock', '__aeabi_dcmpun', 'snprintf', 'mmap64', 'ldexp', 'close', 'pthread_cond_broadcast', 'read', '__aeabi_dcmplt', '__aeabi_dcmple', 'abort', 'vfprintf', 'memmove', 'drmModeFreePlaneResources', 'CreateVideoDecoder', 'ioctl', 'localtime', 'clock_gettime', 'system', 'realloc', 'strcpy', '__aeabi_fdiv', 'open64', '__isoc99_sscanf', 'timer_create', 'drmSetClientCap', 'strtod', 'VideoStreamBufferSize', 'strcat', 'pthread_mutex_destroy', 'fread', 'ungetc', 'drmModeAddFB2WithModifiers', 'fileno', 'pthread_rwlock_unlock', 'pthread_rwlock_wrlock', 'timer_settime', 'statvfs64', '__aeabi_fmul', 'access', 'RequestVideoStreamBuffer', '__aeabi_dsub', '__aeabi_ldivmod', '__aeabi_f2uiz', '__aeabi_f2iz', 'drmIoctl', 'pthread_attr_destroy', '__aeabi_idivmod', '__ctype_b_loc', 'pthread_cond_wait', 'pthread_attr_setstacksize', 'drmModeFreeConnector', 'drmModeRmFB', '__aeabi_fcmplt', 'drmWaitVBlank', 'pthread_attr_init', 'strncat', 'ftell', 'ferror', '__aeabi_fsub', '__aeabi_uidiv', 'fgets', '__aeabi_idiv', 'fputc', 'fwrite', '__aeabi_fcmpgt', 'drmModeAddFB2', 'memcpy', 'malloc', 'strlen', 'timer_delete', 'munmap', 'drmModeGetConnector', 'usleep', 'fprintf', 'fclose', 'sprintf', 'ValidPictureNum', 'drmModeGetPlaneResources', '__aeabi_d2iz', 'fcntl64', 'drmModeGetResources', 'pthread_rwlock_init', 'pthread_create', 'strcmp', 'pthread_mutexattr_settype', 'time', 'png_image_begin_read_from_memory', '__errno_location', '__aeabi_dcmpgt', 'inotify_init1', 'pow', 'strncpy', 'fflush', 'fopen64', 'memcmp', 'SubmitVideoStreamData', '__aeabi_d2f', 'CdxParserPrepare', 'strrchr', '__isoc99_fscanf', '__ctype_tolower_loc', 'fputs', '__libc_start_main', '__gmon_start__', '__aeabi_fadd', 'strchr', 'pthread_mutex_unlock', 'vsnprintf', 'VideoStreamFrameNum', 'png_image_free']
CFG=0x250410
OBJ=0x298e84
TICK=0x299824
FB=0x500000
class Sim:
    def __init__(self,code,saved=None,chip=Chip.F1C200S):
        self.ram_bytes=chip.ram
        self.saved=saved
        self.writes=deque(maxlen=2)
        self.levels=deque(maxlen=2)
        self.us=deque(maxlen=2)
        self.event=None
        self.mem={}
        self.high=0x700000
        self.spare={}
        self.fail_save=False
        self.m=m=Uc(UC_ARCH_ARM,UC_MODE_ARM)
        m.ctl_set_cpu_model(UC_CPU_ARM_926)
        m.mem_map(0x10000,self.ram_bytes-0x10000)
        self.w=m.mem_write
        self.read=m.mem_read
        self.crc=zlib.crc32(code)
        if self.crc!=0x668db5cc: raise ValueError("Eco 5 程序校验失败")
        self.w(0x10000,code[:0x229884])
        self.w(0x24a090,code[0x22a090:0x22b584])
        self.func={0x128f4+i*12:n for i,n in enumerate(IMPORTS)}
        self.func.update({0x2cc08:'log',0x2d7e4:'USB',0x5bba4:'lv_log'})
        from inline import ARM
        remote={0x350000:'memcpy',0x350004:'memset',0x350008:'__aeabi_idivmod'}
        for pc,name in self.func.items():
            if name in ARM:
                target,data=ARM[name]
                self.w(target,data)
            elif name.startswith('pthread_') or name in ('log','usleep','USB','fclose'):
                self.w(pc,bytes.fromhex('0000a0e31eff2fe1') if pc!=0x2d7e4 else BX)
                continue
            else:
                target=0x350000+4*len(remote)
                remote[target]=name
            self.w(pc,pack(0xea000000|((target-pc-8)>>2)))
        self.func=remote
        self.w(0x350000,BX*len(remote))
        m.hook_add(UC_HOOK_CODE,self.external,begin=0x350000,end=0x350000+len(remote)*4-1)
    def u(self,p):
        return int.from_bytes(self.read(p,4),'little')
    def string(self,p):
        return bytes(self.read(p,2048)).split(b'\0')[0]
    def alloc(self,n):
        size=max(16,(n+15)&~15)
        free=self.spare.setdefault(size,[])
        if free:x=free.pop()
        else:
            x=self.high
            self.high+=size
        if self.high>self.ram_bytes:raise MemoryError('模拟内存不足')
        self.mem[x]=n
        return x
    def release(self,x):
        if x in self.mem:
            n=self.mem.pop(x)
            self.spare[max(16,(n+15)&~15)].append(x)
    def external(self,m,pc,size,_):
        name=self.func[pc]
        a,b,c,d=[m.reg_read(r) for r in R[:4]]
        lr=m.reg_read(UC_ARM_REG_LR)
        ret=0
        if name=='malloc':ret=self.alloc(a)
        elif name=='realloc':
            ret=self.alloc(b)
            if a:self.w(ret,bytes(self.read(a,min(self.mem[a],b))))
            self.release(a)
        elif name=="free":self.release(a)
        elif name=='memset':
            self.w(a,bytes([b&255])*c)
            ret=a
        elif name in ('memcpy','memmove'):
            self.w(a,bytes(self.read(b,c)))
            ret=a
        elif name=='strncpy':
            self.w(a,self.string(b)[:c].ljust(c,b'\0'))
            ret=a
        elif name=='strcpy':
            self.w(a,self.string(b)+b'\0')
            ret=a
        elif name in ('snprintf','vsnprintf'):
            fmt=self.string(c)
            spec=re.findall(rb'%(?:[-+0-9.]*)([sdiuxX])',fmt)
            args=[]
            for i,k in enumerate(spec):
                val=self.u(d+i*4) if name=='vsnprintf' else (d if not i else self.u(m.reg_read(UC_ARM_REG_SP)+(i-1)*4))
                args.append(self.string(val) if k==b's' else val)
            text=fmt%tuple(args)
            ret=len(text)
            if a and b:self.w(a,text[:b-1]+b'\0')
        elif name=='strnlen':ret=min(len(self.string(a)),b)
        elif name=='strlen':ret=len(self.string(a))
        elif name in ('strchr','strrchr'):
            s=self.string(a)+b'\0'
            pos=s.find(bytes([b&255])) if name=='strchr' else s.rfind(bytes([b&255]))
            ret=0 if pos==-1 else a+pos
        elif name in ('strcmp','memcmp','strncmp'):
            if name=='memcmp':x,y=self.read(a,c),self.read(b,c)
            else:x,y=self.string(a),self.string(b)
            if name=='strncmp':x,y=x[:c],y[:c]
            ret=(x>y)-(x<y)
        elif name in ('__aeabi_ldivmod','__aeabi_uldivmod'):
            x,y=(a|(b<<32)),(c|(d<<32))
            if name=='__aeabi_ldivmod':
                x,y=[v-(1<<64) if v>>63 else v for v in (x,y)]
            q=(abs(x)//abs(y))*(-1 if (x<0)!=(y<0) else 1)
            rem=x-q*y
            ret=q
            for i,v in enumerate((q>>32,rem,rem>>32),1):m.reg_write(R[i],v&0xffffffff)
        elif name in ('__aeabi_idiv','__aeabi_uidiv','__aeabi_idivmod','__aeabi_uidivmod'):
            if name.startswith('__aeabi_i'):
                a,b=[x-2**32 if x>=2**31 else x for x in (a,b)]
            ret=int(a/b)
            m.reg_write(R[1],(a-b*ret)&0xffffffff)
        elif name.startswith('pthread_') or name in ('free','log','pthread_mutex_lock','pthread_mutex_unlock','pthread_mutex_init','USB','fclose'):pass
        elif name=='read':
            assert a==22 and c==16
            if self.event:
                self.w(b,self.event)
                self.event=None
                ret=16
            else:ret=-1
        elif name=='statvfs64':
            assert self.string(a) in (b'/',b'/sd')
            self.stats+=1
            self.w(b,pack(4096,4096,32768,0,15000,0,15000,0))
        elif name=='fopen64':
            path,mode=self.string(a),self.string(b)
            if path==b'/root/epass_cfg.bin':
                if b'r' in mode:ret=11 if self.saved is not None else 0
                elif b'w' in mode:ret=0 if self.fail_save else 12
                else:raise ValueError(mode)
            elif path==b'/dev/mmcblk0':ret=14 if getattr(self,'sd',False) else 0
            elif path==b'/sys/class/backlight/backlight/brightness':ret=13
            else:raise ValueError((path,mode))
        elif name=='fread':
            assert (a,b,c,d)==(CFG,32,1,11)
            self.w(a,self.saved[:32])
            ret=int(len(self.saved)>=32)
        elif name=='fwrite':
            assert (a,b,c,d)==(CFG,32,1,12)
            self.saved=bytes(self.read(a,b))
            self.writes.append(self.saved)
            ret=1
        elif name=='fprintf':
            assert a==13 and b'%d' in self.string(b)
            self.levels.append(c)
            ret=1
        elif name=='usleep':self.us.append(a)
        elif name=='lv_log':
            if a==3: raise ValueError(('LVGL',self.string(b),hex(lr)))
        else:raise ValueError((name,hex(lr),hex(a),hex(b),hex(c),hex(d)))
        m.reg_write(R[0],ret&0xffffffff)
    def run(self,pc,*args):
        m=self.m
        m.reg_write(UC_ARM_REG_SP,SP)
        m.reg_write(UC_ARM_REG_LR,END)
        for i in range(12):
            m.reg_write(R[i],(args[i] if i<len(args) and i<4 else 0x110000+i)&0xffffffff)
        if len(args)>4:self.w(SP,pack(*args[4:]))
        try:m.emu_start(pc,END)
        except Exception:
            print('Error in',hex(pc),hex(m.reg_read(UC_ARM_REG_PC)),hex(m.reg_read(UC_ARM_REG_LR)))
            raise
        assert m.reg_read(UC_ARM_REG_PC)==END,(hex(pc),hex(m.reg_read(UC_ARM_REG_PC)))
        assert m.reg_read(UC_ARM_REG_SP)==SP
        assert all(m.reg_read(R[i])==0x110000+i for i in range(4,12))
        return m.reg_read(R[0])
    def screen(self):
        run=self.run
        run(0x2d8d0,CFG)
        run(0x52fdc)
        self.disp=d=run(0x45268,360,640)
        run(0x441f0,d,FB,0,360*640*2,1)
        run(0x1c014)
        run(0x1b33c)
        self.scr=self.u(OBJ+24)
        self.sw=run(0x3438c,self.scr)
        self.label=run(0x3e990,self.scr,-1)
        self.grp=self.u(0x298e80)

        run(0x451d0,self.scr)
        run(0x38988,self.scr)
        self.input=run(0x4e73c)
        run(0x4e92c,self.input,4)
        run(0x4e944,self.input,0x16254)
        run(0x4eaec,self.input,self.grp)
        drv=self.alloc(140)
        self.w(drv,pack(self.input,0x1ce9c))
        self.w(drv+136,pack(22))
        run(0x4e95c,self.input,drv)
    def focus(self):return self.run(0x31e04,self.grp)
