#include "frame.h"
extern void c3_uart_write(const char *);
static C3Frame in3;
static char out3[1100];
static uint8_t returned3[C3_MAX];
static volatile U waiting3,ready3;
static U seq3,bytes3,epoch3,fail3;
static int route3;
static FastRx fast3;
static volatile U burst3,seen3;
static U tier3;
static int modern3,media_payload3,disable_fast3;
void gm_c3_payload(int on){media_payload3=on;}
int gm_c3_connected(void){return route3;}

extern U c3_rate(U);
extern void c3_set_rate(U);
static int burst_read3(void*dest,U cap){
    if(!cap)return 0;
    if(cap>FAST_MAX)cap=FAST_MAX;
    if(!++seq3)seq3=1;
    for(U retry=0;retry<4&&!gm_https_cancel;retry++){
        U rate=c3_rate(tier3);
        c3pack(out3,'^',seq3,retry?8:7,(rate<<11)|(cap-1),NULL,0);
        taskENTER_CRITICAL();
        fast3.active=0;seen3=ready3=0;waiting3=seq3;burst3=1;
        taskEXIT_CRITICAL();
        c3_uart_write(out3);c3_set_rate(rate);
        U start=xTaskGetTickCount();
        while(!ready3&&xTaskGetTickCount()-start<pdMS_TO_TICKS(retry?650:7200)){
            if(seen3 && xTaskGetTickCount()-start>pdMS_TO_TICKS(300) &&
               xTaskGetTickCount()-seen3>pdMS_TO_TICKS(60))break;
            vTaskDelay(1);
        }
        c3_set_rate(115200);
        taskENTER_CRITICAL();waiting3=burst3=0;taskEXIT_CRITICAL();
        if(ready3==1){
            U n=c3word(fast3.b+5);
            if(fast3.b[4]||n>cap||gm_https_cancel)return -1;
            if(n)memcpy(dest,fast3.b+9,n);
            return (int)n;
        }
        if(tier3<3)tier3++;
        vTaskDelay(pdMS_TO_TICKS(30)+1);
    }
    return -1;
}

int c3_console_byte(unsigned char c){
    if(burst3){
        seen3=xTaskGetTickCount();
        int k=fastfeed(&fast3,c);
        if(k==2&&c3word(fast3.b)==waiting3)ready3=1;
        return 1;
    }
    int r=c3feed(&in3,c,'~');
    if(r==2){
        taskENTER_CRITICAL();
        if(waiting3&&waiting3==c3word(in3.b)&&!ready3){
            bytes3=in3.k/2-11;
            memcpy(returned3,in3.b+9,bytes3);
            epoch3=c3word(in3.b+5);fail3=in3.b[4];ready3=1;
        }
        taskEXIT_CRITICAL();
    }
    return r!=0;
}
static int exchange3(U op,const void*data,U n,void*dest,U cap){
    if(!seq3)seq3=xTaskGetTickCount()|1;
    if(!++seq3)seq3=1;
    if(!c3pack(out3,'^',seq3,op,cap,data,n))return -1;
    taskENTER_CRITICAL();ready3=0;waiting3=seq3;taskEXIT_CRITICAL();
    c3_uart_write(out3);
    U start=xTaskGetTickCount(),limit=pdMS_TO_TICKS(op==1?180:op==5?300:9000);
    while(!ready3&&(op==5||!gm_https_cancel)&&xTaskGetTickCount()-start<limit)vTaskDelay(1);
    taskENTER_CRITICAL();waiting3=0;taskEXIT_CRITICAL();
    if(!ready3||fail3||bytes3>cap){
        if(op!=5&&!gm_https_cancel)
            printf("[C3] op=%u %s\n",op,!ready3?"no UART reply":op==1?"check WiFi/NTP":op==2?"TCP connect failed":"I/O failed");
        return -1;
    }
    if(bytes3)memcpy(dest,returned3,bytes3);
    if(op==1)modern3=(epoch3>>31)!=0;
    if(op==2&&epoch3>=1735689600U&&epoch3<2147483647U){
        clock_s=epoch3;soft_clock_set(clock_s,soft_clock_get_tz());
    }
    return (int)bytes3;
}
// Keep TCP bytes across short mbedTLS reads, never across sockets.
static uint8_t ahead3[FAST_MAX];
static U pos3,end3,skip3;
static int rpc3(U cmd,const void*src,U n,void*dest,U cap){
    if(cmd==2||cmd==5){
        pos3=end3=0;
        if(cmd==2&&disable_fast3&&++skip3>=3){
            skip3=disable_fast3=0;
            tier3=1;
        }
    }
    if(cmd==4&&cap){
        if(pos3==end3){
            int burst=modern3&&media_payload3&&!disable_fast3;
            int k=burst?burst_read3(ahead3,FAST_MAX):exchange3(4,NULL,0,ahead3,C3_MAX);
            if(k<=0){
                if(k<0&&burst&&!gm_https_cancel){
                    disable_fast3=1;skip3=0;
                    printf("[C3] retry next connection at 115200\n");
                }
                return k;
            }
            pos3=0;end3=(U)k;
        }
        U take=end3-pos3;
        if(take>cap)take=cap;
        memcpy(dest,ahead3+pos3,take);
        pos3+=take;
        return (int)take;
    }
    if(cmd==3){
        for(U i=0;i<n;i+=C3_MAX){
            U chunk=n-i>C3_MAX?C3_MAX:n-i;
            if(exchange3(3,(const uint8_t*)src+i,chunk,NULL,0)<0)return -1;
        }
        return 0;
    }
    if(cmd==5)route3=0;
    return exchange3(cmd,src,n,dest,cap>C3_MAX?C3_MAX:cap);
}
