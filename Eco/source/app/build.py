"""Build the ARM926 player for the exact a2.1 distribution. Does not flash hardware."""
from pathlib import Path
import zlib,hashlib
from keystone import Ks,KS_ARCH_ARM,KS_MODE_ARM
from lzo_exact import patch_ubi
ks=Ks(KS_ARCH_ARM,KS_MODE_ARM)
BASE=0x10000
def check(test,msg):
    if not test:raise ValueError(msg)
def asm(addr,code):
    return bytes(ks.asm(code,addr=addr)[0])
def optimize_player(original,verbose=False):
    check(hashlib.sha256(original).hexdigest()=='ab895eebee39a670d4f5b29f85298b1ddfa34f72efdce0f7882ab1e500a46e8d','Unexpected epass_drm_app')
    out=bytearray(original)
    covered=set()
    def replace(addr,end,code):
        buf=asm(addr,code)
        if verbose: print(hex(addr), len(buf), '/', end-addr)
        check(len(buf)<=end-addr and len(buf)%4==0,hex(addr))
        area=set(range(addr,end))
        check(not covered.intersection(area),'overlap')
        covered.update(area)
        out[addr-BASE:end-BASE]=buf.ljust(end-addr,b'\0')
    # r5 is free until the lock address is recomputed at 0x16664.
    # Keep the 50 us catch-up yield after a completed frame. When no frame
    # has been produced and the deadline is past, wait 250 us before retrying.
    replace(0x165b8,0x165c4, """
        ldr r3, [pc, #0x368]
        add fp, pc, r3
        mov r5, #50
    """)
    replace(0x168e8,0x168ec,'b 0x165c0')
    for at,op in [(0x167b8,'ble'),(0x167ec,'b'),(0x168a0,'b'),(0x168f0,'bge')]:
        replace(at,at+4,op+' 0x19500')
    replace(0x19500,0x19510, """
        mov r5, #250
        b 0x165c4
    """)
    replace(0x165e8,0x165f0, """
        b 0x165f0
        mov r0, r5
    """)
    # Per-thread prefetch counter at sp+160. Frame is 164 bytes, packet ends at 160.
    # Yield every eighth successful prefetch. Keep the existing 50 ms throttle paths.
    replace(0x16d94,0x16d98,'bl 0x194dc')
    replace(0x16dc0,0x16dc8, """
        ldr r0, [sp, #160]
        bl 0x194e8
    """)
    # Straight ARGB. Empty background and solid foreground need no division.
    # For all uint32 x, (uint64(x)*0x80808081)>>39 equals x//255.
    replace(0x18820,0x188ec, """
        ldrb ip, [sp]
        cmp ip, #0
        bxeq lr
        cmp ip, #255
        tstne r0, #0xff000000
        orreq r0, r3, r2, lsl #8
        orreq r0, r0, r1, lsl #16
        orreq r0, r0, ip, lsl #24
        bxeq lr
        push {r4-r11, ip, lr}
        mov r4, r0
        mov r5, ip
        mov r6, r1
        mov r7, r2
        mov r8, r3
        rsb r1, r5, #255
        lsr r0, r4, #24
        mul r9, r1, r0
        ldr r10, recip
        add r0, r9, #127
        umull r1, r2, r0, r10
        add r11, r5, r2, lsr #7
        mov r2, r8
        bl component
        and r8, r0, #255
        lsr r4, r4, #8
        mov r2, r7
        bl component
        and r0, r0, #255
        orr r8, r8, r0, lsl #8
        lsr r4, r4, #8
        mov r2, r6
        bl component
        and r0, r0, #255
        orr r8, r8, r0, lsl #16
        orr r0, r8, r11, lsl #24
        pop {r4-r11, ip, pc}
    component:
        and r0, r4, #255
        mov r1, #127
        mla r3, r0, r9, r1
        umull r0, r1, r3, r10
        lsr r1, r1, #7
        mla r0, r2, r5, r1
        add r0, r0, r11, lsr #1
        mov r1, r11
        cmp r1, #255
        bne 0x12e34
        umull r1, r2, r0, r10
        lsr r0, r2, #7
        bx lr
    recip:
        .word 0x80808081
    """)
    # Fill callers pass pre-clipped rectangles. Cache the dimensions and row stride.
    replace(0x18928,0x18978, """
        push {r4-r7, lr}
        ldm r1, {r3-r6}
        cmp r5, #0
        cmpgt r6, #0
        pople {r4-r7, pc}
        ldm r0, {r0,r1}
        mla r7, r4, r1, r3
        add r0, r0, r7, lsl #2
    row:
        mov r3, r0
        mov ip, r5
    pixel:
        str r2, [r3], #4
        subs ip, ip, #1
        bne pixel
        add r0, r0, r1, lsl #2
        subs r6, r6, #1
        bne row
        pop {r4-r7, pc}
    """)
    # r4:r5 src coords, r8:r9 dst coords, r6:r7 extent.
    # After intersection r0:r1 are addresses, r2:r3 row skips in bytes.
    clip="""
        ldm r2, {r4-r7}
        ldm r3, {r8-r11}
        cmp r6, r10
        movgt r6, r10
        cmp r7, r11
        movgt r7, r11
        cmp r6, #0
        cmpgt r7, #0
        ble done
        cmp r4, #0
        addlt r6, r6, r4
        sublt r8, r8, r4
        movlt r4, #0
        cmp r5, #0
        addlt r7, r7, r5
        sublt r9, r9, r5
        movlt r5, #0
        cmp r8, #0
        addlt r6, r6, r8
        sublt r4, r4, r8
        movlt r8, #0
        cmp r9, #0
        addlt r7, r7, r9
        sublt r5, r5, r9
        movlt r9, #0
        ldmib r0, {r2,r3}
        ldmib r1, {r10,r11}
        sub ip, r2, r4
        cmp r6, ip
        movgt r6, ip
        sub ip, r10, r8
        cmp r6, ip
        movgt r6, ip
        sub ip, r3, r5
        cmp r7, ip
        movgt r7, ip
        sub ip, r11, r9
        cmp r7, ip
        movgt r7, ip
        cmp r6, #0
        cmpgt r7, #0
        ble done
        mla ip, r5, r2, r4
        mla lr, r9, r10, r8
        ldr r0, [r0]
        ldr r1, [r1]
        add r0, r0, ip, lsl #2
        add r1, r1, lr, lsl #2
        sub r2, r2, r6
        sub r3, r10, r6
    """
    replace(0x18978,0x18a6c, 'push {r4-r11, lr}\n'+clip+"""
    row:
        mov ip, r6
    pixel:
        ldr lr, [r0], #4
        str lr, [r1], #4
        subs ip, ip, #1
        bne pixel
        add r0, r0, r2, lsl #2
        add r1, r1, r3, lsl #2
        subs r7, r7, #1
        bne row
    done:
        pop {r4-r11, pc}
    """)
    # Rounded product of two bytes. No software division in the text raster loops.
    for a in (0x18cf4,0x19068):
        replace(a,a+20, """
            mul r3, r0, r3
            add r0, r3, #128
            add r0, r0, r0, lsr #8
            lsr r0, r0, #8
            and r0, r0, #255
        """)
    replace(0x19324,0x194dc, """
        push {r4-r11,ip,lr}
        cmp r0, #0
        cmpne r1, #0
        cmpne r2, #0
        cmpne r3, #0
        beq done
        ldr r4, [r0]
        ldr r5, [r1]
        cmp r4, #0
        cmpne r5, #0
        ldrb ip, [sp, #40]
        cmpne ip, #0
        beq done
    """+clip+"""
        mov r4, r0
        mov r5, r1
        lsl r8, r2, #2
        lsl r9, r3, #2
        ldrb r10, [sp, #40]
        sub sp, sp, #8
    row:
        mov r11, r6
    pixel:
        ldr r3, [r4], #4
        lsrs r1, r3, #24
        beq skip
        mul r0, r1, r10
        add r0, r0, #128
        add r0, r0, r0, lsr #8
        lsrs r0, r0, #8
        beq skip
        cmp r0, #255
        streq r3, [r5]
        beq skip
        str r0, [sp]
        ldr r0, [r5]
        lsr r1, r3, #16
        lsr r2, r3, #8
        and r1, r1, #255
        and r2, r2, #255
        and r3, r3, #255
        bl 0x18820
        str r0, [r5]
    skip:
        add r5, r5, #4
        subs r11, r11, #1
        bne pixel
        add r4, r4, r8
        add r5, r5, r9
        subs r7, r7, #1
        bne row
        add sp, sp, #8
    done:
        pop {r4-r11,ip,pc}
    """)
    # Leaf helpers in the space released by the opacity loop. Both preserve sp.
    replace(0x194dc,0x19500, """
        mov r7, #0
        str r7, [sp, #160]
        bx lr
        add r0, r0, #1
        str r0, [sp, #160]
        tst r0, #7
        bxne lr
        mov r0, #50
        b 0x12ed0
    """)
    # Battery icon strings have static lifetime. Keep ADC and low-battery actions.
    # Drop the per-sample debug log. Check the last label pointer before replacing it.
    replace(0x1d060,0x1d084, """
        mov r4, r0
        b 0x1d084
    """)
    replace(0x188ec,0x18928, """
        cmp r0, #0
        ldrne r2, [r0, #44]
        cmpne r1, r2
        bxeq lr
        b 0x783c4
    """)
    replace(0x1d0d4,0x1d0d8,'bl 0x188ec')
    return bytes(out)



if __name__=='__main__':
    import argparse
    cli=argparse.ArgumentParser(description="Offline build for the original a2.1 UBI image")
    cli.add_argument('original_ubi',type=Path)
    cli.add_argument('new_folder',type=Path)
    args=cli.parse_args()
    a,b,img=patch_ubi(args.original_ubi.read_bytes(),optimize_player)
    dest=args.new_folder
    dest.mkdir(parents=True,exist_ok=False)
    for name,data in [('app/epass_drm_app',b),('firmware/ubi.img',img),('rollback/app/epass_drm_app',a)]:
        p=dest/name
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(data)
        print(name,hashlib.sha256(data).hexdigest(),'CRC32 %08X'%zlib.crc32(data))



