#include "FreeRTOS.h"
#include "task.h"
#include "bsp_ccu.h"
#include "gm_policy.h"
#include "usb_service.h"
static volatile uint32_t idle;
static gm_policy p={.mhz=600};
volatile unsigned gm_eco,gm_frames;
void vApplicationIdleHook(void){
    uint32_t zero=0;
    /* Drain writes, wait for hardware IRQ. Count only complete idle ticks. */
    uint32_t before=xTaskGetTickCount();
    __asm__ volatile("mcr p15,0,%0,c7,c10,4\n mcr p15,0,%0,c7,c0,4"::"r"(zero):"memory");
    /* Account at most one tick: the idle task may be preempted for many ms. */
    if(xTaskGetTickCount()!=before) idle++;
}
void gm_event(void){p.last_event=xTaskGetTickCount();}
void gm_govern(bool busy){
    unsigned now=xTaskGetTickCount();
    unsigned target=gm_choose(&p,now,idle,gm_eco,busy||usb_service_is_transfer_active());
    if(target!=p.mhz){
        taskENTER_CRITICAL();
        p.mhz=bsp_ccu_set_cpu_mhz(target)/1000000U;
        taskEXIT_CRITICAL();
        p.last_switch=now;
    }
}
