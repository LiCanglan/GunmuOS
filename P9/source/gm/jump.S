.syntax unified
.cpu arm926ej-s
.arm
.text
.global lx_jump
.type lx_jump,%function
lx_jump:
    mov r3,r0
    mov r2,r1
    msr cpsr_c,#0xd3
    mov r0,#0
    mvn r1,#0
    mcr p15,0,r0,c7,c10,4
    mrc p15,0,r4,c1,c0,0
    bic r4,r4,#0x1000
    bic r4,r4,#0x0005
    mcr p15,0,r4,c1,c0,0
    nop
    nop
    mcr p15,0,r0,c7,c7,0
    mcr p15,0,r0,c8,c7,0
    bx r3
.size lx_jump,.-lx_jump
