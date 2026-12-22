/* Test the allocator compiled from the shipped kernel include. */
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
typedef uintptr_t dma_addr_t;
struct drm_device {void *dev;};
#define DEFINE_MUTEX(x) int x
#define mutex_lock(p) assert((*p)++==0)
#define mutex_unlock(p) assert(--(*p)==0)
#define PAGE_ALIGN(a) (((a)+4095u)&~4095u)
#define ARRAY_SIZE(a) (sizeof(a)/sizeof(a[0]))
#define dma_wmb() do{}while(0)
#define pr_info_once(str) do{}while(0)
#define GFP_KERNEL 0
#define __GFP_NOWARN 0
static int denied,live,allocs;
static void *dma_alloc_wc(void *d,size_t n,dma_addr_t *bus,int gfp){
 if(denied)return NULL;
 void *p=calloc(1,n);assert(p);*bus=(uintptr_t)p;live++;allocs++;return p;
}
static void dma_free_wc(void *d,size_t n,void *p,dma_addr_t bus){
 assert((uintptr_t)p==bus);free(p);assert(--live>=0);
}
#include "eco_wc.inc"
int main(void){
 struct drm_device panel={0},other={0};
 void *cpu[5];dma_addr_t bus[5],extra;
 size_t sz[]={368640,921600,921600,462848,462848};
 eco_cma_lifetime(&panel,true);
 for(int i=0;i<24;i++){
    for(int j=0;j<5;j++){
        cpu[j]=eco_alloc_wc(&panel,sz[j],bus+j);
        assert(cpu[j]);
        unsigned char *p=cpu[j];
        for(size_t k=0;k<sz[j];k++)assert(p[k]==0);
        for(int k=0;k<j;k++)assert(bus[k]!=bus[j]);
        memset(p,0x55,sz[j]);
    }
    denied=1;
    for(int j=0;j<5;j++)assert(!eco_alloc_wc(&panel,sz[j],&extra));
    for(int j=0;j<5;j++){
        if(i==23 && j==2)continue;
        eco_free_wc(&panel,sz[j],cpu[j],bus[j]);
        assert(!eco_alloc_wc(&other,sz[j],&extra));
    }
    assert(live==5 && allocs==5);
 }
 eco_cma_lifetime(&panel,false);
 assert(live==1);
 eco_free_wc(&panel,sz[2],cpu[2],bus[2]);
 assert(!live);
 puts("PASS 24 cycles, 5 backing allocations, no new DMA after cycle one, zeroed bytes, no active sharing or cross-device reuse, drained on unbind");
}