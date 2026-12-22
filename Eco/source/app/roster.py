"""Static UI cleanup and bounded operator list for the pinned a2.1 ELF."""
from build import check
import re
G=0x298f5c
def clean(data):
    for needle in [bytes.fromhex('e799bde993b6'),'\u767d\u94f6'.encode('utf-16le'),bytes.fromhex('b0d7d2f8')]:
        if needle in data:raise ValueError('unexpected text')
    check(not re.search(rb'(?i)(?:https?|ftps?)://|www\.', data),'unexpected URL')

def roster(op,place,app):
    for addr,size,val in [
        (0xb6d72,91,'电子通行证播放程序'),
        (0xb7324,51,''),(0xb7358,28,''),
        (0x228c59,443,'基于 F1C200S 的明日方舟电子通行认证终端\n电子通行证与鹰角网络没有任何直接或间接的关联。相关游戏素材版权属于鹰角网络。'),
        (0x2332f3,18,'')]:
        check(len(app[addr-65536:].split(b'\0',1)[0])==size,hex(addr))
        place(addr,0x228d10 if addr==0x228c59 else addr+size+1,val.encode()+b'\0')
    # No throwaway children, images or example captions. Dot long names
    # with LVGL's own writable text copy, avoiding a perpetual marquee.
    place(0x1bb8c,0x1bba4,'b 0x1bba4')
    place(0x1bc08,0x1bc18,'b 0x1bc18')
    op(0x1bc44,'mov r1,#1')
    place(0x1bc58,0x1bc70,'add sp,sp,#8;pop {r4-r8,pc}')
    # Three rows fit without scrolling. A solid higher contrast focus
    # color gives immediate feedback even in power-saving mode.
    op(0x1bd34,'mov r1,#0')
    op(0x1bd40,'mov r1,#0')
    place(0x1c228,0x1c22c,(0xff106aaf).to_bytes(4,'little'))
    op(0x1bd68,'b 0x1bec0')

    # g_ui_oplist: prts, 3x16-byte widget sets, 3 persistent callback
    # ids, cursor, n, cached page, counter, ... , n_widgets at 0x804.
    # Leave the original outer widget factory and group builder in place.
    place(0x1e798,0x1e820,"""
        push {r4-r8,lr}
        sub sp,sp,#16
        ldr r6,g
        str r0,[r6]
        add r0,r0,#0x3a000
        ldr r8,[r0,#8]
        cmp r8,#128
        movhi r8,#0
        str r8,[r6,#68]
        mvn r1,#0
        str r1,[r6,#72]
        ldr r3,obj
        str r3,[sp,#12]
        ldr r0,[r3,#68]
        bl 0x3f24c
        mov r7,#0
        cmp r8,#3
        movhi r8,#3
        str r8,[r6,#0x804]
        cmp r8,#0
        bne 0x1e890
    done:
        add sp,sp,#16
        pop {r4-r8,pc}
    g: .word 0x298f5c
    obj: .word 0x298e84
    """)
    # Attach one event per physical row. Its ID is updated on page changes.
    # Only skip the LVGL transition allocation on this scene. The
    # standard invalidation, size update and event paths remain active.
    op(0x3267c,'blt 0x1e984')
    place(0x1e984,0x1e99c,"""
        ldr r3,screen
        ldr r3,[r3]
        cmp r3,#1
        beq 0x32680
        b 0x3269c
    screen: .word 0x24b5d0
    """)
    place(0x1e94c,0x1e984,"""
        ldr r0,[r6,#4]
        ldr r1,cb
        mov r2,#1
        ldr r3,g
        add r3,r3,#48
        add r3,r3,r7,lsl #2
        bl 0x3599c
        add r6,r6,#16
        cmp r7,r8
        blo 0x1e890
        add sp,sp,#16
        pop {r4-r8,pc}
    cb: .word 0x1e74c
    g: .word 0x298f5c
    """)
    # An empty path must not be interpreted as an in-memory image.
    place(0x1e99c,0x1e9b8,"""
        ldrb r2,[r1]
        cmp r2,#0
        ldreq r1,fallback
        b 0x75e90
    fallback: .word 0x24a234
    """)
    place(0x1ea30,0x1ea60,"""
        ldr r2,g
        ldr r1,[r2]
        add r1,r1,#0x3a000
        ldr r0,[r1,#12]
        ldr r1,[r2,#68]
        cmp r0,r1
        movhs r0,#0
        b 0x228d10
    g: .word 0x298f5c
    """)
    # Wrap the existing keypad / encoder paths only for the operator scene
    # and its input group. Index n is the original Main Menu control.
    for a in [0x50b98,0x50634]:op(a,'bl 0x1e820')
    for a in [0x50bdc,0x50614]:op(a,'bl 0x1e828')
    place(0x1e820,0x1e890,"""
        mvn r1,#0
        b move
        mov r1,#1
    move:
        ldr r2,screen
        ldr r2,[r2]
        cmp r2,#1
        ldreq r2,grp
        ldreq r2,[r2]
        cmpeq r0,r2
        bne other
        ldr r2,g
        ldr r0,[r2,#64]
        ldr r3,[r2,#68]
        adds r0,r0,r1
        movmi r0,r3
        cmp r0,r3
        movhi r0,#0
        b 0x228d10
    other:
        cmp r1,#1
        beq 0x317fc
        b 0x318e0
    g: .word 0x298f5c
    screen: .word 0x24b5d0
    grp: .word 0x298e80
    """)
    # On demand page counter. No timer, no new controls on re-entry.
    place(0x1bd6c,0x1bec0,"""
        cmp r5,#3
        bxls lr
        push {r6,lr}
        ldr r0,[r4,#76]
        cmp r0,#0
        bne display
        ldr r0,parent
        ldr r0,[r0]
        bl 0x78024
        str r0,[r4,#76]
        mov r1,#288
        mov r2,#14
        bl 0x368a0
        ldr r0,[r4,#76]
        bl 0x1c404
    display:
        add r0,r5,#2
        mov r1,#3
        bl 0x12a2c
        mov r3,r0
        ldr r2,[r4,#72]
        add r2,r2,#1
        adr r1,fmt
        ldr r0,[r4,#76]
        pop {r6,lr}
        b 0x78354
    parent: .word 0x298e88
    fmt: .word 0x2f206425,0x00642520
    """)
    # This fixed ET_EXEC maps [0x10000,0x239884) as read/execute.
    # Reuse only space beyond the new system description's terminator.
    place(0x228d10,0x228e15,"""
        push {r4-r10,lr}
        ldr r4,g
        str r0,[r4,#64]
        ldr r5,[r4,#68]
        cmp r0,r5
        ldreq r0,back
        ldreq r0,[r0]
        beq focus
        mov r1,#3
        bl 0x12a2c
        add r10,r4,r1,lsl #4
        ldr r2,[r4,#72]
        cmp r0,r2
        beq pick
        str r0,[r4,#72]
        add r6,r0,r0,lsl #1
        ldr r7,[r4]
        mov r1,#0x740
        mla r7,r6,r1,r7
        add r7,r7,#8
        mov r8,#0
        mov r9,r4
    row:
        ldr r0,[r9,#4]
        bl 0x3e7cc
        mov r1,#1
        cmp r6,r5
        blo valid
        bl 0x33d18
        b next
    valid:
        bl 0x33374
        ldr r1,[r7]
        add r0,r4,#52
        str r1,[r0,r8,lsl #2]
        ldr r0,[r9,#16]
        add r1,r7,#4
        bl 0x78064
        ldr r0,[r9,#12]
        add r1,r7,#60
        bl 0x78064
        ldr r0,[r9,#8]
        add r1,r7,#0x13c
        bl 0x1e99c
    next:
        add r8,r8,#1
        add r6,r6,#1
        add r7,r7,#0x740
        add r9,r9,#16
        ldr r1,[r4,#0x804]
        cmp r8,r1
        blo row
        bl 0x1bd6c
    pick:
        ldr r0,[r10,#4]
    focus:
        pop {r4-r10,lr}
        b 0x31fa4
    g: .word 0x298f5c
    back: .word 0x298ef4
    """)
