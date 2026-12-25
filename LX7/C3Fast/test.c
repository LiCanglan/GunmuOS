#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <pthread.h>
#include <unistd.h>
static pthread_mutex_t lock=PTHREAD_MUTEX_INITIALIZER;
static pthread_t th;
#define taskENTER_CRITICAL() pthread_mutex_lock(&lock)
#define taskEXIT_CRITICAL() pthread_mutex_unlock(&lock)
#define pdMS_TO_TICKS(n) (n)
#define pdPASS 1
#define xTaskGetTickCount() ticks
static void sim_cancel(unsigned);
#define vTaskDelay(n) do{sim_cancel(n);ticks+=(n);usleep(100);}while(0)
#define vTaskDelete(n) pthread_exit(NULL)
#define xTaskCreate(f,a,b,c,d,e) (!pthread_create(&th,NULL,(void*(*)(void*))f,NULL))
#define soft_clock_set(a,b) ((void)0)
#define phone_fetch(...) (-1)
#define phone_close_stream() ((void)0)
static unsigned ticks=1;
static int phone_mode;
volatile int gm_https_cancel;
int gm_app_key(unsigned n){return 0;}
#include "net_host.inc"
unsigned c3_rate(unsigned tier){return 1041666>>tier;}
void c3_set_rate(unsigned rate){}
static int corrupt=1;
static unsigned got,replayed;
static uint8_t raw[2048];
void c3_uart_write(const char*s){
    C3Frame f={0};int r=0;
    while(*s)r=c3feed(&f,*s++,'^');
    assert(r==2);
    unsigned op=f.b[4],id=c3word(f.b),arg=c3word(f.b+5);
    if(op==7||op==8){
        uint8_t frame[2400];
        unsigned n=(arg&2047)+1;
        if(op==7)got+=n;else replayed++;
        unsigned len=fastpack(frame,id,0,raw,n);
        if(corrupt){frame[17]^=4;corrupt=0;}
        for(unsigned i=0;i<len;i++)assert(c3_console_byte(frame[i]));
        return;
    }
    if(op==4){
        assert(arg<=512);char resp[1100];
        unsigned len=c3pack(resp,'~',id,0,1800000000u,raw,arg);
        for(unsigned i=0;i<len;i++)assert(c3_console_byte(resp[i]));
        return;
    }
    assert(op==1||op==2||op==5);
    char line[128];
    unsigned len=c3pack(line,'~',id,0,1800000000u|(op==1?0x80000000u:0),NULL,0);
    for(unsigned i=0;i<len;i++)assert(c3_console_byte(line[i]));
}
#define TOTAL 1729041
static unsigned calls;
static int outage,stop_on_wait;
static void sim_cancel(unsigned n){
 if(n==26 && stop_on_wait){stop_on_wait=0;gm_remote_abort();}
}
int gm_https(const char*u,const char*c,const char*f,char*h,U hc,char*b,U cap,U off,U*t){
    assert(!strcmp(u,"https://test.bilivideo.com/video.mp4"));
    assert(stream3&&cap==16384&&off<TOTAL);
    if(outage){outage++;return -1;}
    calls++;
    if(calls<=2||calls==5)return -1;
    *t=TOTAL;
    if(cap>TOTAL-off)cap=TOTAL-off;
    for(U i=0;i<cap;i++)b[i]=(uint8_t)((off+i)*31+(off+i)/257);
    return cap;
}
void gm_end_https(void){gm_https_cancel=0;}
static void verify(U off,U n){
    uint8_t *p=malloc(n);assert(!gm_remote_read(p,n,off));
    for(U i=0;i<n;i++)assert(p[i]==(uint8_t)((off+i)*31+(off+i)/257));
    free(p);
}
int main(void){
    uint8_t frame[2400],dst[2048];FastRx f={0};
    for(U i=0;i<2048;i++)raw[i]=(uint8_t)(i*37);
    for(U n=0;n<=2048;n++){
        U k=fastpack(frame,22,0,raw,n);
        for(U i=0;i<k;i++)assert(fastfeed(&f,frame[i])==(i+1==k?2:1));
        assert(!memcmp(f.b+9,raw,n));
    }
    assert(gm_pc_rpc(2,"api.bilibili.com",16,NULL,0)==0&&modern3);
    for(int i=0;i<100;i++)assert(gm_pc_rpc(4,NULL,0,dst,sizeof dst)==512);
    assert(!got&&!replayed&&!memcmp(raw,dst,512));
    gm_c3_payload(1);
    assert(gm_pc_rpc(4,NULL,0,dst,sizeof dst)==2048);
    gm_c3_payload(0);
    assert(gm_pc_rpc(4,NULL,0,dst,sizeof dst)==512);
    assert(!memcmp(raw,dst,2048)&&got==2048&&replayed==1&&tier3==1);
    gm_c3_payload(1);
    U before=got;
    for(int i=0;i<32;i++){
        assert(gm_pc_rpc(4,NULL,0,dst,5)==5);
        assert(gm_pc_rpc(4,NULL,0,dst+5,2043)==2043);
        assert(!memcmp(dst,raw,2048));
    }
    assert(got-before==65536);
    assert(gm_pc_rpc(4,NULL,0,dst,5)==5);
    assert(!gm_pc_rpc(5,NULL,0,NULL,0)&&!end3);
    assert(!gm_pc_rpc(2,"api.bilibili.com",16,NULL,0));
    assert(gm_pc_rpc(4,NULL,0,dst,2048)==2048&&!memcmp(dst,raw,2048));
    gm_c3_payload(0);
    assert(!gm_pc_rpc(5,NULL,0,NULL,0));
    const char *url3="https://test.bilivideo.com/video.mp4";
    assert(!gm_remote_begin(url3)&&gm_remote_size()==TOTAL);
    verify(0,8);verify(TOTAL-20000,20000);verify(17,409600);
    verify(0,TOTAL);verify(123,112233);
    assert(gm_remote_read(dst,1,TOTAL)==-1);
    gm_remote_abort();gm_remote_end();pthread_join(th,NULL);
    outage=1;assert(gm_remote_begin(url3)==-1);
    gm_remote_abort();gm_remote_end();pthread_join(th,NULL);
    assert(outage==4);
    stop_on_wait=1;outage=1;
    assert(gm_remote_begin(url3)==-1);
    gm_remote_end();pthread_join(th,NULL);assert(!stop_on_wait&&outage==2);
    outage=0;assert(!gm_remote_begin(url3));verify(0,40000);
    gm_remote_abort();gm_remote_end();pthread_join(th,NULL);
    assert(!cache&&!alive3&&!stream3);
    printf("PASS 0..2048 framing, bad CRC with replay, stream without PC, full read, EOF, seeking, cancel, outage; %u requests\n",calls);
}
