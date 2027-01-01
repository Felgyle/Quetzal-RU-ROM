ENTRY(hook_render_fetch)
MEMORY {
    ROM_CODE (rx) : ORIGIN = 0x09FF5300, LENGTH = 0x4F00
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
        *(.ARM.exidx*)
        *(.ARM.extab*)
        *(.note*)
        *(.eh_frame*)
    }
}
