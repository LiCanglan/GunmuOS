#include "bsp_lradc.h"
#include "bsp_disp.h"
#include "config.h"
#include "vfs_storage.h"
#include "usb_service.h"
#include "FreeRTOS.h"
#include "task.h"
#include "bridge.h"
extern uint32_t *ui_host_get_scanout_fb(void);
extern void bili_wait(uint16_t *,int);
static volatile int active,busy,ready;
static volatile TickType_t last;
static uint16_t *stage;
static Cursor cursor;
static uint8_t events[8],count;
void gm_bili_rx(const uint8_t *p,unsigned n,uint8_t *ack){
    memset(ack,0,12);ack[0]='B';ack[1]=1;
    taskENTER_CRITICAL();
    if(!active){taskEXIT_CRITICAL();return;}
    last=xTaskGetTickCount();
    ack[2]=1;
    if(count){ack[3]=events[0];--count;memmove(events,events+1,count);}
    if(!n||ready||busy){
        if(n)ack[2]=2;
        taskEXIT_CRITICAL();return;
    }
    busy=1;
    taskEXIT_CRITICAL();
    int r=unpack_strip(&cursor,stage,p,n);
    taskENTER_CRITICAL();
    if(r<0){cursor.row=0;ack[2]=3;}
    if(r>0)ready=1;
    busy=0;
    taskEXIT_CRITICAL();
}
static void show(uint16_t *fb){
    bsp_disp_layer_config(DRM_WARPPER_LAYER_UI,2,DISP_FMT_RGB565,DISP_SAFE_OFFSET_X,0,360,640,720,fb,255,false);
    bsp_disp_layer_enable(DRM_WARPPER_LAYER_UI,true);
    bsp_disp_commit();
    (void)bsp_disp_wait_vsync(25);
}
static void post(unsigned code){
    taskENTER_CRITICAL();
    if(count<sizeof(events))events[count++]=(uint8_t)code;
    taskEXIT_CRITICAL();
}
int gm_bili(void){
    uint16_t *front=(uint16_t*)ui_host_get_scanout_fb();
    if(!front||usb_service_is_transfer_active())return -1;
    stage=front+360*640;
    usb_svc_mode_t was=usb_service_get_mode();
    bili_wait(front,0);show(front);
    if(was!=USB_SVC_MODE_EPASS&&usb_service_set_mode(USB_SVC_MODE_EPASS)){
        bsp_disp_layer_enable(DRM_WARPPER_LAYER_UI,false);bsp_disp_commit();return -1;
    }
    cursor=(Cursor){0};count=0;ready=0;last=0;active=1;
    unsigned raw=0,held=0,armed=0,sent=0,online=0,quit=0;
    TickType_t changed=xTaskGetTickCount(),down=changed;
    while(!quit){
        TickType_t now=xTaskGetTickCount();
        unsigned key=bsp_lradc_poll_key(vfs_get_syscfg()->board_rev);
        key=(key>=EPASS_KEY_1&&key<=EPASS_KEY_4)?key-EPASS_KEY_1+1:0;
        if(key!=raw){raw=key;changed=now;}
        if(now-changed>=pdMS_TO_TICKS(18)){
            if(!armed)armed=!raw;
            else if(held!=raw){
                if(held&&!sent){
                    if(held==4&&!online)quit=1;
                    else if(online)post(held);
                }
                held=raw;down=now;sent=0;
            }else if(held&&!sent&&now-down>=pdMS_TO_TICKS(650)){
                if(held==4)quit=1;
                else if(online)post(held+4);
                sent=1;
            }
        }
        if(ready){
            uint16_t *old=front;front=stage;show(front);
            taskENTER_CRITICAL();stage=old;ready=0;taskEXIT_CRITICAL();
            online=1;
        }else if(online&&xTaskGetTickCount()-last>pdMS_TO_TICKS(2400)){
            taskENTER_CRITICAL();
            int lost=!busy&&!ready&&(xTaskGetTickCount()-last>pdMS_TO_TICKS(2400));
            if(lost){count=0;cursor.row=0;}
            taskEXIT_CRITICAL();
            if(lost){bili_wait(front,1);online=0;}
        }
        vTaskDelay(pdMS_TO_TICKS(6)+1);
    }
    taskENTER_CRITICAL();active=0;taskEXIT_CRITICAL();
    while(busy)vTaskDelay(1);
    if(was!=USB_SVC_MODE_EPASS)usb_service_set_mode(was);
    bsp_disp_layer_enable(DRM_WARPPER_LAYER_UI,false);bsp_disp_commit();
    for(int i=0;i<65&&bsp_lradc_poll_key(vfs_get_syscfg()->board_rev)!=EPASS_KEY_NONE;i++)vTaskDelay(pdMS_TO_TICKS(12)+1);
    return 0;
}
