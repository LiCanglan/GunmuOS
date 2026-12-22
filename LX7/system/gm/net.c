#include "phone.h"
#include <stdint.h>
#include <string.h>
#include <stdlib.h>
#include "FreeRTOS.h"
#include "task.h"
#include "api.h"
/* One HTTP transaction at a time. Only the UI (API) or decoder (Range)
 * owns the stream. A timed-out generation cannot write to a new request. */
typedef unsigned U;
extern int gm_app_key(unsigned);
static volatile U current,done,cancel,clock_s;
static U serial,used,cap,full,off,ranged;
static char *target;
static char request[6120];
static U reqsize;
static char url[4096];
static uint8_t *cache;
static U base,count,length;
static int error;
static U word(const uint8_t*p){U n;memcpy(&n,p,4);return n;}
unsigned gm_epoch(void){return clock_s;}
#include "soft_clock.h"
/* EPM commands 2..5 carry only TLS records, destination hostname and time. */
static volatile unsigned wire_kind;
static unsigned wire_cap,wire_len;
static int wire_status;
static unsigned wire_reply(const uint8_t*p,U n,uint8_t*out){
    U id=current;
    if(id&&!done&&n>=20&&word(p)==id){
        U bytes=n-20;
        wire_status=-1;
        if(!word(p+16)&&bytes<=wire_cap&&bytes==word(p+8)){
            if(bytes)memcpy(target,p+20,bytes);
            wire_len=bytes;wire_status=0;clock_s=word(p+12);
        }
        done=1;
    }
    U header[5]={0x314e4d47,0,0,0,0};
    if(!n&&id&&!done){
        header[1]=id;header[2]=reqsize;header[3]=wire_cap;header[4]=wire_kind;
        memcpy(out+20,request,reqsize);
    }
    memcpy(out,header,20);
    return 20+(header[1]?reqsize:0);
}
extern volatile int gm_https_cancel;
int gm_pc_rpc(U cmd,const void*src,U n,void*dest,U capacity){
    if(current||n>sizeof request||capacity>24576)return -1;
    if(n)memcpy(request,src,n);
    U t=xTaskGetTickCount();
    if(!serial)serial=t|1;
    taskENTER_CRITICAL();
    wire_kind=cmd;wire_len=0;reqsize=n;wire_status=-1;wire_cap=capacity;
    target=dest;done=0;current=++serial;
    taskEXIT_CRITICAL();
    while(!done && (cmd==5||!gm_https_cancel) && xTaskGetTickCount()-t<pdMS_TO_TICKS(cmd==5?250:10000))vTaskDelay(1);
    taskENTER_CRITICAL();
    int r=done&&!wire_status?(int)wire_len:-1;
    wire_kind=current=0;target=NULL;reqsize=0;
    taskEXIT_CRITICAL();
    if(cmd==2&&r==0&&clock_s>=1735689600U&&clock_s<2147483647U)soft_clock_set(clock_s,soft_clock_get_tz());
    return r;
}

unsigned gm_net_rx(const uint8_t *p,U n,uint8_t *out){
    taskENTER_CRITICAL(); if(wire_kind){U sent=wire_reply(p,n,out);taskEXIT_CRITICAL();return sent;} U id=current;
    if(id && n>=20 && word(p)==id && !done){
        U pos=word(p+4),total=word(p+8),sz=n-20,flags=word(p+16);
        if((flags&2)||pos!=used||sz>cap-used||!total||total>0x7fffffffu||
           (ranged&&(off>=total||sz>total-off-used))||(!ranged&&total>cap)){
            error=1;done=1;
        }else{
            taskENTER_CRITICAL();
            if(current==id){
                memcpy(target+used,p+20,sz);used+=sz;full=total;clock_s=word(p+12);
                if(flags&1){
                    if(used!=(ranged&&total-off>cap?cap:total-off))error=1;
                    done=1;
                }
            }
            taskEXIT_CRITICAL();
        }
    }
    U header[5]={0x314e4d47,0,0,0,0};
    if(!n&&current&&!done){
        taskENTER_CRITICAL();
        if(current&&!done){
            header[1]=current;header[2]=off;header[3]=cap;header[4]=ranged;
            memcpy(out+20,request,reqsize);
        }
        taskEXIT_CRITICAL();
    }
    memcpy(out,header,20);
    U len=20+(header[1]?reqsize:0);taskEXIT_CRITICAL();return len;
}
static int fetch(const char *uri,const char*cookie,char *buf,U size,U pos,U range){
    if(cancel||current||!uri||!buf||!size)return -1;
    if(phone_mode)return phone_fetch(uri,cookie,buf,size,pos,range,&full,&clock_s,&cancel);
    U a=strlen(uri)+1,b=strlen(cookie)+1;
    if(a+b>sizeof(request))return -1;
    memcpy(request,uri,a);memcpy(request+a,cookie,b);
    reqsize=a+b;target=buf;used=0;error=0;done=0;cap=size;off=pos;ranged=range;
    U start=xTaskGetTickCount();
    if(!serial)serial=start|1;
    taskENTER_CRITICAL();current=++serial;taskEXIT_CRITICAL();
    while(!done&&!cancel&&(U)(xTaskGetTickCount()-start)<pdMS_TO_TICKS(15000)){
        if(!range){int k=gm_app_key(4);if(k==4||k==8)break;}
        else vTaskDelay(1);
    }
    taskENTER_CRITICAL();current=0;taskEXIT_CRITICAL();
    return !done||cancel||error?-1:(int)used;
}
int gm_get(const char*uri,const char*cookie,char*buf,U size){
    if(cache||!size)return -1;
    int n=fetch(uri,cookie,buf,size-1,0,0);
    buf[n>0?n:0]=0;return n;
}
static int block(U at){
    int n=fetch(url,"",(char*)cache,131072,at,1);
    if(n<=0||(length&&full!=length)){count=0;return -1;}
    base=at;count=n;length=full;return 0;
}
int gm_remote_begin(const char *s){
    if(cache||strlen(s)>=sizeof(url))return -1;
    strcpy(url,s);length=count=0;cancel=0;
    cache=malloc(131072);
    return cache?block(0):-1;
}
U gm_remote_size(void){return length;}
int gm_remote_read(void *out,U n,U at){
    if(!cache||at>length||n>length-at)return -1;
    while(n){
        if(cancel)return -1;
        if((at<base||at-base>=count)&&block(at))return -1;
        U take=count-(at-base);if(take>n)take=n;
        memcpy(out,cache+(at-base),take);out=(char*)out+take;at+=take;n-=take;
    }
    return 0;
}
void gm_remote_abort(void){cancel=1;}
void gm_remote_end(void){if(phone_mode)phone_close_stream();free(cache);cache=NULL;length=0;cancel=0;memset(url,0,sizeof(url));memset(request,0,sizeof(request));}


