"""Reproducible Eco 6.1 build, only for the original a2.1 root image."""
from pathlib import Path
from lzo_exact import *
from elftools.elf.elffile import ELFFile
from build import asm
from power import eco
import sys,os,json,io
H=lambda x:hashlib.sha256(x).hexdigest()
def pack_page(raw,n):
    # One literal prefix followed by a run of zeros. The last three
    # bytes are the standard LZO end marker. Preserve every node length.
    for i in range(n-19,n-35,-1):
        if i<20 or i>4056:continue
        for tail in range(4):
            y=i-tail
            if any(raw[y-1:]):continue
            data=b'\0'+extend(y-18)+raw[:y]+bytes([32])+extend(4096-i-33)+bytes([tail,0])+bytes(tail)+b'\x11\0\0'
            if len(data)==n:
                assert LZO.decompress(data)==raw
                return data
    return pack_lzo(raw,n)
def make(original):
    assert H(original)==IMAGE_SHA
    raw,offsets=verify(original)
    app=bytearray(eco(raw))
    assert zlib.crc32(app)==0x9fbfacfc
    # The legacy About string must not hard-code a chip model.
    assert app.count(b'F1C200S')==1
    app=app.replace(b'F1C200S',b'ARM926E')
    e=ELFFile(io.BytesIO(Path('core.elf').read_bytes()))
    sym={s.name:s['st_value'] for s in e.get_section_by_name('.symtab').iter_symbols() if s.name}
    def put(a,b):
        off=a-(0x20000 if a>=0x24a090 else 0x10000)
        app[off:off+len(b)]=b
    def bl(a,name,op='bl'):put(a,asm(a,f'{op} {sym[name]}'))
    def word(a,i):put(a,struct.pack('<I',i))
    # .bss extended without increasing p_filesz or changing any load address.
    assert u32(app,0xc8)==0x4f9e8
    word(0x100c8,0x29d000-0x24a090)
    # Reuse the heavy font's bitmap payload. All glyph paths are redirected.
    put(0x129000,bytes(0x226000-0x129000))
    for sec in e.iter_sections():
        if sec['sh_flags']&2 and sec['sh_size']:
            a=sec['sh_addr']
            assert 0x129000<=a<0x142000 and not a%4096 and sec['sh_size']<3300 and not sec['sh_flags']&1
            put(a,sec.data())
    # Fixed grid for the new title font. Disable its old kerning classes.
    word(0x24a1b8,0)
    put(0x24a1c4,bytes(16))
    for addr in [0x24a704,0x24a6e0]:
        word(addr,sym['glyph_info'])
        word(addr+4,sym['glyph_image'])
    # prts_init still scans the real assets and initializes the queue.
    # Transfer just its final switch + periodic callback to welcome().
    assert app[0x42ac:0x42b0]==asm(0x142ac,'bl 0x13b74')
    assert app[0x42e4:0x42e8]==asm(0x142e4,'bl 0x2d184')
    assert app[0x8744:0x8748]==asm(0x18744,'bl 0x1c900')
    assert app[0x8760:0x8764]==asm(0x18760,'bl 0x1d21c')
    put(0x142ac,asm(0x142ac,'b 0x14300'))
    for addr,name in [(0x18744,'first_panel'),(0x18760,'welcome'),(0x1e55c,'capture_crc'),(0x1318c,'banner'),(0x131b4,'startup'),(0x16bc0,'add_cal'),
                      (0x1cc6c,'theme_tick'),(0x16550,'play_clock'),(0x168c8,'present')]:
        bl(addr,name)
    assert u32(app,0x1d61c)==0x163e8
    word(0x2d61c,0x135100)
    put(0x163e8,bytes(0x6c))
    put(0x135100,'视频最高 15 FPS，亮度最高 4 档\n空闲 30 秒后降至 3 档'.encode().ljust(0x6c,b'\0'))
    # Confirm can arrive before the browser has a selected row.
    # Skip the event if LVGL returns no cell metadata.
    put(0x603a8,asm(0x603a8,'b 0x135020'))
    put(0x135020,asm(0x135020,'cmp r0,#0; beq 0x6045c;ldr r1,[pc]; b 0x603ac;.word 0x1d2e40'))
    # Reuse the original top layer, periodic ADC read and all warning logic.
    # Keep r4 = raw, r7 = 2099, r5 = &g_battery_obj for the low-voltage path.
    assert u32(app,0x1d1dc-0x10000)==2099
    assert app[0xd26c:0xd270]==asm(0x1d26c,'bl 0x78024')
    # Keep the original open, successful sample handling, and warning logic.
    # read_adc closes the descriptor on every path. Reject bad input
    # before it can increment or clear the low-voltage counter.
    assert app[0xd04c:0xd050]==asm(0x1d04c,'bl 0x12bb8')
    assert app[0xd038:0xd03c]==asm(0x1d038,'add sp,sp,#44')
    bl(0x1d040,'read_adc')
    put(0x1d044,asm(0x1d044,'cmp r0,#0; blt 0x1d038; b 0x1d060').ljust(28,bytes(1)))
    bl(0x1d26c,'meter_create')
    put(0x1d270,asm(0x1d270,'str r0,[r4];add sp,sp,#20;pop {r4,r5,pc}').ljust(0x1d314-0x1d270,bytes(1)))
    put(0x1d088,asm(0x1d088,'mov r1,r4;mov r7,r3;b 0x1d0c8').ljust(0x40,bytes(1)))
    bl(0x1d0d4,'meter_update')
    # Move the existing page count left, including the 43/43 case.
    put(0x1bd94,asm(0x1bd94,'mov r1,#177'))
    # The hidden performance label must not continue to poll /proc/stat.
    put(0x2d5b0,asm(0x2d5b0,'b 0x2d5c8').ljust(24,bytes(1)))
    put(0x2d5d8,bytes(20))
    # Normal 60 fps submission ceiling, Eco 15. Decode all references.
    put(0x16378,asm(0x16378,'ldr ip,[r4,#0x944];ldreq r2,[pc,#0x30];ldrne r2,[pc,#0x30]'))
    word(0x163b8,60000)
    assert app[0x32bdc:0x32be0]==asm(0x42bdc,'bl 0x41f04')
    bl(0x42bdc,'panel_cover')
    bl(0x16b8c,'frame_sleep','b')
    put(0x162fc,asm(0x162fc,'bl 0x135000'))
    put(0x135000,asm(0x135000,'mov r1,r4'))
    bl(0x135004,'route','b')
    put(0x16780,asm(0x16780,'bl 0x135008'))
    put(0x135008,asm(0x135008,'ldr r0,[sp,#44]'))
    bl(0x13500c,'release_frame','b')
    # Exact a2.1 DRM/EABI callsites. Preserve fixed segment/file boundaries.
    for at,prior,hook in [
        (0x131c8,0x15a5c,'start_display'),
        *((i,0x15c60,'start_layer') for i in (0x13220,0x13348,0x133a4)),
        *((i,0x15e08,'required_surface') for i in (0x13238,0x1ed7c,0x1ed90,0x18610,0x18620)),
        *((i,0x161c4,'set_plane') for i in (0x1366c,0x1ee04,0x18638)),
        (0x13404,0x187d0,'stop_ui'),
        (0x13440,0x12ed0,'poll_ticks'),
        (0x2d350,0x12c84,'alloc_tick'),
        (0x2d488,0x12d14,'arm_tick'),
        *((i,0x12eac,'free_tick') for i in (0x2ceb8,0x2d08c,0x2d138,0x2d4a0)),
        (0x13424,0x15d68,'close_display'),
        (0x17444,0x12d08,'before_decode')]:
        assert app[at-0x10000:at-0x10000+4]==asm(at,'bl %d'%prior),hex(at)
        bl(at,hook)
    def op(at,was,new):
        assert app[at-0x10000:at-0x10000+4]==asm(at,was),hex(at)
        put(at,asm(at,new))
    # Preserve the first four persistent USB values. V3 uses 4.
    assert u32(app,0xb8e4)==0x9bb0c
    opts="文件(MTP)\nShell(串口)\n网络(rndis)\n仅充电\n连接浏览器".encode()+b'\0'
    put(0x135300,opts)
    word(0x1b8e4,0x135300-0x1b7b4)
    # Read both legacy and web metadata using the existing common fields.
    op(0x14b20,'cmp r3,#1','bl 0x135360')
    put(0x135360,asm(0x135360,'cmp r3,#1; cmpne r3,#2; bx lr'))
    # Only statically defined mode names reach the local switch helper.
    assert app[0x1d7e4:0x1d7e8]==asm(0x2d7e4,'cmp r0,#1')
    bl(0x2d7e4,'usb_mode','b')
    # CREATE_DUMB returns its handle/size at sp+112/+120. Preserve ip
    # (handle), r2 (pitch) and the displaced comparison for AddFB.
    op(0x15f9c,'cmp r6,#2','bl 0x135200')
    put(0x135200,asm(0x135200,'str ip,[r8,#12];ldr ip,[sp,#120];str ip,[r8,#16];ldr ip,[sp,#112];cmp r6,#2;bx lr'))
    op(0x16238,'bl 0x2cc08','b 0x135218')
    put(0x135218,asm(0x135218,'bl 0x2cc08;mvn r0,#0;b 0x16240'))
    op(0x15c2c,'b 0x15b00','b 0x135224')
    put(0x135224,asm(0x135224,'mov r5,r0;b 0x15b00'))
    op(0x1eea8,'ldr r0,[r6],#36','b 0x1eec8')
    # Only dispatch a batch that fits in the kernel's 12-command buffer.
    op(0x15850,'mov r1,r8','b 0x135230')
    put(0x135230,asm(0x135230,'ldr r1,[sp,#16];cmp r1,#12;bhs 0x1579c;mov r1,r8;b 0x15854'))
    # One startup path, never mount ahead of the cache reset.
    op(0x13a78,'bl 0x13638','mov r0,r4')
    op(0x13a2c,'beq 0x17184','beq %d'%sym['play_checked'])
    # 1 MiB is the native Cedar minimum. A smaller request silently auto-selects 2 MiB on 384x640.
    op(0x173fc,'mov r3,#0x200000','mov r3,#0x100000')
    op(0x17414,'bl 0x12b58','bl %d'%sym['init_decoder'])
    op(0x17740,'b 0x17184','b %d'%sym['play_checked'])
    # A failed ion open does not own a memory adapter and cannot close one.
    op(0x17254,'add r8,r4,#8','b 0x135250')
    put(0x135250,asm(0x135250,'cmp r0,#0; movlt r3,#0; strlt r3,[r5,#0x6f0]; blt 0x171b4; add r8,r4,#8; b 0x17258'))
    op(0x13dd8,'beq 0x13e0c','beq 0x135270')
    bl(0x135270,'first_frame_tick')
    put(0x135274,asm(0x135274,'b 0x13e0c'))
    # Optional codec mailbox. No firmware names or version matching.
    put(0x135190,b'MTP:ICON'+struct.pack('<III',sym['thumbnail'],sym['frame_sleep'],sym['meter_update']))
    card=ELFFile(io.BytesIO(Path('launcher').read_bytes())).get_section_by_name('.card')
    assert card.data()==bytes.fromhex('0000a0e31eff2fe145503a4341524431')
    put(0x1351a4,b'EP:APPS1'+struct.pack('<I',card['sh_addr']))
    payload=Path('pages.bin').read_bytes()
    for a in range(0x13d000,0x226000,4096):
        if not payload:break
        p=offsets[(a-65536)//4096]
        n=u32(original,p+16)-48
        count=min(n-47,len(payload))
        assert 0<count<=4092 and original[p+44]==1
        word(a,count)
        put(a+4,payload[:count])
        payload=payload[count:]
    assert not payload
    assert len(raw)==len(app)
    assert app[0x57a8:0x57ac]==raw[0x57a8:0x57ac] and 'commit' not in sym and 'sampling_report' not in sym
    Path('symbols.json').write_text(json.dumps(sym))
    Path('eco6.elf').write_bytes(app)
    return bytes(app),offsets
def pack(original,app,offsets):
    image=bytearray(original)
    old,_=verify(original)
    pages=[]
    for i,p in enumerate(offsets):
        raw=app[i*4096:(i+1)*4096]
        if raw==old[i*4096:(i+1)*4096]: continue
        end=p+u32(original,p+16)
        n=end-p-48
        pages.append(i)
        assert original[p+44]==1
        try:data=pack_page(raw,n)
        except Exception:
            print('Failed page',i,hex(0x10000+i*4096),n)
            raise
        image[p+48:end]=data
        struct.pack_into('<I',image,p+4,crc(image[p+8:end]))
        if len(pages)%40==0:print(len(pages),'pages',flush=True)
    assert verify(image)==(app,offsets)
    print('PASS',len(pages),'changed pages. All CRCs, node lengths, UBI headers, page offsets and extraction match.')
    print('APP %08X'%zlib.crc32(app),'UBI',H(image))
    return image
if __name__=='__main__':
    original=Path(sys.argv[1]).read_bytes()
    app,pages=make(original)
    if '--elf-only' not in sys.argv:Path('eco6.img').write_bytes(pack(original,app,pages))