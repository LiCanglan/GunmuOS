"""UI-thread transitions for this exact fixed-address ARM926 player."""
def navigation(op, place):
    # Set LV_PART_INDICATOR to the only linked font with U+F078. Preserve
    # the Chinese body/selection font, original symbol and drop-down logic.
    for addr in (0x1b680,0x1b734,0x1b7e8):
        op(addr,'bl 0x163c0')
    place(0x163c0,0x163e8,"""
        push {r4,lr}
        mov r4,r0
        bl 0x3e1b4
        mov r0,r4
        ldr r1,font
        mov r2,#0x20000
        pop {r4,lr}
        b 0x3e1b4
    font: .word 0x24a728
    """)

    # Keep loadScreen's 1-based and load_screen's 0-based entry points.
    # Switch LVGL screens without blending two 360x640 framebuffers.
    place(0x1c89c,0x1c8c4,"""
        sub r0,r0,#1
        cmp r0,#7
        bxhi lr
        ldr r1,objects
        ldr r2,index
        strh r0,[r2]
        ldr r0,[r1,r0,lsl #2]
        b 0x451d0
    objects: .word 0x298e84
    index: .word 0x24b4d4
    """)
    place(0x1cc1c,0x1cc28,"add r0,r0,#1; b 0x1c89c")
    op(0x1cc8c,'b 0x1cc1c')
    # UI-only BSS padding: cfg+86 pending, +87 active (0 = none, else id+1).
    # 24b5e4..7 holds start and last submitted Y, 253eac holds start tick.
    # 299764 saves the main menu button while its child page is open.
    # Queue just one destination, with warnings taking priority.
    place(0x1cc90,0x1ccb8,"""
        cmp r0,#7
        bxhi lr
        ldr r1,cfg
        ldrb r2,[r1,#86]
        cmp r2,#8
        addne r0,r0,#1
        strbne r0,[r1,#86]
        bx lr
    cfg: .word 0x250410
    """)
    # Screen selection runs at the end of the LVGL iteration. Never run
    # lv_screen_load from a POSIX timer callback or during an input event.
    # On a reversal, start at the last submitted Y, not the old destination.
    place(0x1ccb8,0x1cdb0,"""
        push {r4-r10,lr}
        ldr r4,cfg
        ldrh r0,[r4,#86]
        cmp r0,#0
        popeq {r4-r10,pc}
        ldr r5,scene
        ldr r6,clock
        ldr r7,heights
        lsr r8,r0,#8
        ands r9,r0,#255
        beq update
        mov r0,#0
        strb r0,[r4,#86]
        cmp r9,r8
        beq update
        ldr r10,[r5]
        cmp r8,#0
        bne resume
        add r0,r10,#1
        cmp r9,r0
        popeq {r4-r10,pc}
        lsl r0,r10,#1
        ldrh r1,[r7,r0]
        strh r1,[r5,#22]
    resume:
        ldrh r0,[r5,#22]
        strh r0,[r5,#20]
        mov r8,r9
        strb r8,[r4,#87]
        bl 0x1cc28
        bl 0x66ddc
        str r0,[r6]
    update:
        sub r9,r8,#1
        lsl r0,r9,#1
        ldrh r10,[r7,r0]
        ldrh r0,[r4,#30]
        cmp r0,#0xec00
        cmpne r8,#8
        beq finish
        ldrh r0,[r5,#20]
        cmp r0,r10
        beq finish
        bl 0x66ddc
        ldr r1,[r6]
        sub r0,r0,r1
        cmp r0,#224
        bhs finish
        bl 0x1d6f8
        pop {r4-r10,pc}
    finish:
        mov r3,r10
        bl 0x1d740
        cmp r0,#0
        popne {r4-r10,pc}
        mov r0,#0
        strb r0,[r4,#87]
        cmp r8,#4
        moveq r0,#3
        bleq 0x1cc1c
        pop {r4-r10,pc}
    cfg: .word 0x250410
    scene: .word 0x24b5d0
    clock: .word 0x253eac
    heights: .word 0x2281aa
    """)
    # Called with r8 = destination+1. Preserve outgoing contents on close.
    # Ensure a freshly rendered menu is in the queue before revealing it.
    place(0x1cc28,0x1cc8c,"""
        push {r4,lr}
        mov r0,#0
        bl 0x4e894
        cmp r0,#0
        ldrne r1,[r0,#8]
        cmpne r1,#1
        bleq 0x4ec10
        ldr r4,anchor
        cmp r8,#4
        cmpne r8,#8
        moveq r1,#0
        streq r1,[r4]
        cmp r8,#4
        popeq {r4,pc}
        mov r0,r8
        bl 0x1c89c
        bl 0x1c8c4
        bl 0x1c914
        mov r0,#0
        pop {r4,lr}
        b 0x43914
    anchor: .word 0x299764
    """)

    # Original callback entries, minus redundant debug messages. Store the
    # menu button on downward navigation only, never Restart or Shutdown.
    for addr,target in [(0x1d6a8,1),(0x1d6f0,2),(0x1d738,6),
                        (0x1d780,5),(0x1d7c8,0),(0x1df04,4)]:
        place(addr,addr+8,f'mov r1,#{target}; b 0x1d6b0')
    place(0x1d6b0,0x1d6f0,"""
        push {r4,lr}
        mov r4,r1
        bl 0x5942c
        ldr r1,anchor
        cmp r4,#0
        strne r0,[r1]
        mov r1,#32
        bl 0x33200
        mov r0,r4
        pop {r4,lr}
        b 0x1cc90
    anchor: .word 0x299764
    """)
    # 224 ms, rounded Q10 time -> Q12 smoothstep. 4681/1024 is 1024/224
    # to within 0.004 of one timer unit over the entire interval.
    place(0x1d6f8,0x1d738,"""
        ldr r1,scale
        mul r2,r0,r1
        add r2,r2,#512
        lsr r0,r2,#10
        mul r1,r0,r0
        rsb r2,r0,#1536
        mul r3,r1,r2
        lsr r3,r3,#17
        ldrh r1,[r5,#20]
        sub r2,r10,r1
        mul r0,r2,r3
        add r0,r0,#2048
        add r3,r1,r0,asr #12
        b 0x1d740
    scale: .word 4681
    """)
    # Submit only changed coordinates via the original DRM layer 2 queue.
    # A transient allocation failure leaves the motion active for retry.
    place(0x1d740,0x1d780,"""
        ldrh r0,[r5,#22]
        cmp r0,r3
        moveq r0,#0
        bxeq lr
        push {r4,lr}
        mov r4,r3
        ldr r0,warp
        ldr r0,[r0]
        mov r1,#2
        mov r2,#0
        bl 0x15940
        cmp r0,#0
        strheq r4,[r5,#22]
        pop {r4,pc}
    warp: .word 0x25eca4
    """)
    place(0x1d788,0x1d7c8,b'')
    place(0x1c8c4,0x1c8e4,"""
        cmp r8,#1
        bxne lr
        ldr r0,[r4]
        mov r1,#0
        str r1,[r4]
        cmp r0,#0
        bne 0x31fa4
        bx lr
    """)
    place(0x1d7d0,0x1d810,b'')
    place(0x1df0c,0x1df4c,b'')

    # A Linux autorepeat (value 2) is not a physical release. Keep reading
    # until a real edge is found or the nonblocking device is empty.
    op(0x162c4,'bne 0x1c8e4')
    place(0x1c8e4,0x1c900,'cmp r3,#0; beq 0x1631c; b 0x16278')
    # The encoder's original special exit key and playback shortcuts stay.
    # ESC first leaves edit mode. Photos and operator list return to their
    # actual entry point, either the main menu or hidden playback.
    place(0x1ce9c,0x1cff4,"""
        cmp r0,#3
        beq exitkey
        ldr r1,cfg
        ldrb r2,[r1,#87]
        cmp r2,#4
        beq consume
        ldr r1,scene
        ldr r1,[r1]
        cmp r1,#7
        beq hide
        cmp r1,#3
        beq shortcut
        cmp r1,#4
        beq photo
        cmp r0,#27
        bxne lr
        push {r4,lr}
        ldr r0,group
        ldr r0,[r0]
        mov r4,r0
        bl 0x32140
        cmp r0,#0
        mov r0,r4
        pop {r4,lr}
        movne r1,#0
        bne 0x31ecc
        ldr r1,scene
        ldr r1,[r1]
        cmp r1,#0
        beq hide
        cmp r1,#1
        beq parent
        mov r0,#0
        b 0x1cc90
    photo:
        cmp r0,#27
        cmpne r0,#10
        beq parent
        cmp r0,#19
        cmpne r0,#20
        beq 0x1de1c
        bx lr
    parent:
        ldr r1,anchor
        ldr r1,[r1]
        cmp r1,#0
        movne r0,#0
        bne 0x1cc90
    hide:
        mov r0,#3
        b 0x1cc90
    shortcut:
        cmp r0,#27
        moveq r0,#0
        beq 0x1cc90
        cmp r0,#10
        moveq r0,#4
        beq 0x1cc90
        cmp r0,#19
        cmpne r0,#20
        moveq r0,#1
        beq 0x1cc90
        bx lr
    consume:
        push {r4,lr}
        bl 0x4e90c
        pop {r4,lr}
        b 0x4ec10
    exitkey:
        mov r1,#0
        ldr r2,running
        str r1,[r2]
        ldr r2,exitcode
        str r0,[r2]
        bx lr
    cfg: .word 0x250410
    scene: .word 0x24b5d0
    group: .word 0x298e80
    anchor: .word 0x299764
    running: .word 0x24b4ac
    exitcode: .word 0x24b58c
    """)

    # The sysinfo updater opens /dev/mmcblk0 and calls statvfs several
    # times. Poll it on entry and once per second, not at slide cadence.
    # Only that screen's otherwise unused LVGL user_data stores this tick.
    place(0x1ce10,0x1ce44,"""
        push {r0,r1,r4,lr}
        bl 0x59448
        ldr r4,scene
        str r0,[r4]
        cmp r0,#2
        ldreq r1,info
        ldreq r1,[r1]
        moveq r2,#0
        streq r2,[r1,#16]
        b 0x1ce44
    scene: .word 0x24b5d0
    info: .word 0x298e8c
    """)
    op(0x1c920,'b 0x1cdb0')
    place(0x1cdb0,0x1cdf4,"""
        cmp r0,#2
        bne 0x1c05c
        push {r4,lr}
        ldr r4,info
        ldr r4,[r4]
        bl 0x66ddc
        ldr r1,[r4,#16]
        sub r2,r0,r1
        cmp r1,#0
        cmpne r2,#1000
        poplo {r4,pc}
        str r0,[r4,#16]
        pop {r4,lr}
        b 0x197b8
    info: .word 0x298e8c
    """)

    # Media overlays have separate 20 ms timers. Keep their timeline and
    # original tables intact. In Eco, omit alternate *intermediate* coordinate
    # and alpha submits for long enough effects. Always keep both endpoints.
    # Normal fades used to post their final value twice, even on success.
    for motion in [True,False]:
        idx=12 if motion else 8
        start,end=(0x17bb4,0x17c74) if motion else (0x17c74,0x17d40)
        place(start,end,f"""
            push {{r4-r6,lr}}
            mov r4,r0
            mov r5,r1
            ldr r6,[r4,#{idx}]
            ldr r3,[r4,#{idx+4}]
            subs r3,r3,#1
            bmi checkend
            cmp r5,#0
            cmpeq r6,r3
            movhs r6,r3
            bhs submit
            cmp r3,#4
            blo submit
            tst r6,#1
            beq submit
            ldr r0,cfg
            ldrh r0,[r0,#30]
            cmp r0,#0xec00
            beq advance
        submit:
            mov r0,r4
            mov r1,r6
            bl apply
            cmp r0,#0
            cmpne r5,#0
            beq advance
            mov r0,r4
            mov r1,r6
            bl apply
        advance:
            add r6,r6,#1
            str r6,[r4,#{idx}]
        checkend:
            cmp r5,#0
            popeq {{r4-r6,pc}}
            ldr r0,[r4,#4]
            bl 0x129b4
        """+("""
            ldr r0,[r4,#8]
            bl 0x129b4
        """ if motion else "")+"""
            mov r0,r4
            pop {r4-r6,lr}
            b 0x129b4
        cfg: .word 0x250410
        apply:
            lsl ip,r1,#1
            ldr r2,[r0,#4]
            ldr r1,[r0]
            ldrsh r2,[r2,ip]
        """+("""
            ldr r3,[r0,#8]
            ldr r0,[r0,#20]
            ldrsh r3,[r3,ip]
            b 0x15940
        """ if motion else """
            ldr r0,[r0,#16]
            b 0x159d8
        """))
