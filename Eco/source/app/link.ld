ENTRY(startup)
__aeabi_uidiv = 0x12e34;
__aeabi_idiv = 0x12e4c;
SECTIONS {
    .bank0 0x129000 : { *(.bank0) }
    .bank1 0x12a000 : { *(.bank1) }
    .bank2 0x12b000 : { *(.bank2) }
    .bank3 0x12c000 : { *(.bank3) }
    .bank4 0x12d000 : { *(.bank4) }
    .bank5 0x12e000 : { *(.bank5) }
    .bank6 0x12f000 : { *(.bank6) }
    .bank7 0x130000 : { *(.bank7) }
    .bank8 0x131000 : { *(.bank8) }
    .bank9 0x132000 : { *(.bank9) }
    .bank10 0x133000 : { *(.bank10) }
    .bank11 0x137000 : { *(.bank11) }
    .bank12 0x138000 : { *(.bank12) }
    .bank13 0x139000 : { *(.bank13) }
    .bank14 0x13a000 : { *(.bank14) }
    .bank15 0x13b000 : { *(.bank15) }
    .bank16 0x13c000 : { *(.bank16) }
    .code 0x136000 : { *(.text*) }
    .strings 0x134000 : { *(.rodata*) }
    /DISCARD/ : { *(.ARM.exidx*) *(.comment*) *(.ARM.attributes*) }
}
