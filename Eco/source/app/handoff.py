"""Retire the video plane before destroying the Cedar decoder, a2.1 only."""
def handoff(op,place):
    # Both start callbacks converge here. First mount now precedes any
    # decoding, so a late SetPlane cannot replace the first submitted frame.
    place(0x13a0c,0x13a38,"""
        push {r4,lr}
        mov r4,r0
        ldr r0,mp
        bl 0x1757c
        cmp r0,#0
        mov r1,r4
        ldreq r0,mp
        pop {r4,lr}
        beq 0x17184
        bx lr
    mp: .word 0x250468
    """)
    place(0x13a70,0x13a88,"""
        push {r4,lr}
        mov r4,r0
        bl 0x13638
        mov r0,r4
        pop {r4,lr}
        b 0x13a0c
    """)
    # The original 384x640 NV12 mount was also the six ARGB asset cache.
    # Keep the DRM allocation for an opaque black initial frame and later
    # snapshots. Use ordinary process memory for the process-lifetime cache.
    op(0x13298,'b 0x13a88')
    place(0x13a38,0x13a70,"""
        mov r0,#0x5a000
        bl 0x12e94
        cmp r0,#0
        beq 0x13274
        mov r1,r0
        mov r0,r6
        mov r2,#0x5a000
        bl 0x2da90
        b 0x1329c
    """)
    place(0x13a88,0x13ae4,"""
        cmp r1,#0
        beq 0x13274
        cmn r1,#1
        beq 0x13274
        mov r0,r1
        mov r1,#16
        mov r2,#0x3c000
        bl 0x12b34
        add r0,r0,#0x3c000
        mov r1,#128
        mov r2,#0x1e000
        bl 0x12b34
        b 0x13a38
    """)
    # Consolidate the unused, duplicate start implementation into play_video.
    # Preserve the alternate entry, its stored-path validation and busy result.
    place(0x17710,0x17750,"""
        cmp r0,#0
        mvneq r0,#0
        bxeq lr
        add r1,r0,#0x3800
        ldr r2,[r1,#0x140]
        cmp r2,#0
        movne r0,#0
        bxne lr
        ldrb r2,[r1,#64]!
        cmp r2,#0
        mvneq r0,#0
        bxeq lr
        b 0x17184
    """)
    # After both joins no new frames can enter the display queue. On a
    # successful vertical blank the display worker can retire the final
    # picture. g_video_buf[2] is unused in the pinned executable.
    # 0 idle, 1 requested, 2 committed (await next blank), 3 failed,
    # 4/5 retry the captured image on the next successful VBlank.
    op(0x15740,'beq 0x17750')
    place(0x17750,0x178c0,"""
        ldr r6,state
        ldr r0,[r6]
        cmp r0,#0
        beq 0x15760
        cmp r0,#2
        beq complete
        cmp r0,#3
        beq 0x15760
        ldr r8,[r6,#12]
        add r9,r8,#0x3c000
        bhi submit
        ldr r0,[r5,#48]
        cmp r0,#0
        bne 0x15760
        ldr r4,[r5,#0x15c]
        cmp r4,#0
        beq ack
        ldr r1,[r4,#8]
        ldr r2,[r4,#12]
        cmp r1,#0
        cmpne r2,#0
        beq submit
        mov r0,r8
        mov r2,#0x3c000
        bl 0x12e88
        mov r0,r9
        ldr r1,[r4,#12]
        mov r2,#0x1e000
        bl 0x12e88
    submit:
        mov r1,#0
        mov r0,#1
        str r0,[sp,#16]
        str r1,[sp,#24]
        str r0,[sp,#28]
        str r8,[sp,#32]
        str r9,[sp,#36]
        str r1,[sp,#40]
        ldr r0,[r5]
        ldr r1,commit
        add r2,sp,#16
        bl 0x12d80
        cmp r0,#0
        movge r0,#2
        bge update
        ldr r0,[r6]
        cmp r0,#1
        moveq r0,#6
        sub r0,r0,#1
    update:
        str r0,[r6]
        b 0x15760
    complete:
        ldr r1,[r5,#0x15c]
        mov r0,#0
        str r0,[r5,#0x15c]
        add r0,r5,#0xb8
        bl 0x2c7d8
    ack:
        mov r0,#0
        str r0,[r6]
        b 0x15760
    commit: .word 0x40086440
    state: .word 0x250450
    """)
    # Keep draining the 2-slot return queue so the worker cannot deadlock
    # with the stop caller. Never return a prior clip's picture to a new
    # decoder. If VBlank stalls keep the old owner alive, allow retry.
    # If the display is unresponsive at shutdown, avoid forcing a second
    # cleanup of a buffer still being scanned out. Linux reclaims it on exit.
    op(0x17600,'b 0x178c0')
    place(0x178c0,0x17900,"""
        cmp r0,#0
        popne {r4,pc}
        mov r0,r4
        b 0x17604
    """)
    op(0x17590,'b 0x17900')
    op(0x175d4,'b 0x17918')
    place(0x17900,0x17918,"""
        cmp r0,#2
        beq 0x17918
        cmp r0,#0
        b 0x17594
    """)
    place(0x17918,0x17b98,"""
        push {r7-r9,lr}
        sub sp,sp,#8
        ldr r7,state
        ldr r8,[r6,#0x948]
        mov r9,#250
        mov r4,#2
        str r4,[r6,#0x940]
        ldr r0,[r7]
        cmp r0,#0
        cmpne r0,#3
        moveq r0,#1
        streq r0,[r7]
    again:
        ldr r4,[r7]
    drain:
        add r0,r8,#0xb8
        mov r1,sp
        bl 0x2c98c
        cmp r0,#0
        bne drained
        ldr r0,[sp]
        ldr r1,[r0,#20]
        cmp r1,#0
        ldrne r0,[r5]
        blne 0x12a50
        ldr r0,[sp]
        bl 0x129b4
        b drain
    drained:
        cmp r4,#0
        beq done
        cmp r4,#3
        beq failed
        mov r0,#1000
        bl 0x12ed0
        subs r9,r9,#1
        bne again
    failed:
        add sp,sp,#8
        pop {r7-r9,lr}
        mvn r0,#0
        pop {r4-r6,pc}
    done:
        add sp,sp,#8
        pop {r7-r9,lr}
        mov r0,r5
        b 0x175d8
    state: .word 0x250450
    """)
