ENTRY(hook_render_fetch)
MEMORY {
    ROM_CODE (rx) : ORIGIN = 0x09FF5300, LENGTH = 0x2700
}
SECTIONS {
    .text 0x09FF5300 : {
        *(.text.stubs)
        *(.text*)
        *(.rodata*)
    } > ROM_CODE
    /DISCARD/ : {
        *(.comment)
        *(.ARM.attributes)
        *(.note*)
        *(.eh_frame*)
    }
}
