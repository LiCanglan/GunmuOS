#pragma once
#include <stdint.h>
#include "epass_fw_header.h"
typedef struct { uint32_t mib, dma, end; } gm_region;
static inline gm_region gm_layout(const epass_boot_handoff_t *h, int valid) {
    if (valid && h && h->dram_mib==64 && h->soc_id==EPASS_SOC_SUNIV_F1C200S)
        return (gm_region){64,0x83000000u,0x84000000u};
    return (gm_region){32,0x81600000u,0x82000000u};
}
extern gm_region gm_ram;
#ifndef EPASS_BOOTLOADER_BUILD
#define GM_HEAP_LIMIT ((uint8_t *)(uintptr_t)gm_ram.dma)
#define GM_DMA_BEGIN GM_HEAP_LIMIT
#define GM_DMA_END ((uint8_t *)(uintptr_t)gm_ram.end)
#else
#define GM_HEAP_LIMIT __heap_end__
#define GM_DMA_BEGIN __dma_pool_start__
#define GM_DMA_END __dma_pool_end__
#endif
