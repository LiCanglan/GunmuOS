"""F1C200S a2.1 Eco 5. LVGL idle control and source-clocked frame selection."""
import hashlib
from pathlib import Path
from build import check,asm,optimize_player
from lzo_exact import patch_ubi

def eco(app,verbose=False):
    buf=bytearray(optimize_player(app))
    modified=set()
    def place(a,end,code):
        region=set(range(a,end))
        check(not region.intersection(modified),'Overlapping patch')
        modified.update(region)
        data=asm(a,code) if isinstance(code,str) else code
        if isinstance(code,str):
            # No injected code contains intentional self-branches. Guard
            # against unrelocated conditional local calls from the assembler.
            for pos in range(0,len(data),4):
                word=int.from_bytes(data[pos:pos+4],'little')
                check((word & 0x0effffff)!=0x0afffffe,'self branch at '+hex(a+pos))
        if verbose:print(f'{a:06x}',len(data),'/',end-a)
        check(len(data)<=end-a,'code exceeds '+hex(a))
        buf[a-0x10000:end-0x10000]=data.ljust(end-a,b'\0')
    def op(a,code):place(a,a+4,code)
    # Exact image, fixed ET_EXEC. Reuse only the diagnostics bodies. Existing calls
    # to PrintMediaInfo/log_settings still return normally via their original entries.
    # Settings[30:32] is reserved in this 32-byte v2 record. 0xec00 opts in.
    # Idle state sits in the zero-initialized, four-byte alignment gap between
    # g_video_buf (0x250448..0x250463) and g_mediaplayer (0x250468).
    # Frame selection. The two player start paths set milliframes/sec before
    # creating this thread. Cache the same signed quotient once per clip. Retain
    # the 64-bit deadline update on *every* source picture, including skips.
    # Stack layout: [0,16) outgoing args, [16,24) deadline, [24,32) lag limit,
    # [32,36) phase, [36,40) stop flag, [40,44) period, [44,48) returned item,
    # [48,52) one owned, reusable queue descriptor.
    # Replace only the two start log messages here. r5 is set at 165c0.
    place(0x16558,0x16560,"mov r3,#0; str r3,[sp,#32]")
    place(0x16574,0x16594,"""
        mov r3, #0
        str r3, [sp,#48]
        str r0, [sp,#40]
        adds r2, sl, r0
        adc r3, fp, r0, asr #31
        strd r2,r3,[sp,#16]
        b 0x165b8
    """)
    place(0x1664c,0x16658,"ldr r0,[sp,#40]; b 0x16658")
    place(0x168cc,0x168d8,"ldr r0,[sp,#40]; b 0x168d8")
    # Retry only on a missing picture / stalled decoder. The successful late
    # path still yields 50 us, and an early decoder waits for the actual deadline.
    op(0x19500,'mov r5,#1000')
    op(0x16868,'b 0x1634c')
    op(0x168e8,'b 0x1636c')
    # Reuse the key-name debug printer, leaving its entry as a no-op. The
    # phase is local to one clip. Positive debt means the next source frame is
    # already committed to skipping. Decode these immediately to preserve H.264
    # references, return them without allocation, then sleep until the next
    # visible frame. The lock, stop and error handling still run for every frame.
    place(0x16348,0x163c0,"""
        bx lr
        ldr r3, [sp,#32]
        cmp r3, #0
        movle r0, #28
        ble 0x1686c
        mov r0, r8
        mov r1, r7
        bl 0x12a50
        b 0x168cc
        ldr r2, cfg
        ldrh r3, [r2,#30]
        cmp r3, #0xec00
        ldreq ip, [r4,#0x944]
        movne ip, #0
        ldr r2, rate
        cmp ip, r2
        movle r3, #0
        ble save
        ldr r3, [sp,#32]
        cmp r3, #0
        addle r3, r3, ip
        sub r3, r3, r2
    save:
        str r3, [sp,#32]
        cmp r3, #0
        bgt 0x16664
        b 0x165c0
    cfg: .word 0x250410
    rate: .word 15000
    """)
    from navigation import navigation
    navigation(op,place)
    op(0x1b890,'b 0x1697c')
    place(0x16978,0x16a40, """
        bx lr
        push {r4-r6,lr}
        ldr r4, obj
        ldr r4, [r4, #24]
        mov r0, r4
        bl 0x87c68
        mov r5, r0
        mov r1, #280
        mov r2, #360
        bl 0x368a0
        mov r0, r5
        mov r1, #60
        mov r2, #29
        bl 0x36aa0
        mov r0, r4
        mov r1, r5
        bl 0x34384
        ldr r0, cfg
        ldrh r0, [r0, #30]
        cmp r0, #0xec00
        moveq r0, r5
        moveq r1, #1
        bleq 0x33124
        mov r0, r5
        ldr r1, cb
        mov r2, #35
        mov r3, #0
        bl 0x3599c
        mov r0, r4
        bl 0x78024
        mov r6, r0
        mov r1, #22
        mov r2, #360
        bl 0x368a0
        mov r0, r6
        bl 0x1c350
        mov r0, r6
        ldr r1, label
        bl 0x783c4
        mov r0, r4
        bl 0x2d5ec
        bl 0x2d590
        pop {r4-r6,lr}
        b 0x19a10
    obj: .word 0x298e84
    cfg: .word 0x250410
    cb: .word 0x16a68
    label: .word 0x16ad0
    """)
    # Scene user data stores this scene's switch. Keep the existing Back button last.
    place(0x19df0,0x19e34,"b 0x16ba0")
    place(0x16ba0,0x16bf0, """
        mov r6, #172
    more:
        ldr r0, [r4]
        ldr r1, [r5, r6]
        bl 0x31af4
        add r6, r6, #4
        cmp r6, #196
        blo more
        ldr r0, [r5, #24]
        bl 0x3438c
        cmp r0, #0
        movne r1, r0
        ldrne r0, [r4]
        blne 0x31af4
        b 0x19e34
    """)
    # The original player mallocs a fresh 28-byte item per frame but writes
    # zero to its heap-ownership flag. Mark only our own malloc items with
    # sl (=1 on this success path). ReturnPicture has already run before
    # reclaim. Keep at most one dequeued descriptor local to this thread.
    op(0x168c4, 'strb sl,[r2,#24]')
    op(0x16790, 'b 0x16594')
    place(0x16594,0x165b8,"""
        ldr r3, [sp,#48]
        cmp r3, #0
        streq r0, [sp,#48]
        blne 0x129b4
        b 0x166a4
    """)
    op(0x1686c,'bl 0x16a40')
    place(0x16a40,0x16a68,"""
        ldr r2, [sp,#48]
        cmp r2, #0
        beq 0x12e94
        mov r0, r2
        str r6, [sp,#48]
        bx lr
    """)
    # Only the local slot can be freed on exit. Queued items still belong
    # to DRM. Leave the original thread status bits and pthread_exit intact.
    place(0x16744,0x16768,"""
        ldr r0, [sp,#48]
        cmp r0, #0
        blne 0x129b4
        mov r0, #0
        bl 0x12a14
    """)
    # Switch change: preserve the previous manual brightness. Update under the
    # same mutex used by the three original controls, then save outside the lock.
    place(0x16a68,0x16ad0, """
        push {r4-r6,lr}
        bl 0x5942c
        mov r1, #1
        bl 0x3350c
        cmp r0, #0
        movne r5, #0xec00
        moveq r5, #0
        ldr r4, cfg
        mov r0, r4
        bl 0x2da68
        ldrh r6, [r4, #30]
        strh r5, [r4, #30]
        mov r0, #0
        strb r0, [r4, #84]
        mov r0, r4
        bl 0x2da70
        bl 0x2d590
        cmp r6, r5
        mov r0, r4
        pop {r4-r6,lr}
        bxEQ lr
        b 0x2da78
    cfg: .word 0x250410
    """)
    place(0x16ad0,0x16b00,'省电模式'.encode()+b'\0')
    place(0x2d5ec,0x2d630, """
        push {r4,lr}
        bl 0x78024
        mov r4, r0
        mov r1, #22
        mov r2, #396
        bl 0x368a0
        mov r0, r4
        bl 0x1c404
        mov r0, r4
        ldr r1, hint
        pop {r4,lr}
        b 0x783c4
    hint: .word 0x163e8
    """)
    place(0x2d630,0x2d6e0,b'')
    place(0x163e8,0x16454,'视频最高 15 FPS，亮度最高 4 档\n空闲 30 秒后降至 3 档'.encode()+b'\0')
    # The caller passes the original LVGL usleep time. Do not touch playback
    # deadlines. A 50 ms UI floor applies off-screen, 66 ms after Eco dimming.
    # The visible screens retain the original LVGL handler timings.
    op(0x1851c,'bl 0x16b00')
    place(0x16b00,0x16ba0, """
        push {r4-r6,lr}
        mov r4, r0
        ldr r5, cfg
        bl 0x1ccb8
        bl 0x16c04
        ldrh r2, [r5, #30]
        cmp r2, #0xec00
        movne r6, #0
        bne pace
        bl 0x43c08
        bl 0x45e7c
        ldr r1, timeout
        cmp r0, r1
        movhs r6, #1
        movlo r6, #0
        ldrb r2, [r5, #84]
        cmp r6, r2
        beq pace
        strb r6, [r5, #84]
        ldr r0, [r5, #12]
        bl 0x2d554
    pace:
        ldrb r3,[r5,#87]
        cmp r3,#0
        cmpne r4,#16000
        movhi r4,#16000
        ldrb r3, [r5, #85]
        cmp r3, #1
        bne finish
        cmp r6, #0
        ldreq r2, period
        ldrne r2, idle
        cmp r4, r2
        movlo r4, r2
    finish:
        mov r0, r4
        pop {r4-r6,lr}
        b 0x12ed0
    period: .word 50000
    timeout: .word 30000
    cfg: .word 0x250410
    idle: .word 66000
    """)
    # Brightness cap injected at both the startup and normal update call sites.
    # Only reduce a user's level. Bound a damaged config to valid nonblank levels.
    op(0x2da08,'bl 0x2d554')
    op(0x2da8c,'b 0x2d554')
    place(0x2d550,0x2d590, """
        bx lr
        ldr r2, cfg
        ldrh r1, [r2, #30]
        cmp r1, #0xec00
        movne r3, #9
        bne bound
        ldrb r1, [r2, #84]
        cmp r1, #0
        moveq r3, #4
        movne r3, #3
    bound:
        cmp r0, #1
        movlt r0, #1
        cmp r0, r3
        movgt r0, r3
        b 0x2d770
    cfg: .word 0x250410
    """)
    # The default LVGL performance label refreshes every 300 ms. Suspend its
    # timer in Eco or when hidden. Bring it back in normal menus.
    place(0x2d590,0x2d5ec, """
        push {r4,lr}
        bl 0x43c08
        cmp r0, #0
        popeq {r4,pc}
        ldr r1, [r0, #0x32c]
        cmp r1, #0
        popeq {r4,pc}
        mov r4, r0
        ldr r1, cfg
        ldrh r2, [r1, #30]
        cmp r2, #0xec00
        ldrbne r2, [r1,#85]
        cmpne r2, #1
        bne normal
        bl 0x8ec6c
        mov r0, r4
        pop {r4,lr}
        b 0x8eb58
    normal:
        bl 0x8ea20
        mov r0, r4
        pop {r4,lr}
        b 0x8ec28
    cfg: .word 0x250410
    """)
    # Level 4 only for a missing / damaged configuration. Never rewrite a
    # valid saved manual value, even if it is brighter than the new default.
    op(0x2d950,'mov r2, #4')
    # Clear mode on a failed validation and apply the actual preset on first boot.
    op(0x2d95c,'str r3, [r4, #28]')
    op(0x2d944,'mov r3, #0')
    op(0x2d988,'b 0x2da78')
    # Require a full config record. Retain the original magic and version checks.
    op(0x2d9a0,'bl 0x16bf0')
    place(0x16bf0,0x16c04, """
        cmp r0, #1
        ldrdeq r2, r3, [r4]
        movne r2, #0
        movne r3, #0
        bx lr
    """)
    # From the LVGL worker only. Save the last visibility in the same BSS
    # padding as the dim flag. 0 = new, 1 = off-screen, 2 = menu. Only touch
    # this spinner, never pause the app's playback/low-battery timers.
    place(0x16c04,0x16c6c,"""
        push {r4,lr}
        bl 0x1cdf4
        cmp r0, #0
        moveq r0, #2
        ldrb r1, [r5,#85]
        cmp r1, r0
        popeq {r4,pc}
        strb r0, [r5,#85]
        ldr r0, spin
        ldr r0, [r0]
        cmp r0, #0
        mov r1, #0
        blne 0x55564
        pop {r4,lr}
        b 0x2d590
    spin: .word 0x298f14
    """)
    # Refuse a null stream before fwrite, remove the per-update settings dump.
    place(0x2d6fc,0x2d758, """
        cmp r0, #0
        popeq {r4-r6,pc}
        mov r6, r0
        ldr r3, magic
        ldrd r2,r3,[r3]
        strd r2,r3,[r4]
        mov r5, #2
        str r5, [r4,#8]
        mov r1, #32
        mov r2, #1
        mov r3, r6
        mov r0, r4
        bl 0x12e64
        mov r0, r6
        pop {r4-r6,lr}
        b 0x12ee8
    magic: .word 0x2d758
    """)
    from roster import roster,clean
    roster(op,place,app)
    from handoff import handoff
    handoff(op,place)
    clean(bytes(buf))
    return bytes(buf)
if __name__=='__main__':
    import sys
    raw=Path(sys.argv[1]).read_bytes()
    a,b,img=patch_ubi(raw,eco)
    Path(sys.argv[2]).write_bytes(img)
    print(hashlib.sha256(img).hexdigest())
