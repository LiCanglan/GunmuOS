#pragma once
#include <malloc.h>
#include "gm_ram.h"
#include "bsp_dma_pool.h"

extern uint8_t __heap_start__[];

/* Count reserved low memory, image, BSS and static stacks. Newlib heap_3
 * includes task stacks. Only use live chunks and allocated DMA blocks,
 * not the break high-water mark or the entire reserved DMA pool. */
static inline uint32_t gm_used_ram_bytes(void){
    uintptr_t fixed=(uintptr_t)__heap_start__-0x80000000u;
    struct mallinfo heap=mallinfo();
    return fixed+heap.uordblks+bsp_dma_pool_used();
}
