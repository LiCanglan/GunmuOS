/* Gunmu LX3. A transient handoff, never store an automatic boot flag. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include "FreeRTOS.h"
#include "task.h"
#include "ff.h"
#include "diskio_rtos.h"
#include "diskio.h"
#ifndef GM_SD_ONLY
#error This launcher requires the isolated TF build
#endif
#include "gm_ram.h"
#include "vfs_storage.h"
#include "bsp_wdt.h"
#include "ota_updater.h"
#include "bsp_dma_pool.h"
#include "lx_image.h"
#include "verify.h"
extern void epass_safe_reboot_quiesce(void);
extern void arm926_dcache_clean_invalidate_all(void);
extern void lx_jump(void *,void *) __attribute__((noreturn));

static FIL input;
/* Board index follows syscfg.h. The verified blob is only customized in RAM. */
static unsigned lx_rev=1, lx_uv[4]={1111111,825396,444444,0};
static const unsigned refs[4][4]={
    {0,444444,825396,1111111},{1111111,825396,444444,0},
    {1111111,825396,444444,0},{1396826,1111111,825396,444444}
};
void lx_config(unsigned rev,const unsigned *raw){
    lx_rev=rev<4?rev:1;
    for(unsigned i=0;i<4;i++)
        lx_uv[i]=raw && raw[i]<=55 ? raw[i]*2000000u/63u : refs[lx_rev][i];
}
static void put32(void *p,uint32_t x){
    x=__builtin_bswap32(x);memcpy(p,&x,4);
}
int lx_prepare(uint8_t *base,const char *path,unsigned lcd,unsigned mb,void **tree){
    if(!path||strncmp(path,"0:/",3)||strlen(path)>=192||
       (strncmp(path+3,"app/",4)&&strncmp(path+3,"apps/",5))||
       strpbrk(path+3,"\r\n\\:")||strstr(path,"..")||strstr(path,"//")||
       lcd>2||(mb!=32&&mb!=64))return 3;
    const char *dir=strchr(path+3,'/')+1,*entry=strchr(dir,'/');
    if(!entry||!entry[1]||*dir=='.')return 3;
    if(f_open(&input,"0:/linux-tf.gmx",FA_READ)!=FR_OK)return 6;
    int ok=f_size(&input)==LX_BYTES;
    for(unsigned pos=0;ok&&pos<LX_BYTES;){
        unsigned n=LX_BYTES-pos;if(n>32768)n=32768;
        UINT got=0;
        ok=f_read(&input,base+pos,n,&got)==FR_OK&&got==n;
        pos+=n;
    }
    if(f_close(&input)!=FR_OK||!ok||!verify_lx(base))return 7;
    const unsigned *idx=dt_index[2*lcd+(mb==64)];
    uint8_t *dt=base+idx[0];
    put32(dt+idx[1],(uintptr_t)base+LX_RAM);
    put32(dt+idx[2],(uintptr_t)base+LX_RAM+LX_LEN);
    memset(dt+idx[3],0,192);
    memcpy(dt+idx[3],path+3,strlen(path+3));
    for(unsigned i=0;i<4;i++)put32(dt+idx[4+i],lx_uv[i]);
    for(unsigned i=0;i<3;i++){
        unsigned enabled=i==2?lx_rev==3:lx_rev==0;
        memcpy(dt+idx[8+i],enabled?"okay\0\0\0\0":"disabled",9);
    }
    put32(dt+idx[11],lx_rev<2?3:11);
    dt[idx[12]]="2356"[lx_rev];
    extern int gm_run_brightness(void);
    put32(dt+idx[13],gm_run_brightness());
    *tree=dt;
    return 0;
}
int lx_launch(const char *path){
    if(!vfs_storage_is_sd_mounted())return 2;
    if(ota_needs_confirm())return 9;
    /* Keep zImage, its decompressor scratch and initrd above inflated Linux.
     * Retain ownership of the whole allocation through the last I/O. */
    const unsigned size=LX_BYTES+4095;
    void *owner=malloc(size);
    int dma=0;
    /* When few media assets are resident, newlib may return a block
     * overlapping the kernel's expansion area. Keep it reserved while
     * requesting a higher block. Never use a fixed unowned address. */
    if(owner && (uintptr_t)owner<0x80900000){
        void *higher=malloc(size);
        free(owner);
        owner=higher;
    }
    if((uintptr_t)owner<0x80900000){
        free(owner);
        owner=bsp_dma_pool_alloc(size,4096);
        dma=1;
    }
    if(!owner)return 8;
    uint8_t *base=(uint8_t*)(((uintptr_t)owner+4095)&~4095U);
    void *tree=NULL;
    int e=lx_prepare(base,path,vfs_get_syscfg()->screen_type,gm_ram.mib,&tree);
    if(e || disk_ioctl(DISK_PDRV_SD,CTRL_SYNC,NULL)!=RES_OK){
        if(dma)bsp_dma_pool_free(owner);else free(owner);
        return e?e:1;
    }
    printf("[LX] verified kernel and rootfs, launching %s\n",path);
    epass_safe_reboot_quiesce();
    taskENTER_CRITICAL();
    bsp_wdt_disable();
    arm926_dcache_clean_invalidate_all();
    lx_jump(base,tree);
}
