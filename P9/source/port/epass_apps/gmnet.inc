/* INTERTIDAL Net v2. Shared EPM 78/79 pull transport; one active plugin per UI.
 * All channel pointers are owned by the app. The USB task copies bytes only
 * while inside the same critical section as close/unload. */
#include "net_service.h"
#include "usb_service.h"
#include "FreeRTOS.h"
#include "task.h"
#define GN_MAGIC 0x324e4d47U
enum { GN_CAST=1,GN_MON=2,GN_PRINT=3 };
typedef struct {
    unsigned id,r,w,tx,space;
    uint8_t *ring,*out;
    bool peer,eof;
} gn_chan;
static gn_chan channels[2];
static unsigned gn_id,gn_mode,gn_next,gn_turn;
static TickType_t gn_ping;
static net_udp_rx_cb_t gn_monitor;
static void *gn_ctx;
static usb_svc_mode_t gn_saved;
static void gn_close(int i){
    if((unsigned)i>1)return;
    taskENTER_CRITICAL();
    void *p=channels[i].ring;
    memset(&channels[i],0,sizeof channels[i]);
    taskEXIT_CRITICAL();
    free(p);
}
static void gn_end(void){
    taskENTER_CRITICAL();
    gn_mode=0;gn_monitor=NULL;gn_ctx=NULL;
    taskEXIT_CRITICAL();
    gn_close(0);gn_close(1);
    if(gn_saved!=USB_SVC_MODE_EPASS && usb_service_get_mode()==USB_SVC_MODE_EPASS)
        usb_service_set_mode(gn_saved);
}
static int gn_begin(const char *slug){
    unsigned m=!strcmp(slug,"usb_cast")?GN_CAST:!strcmp(slug,"pc_monitor")?GN_MON:
               !strcmp(slug,"bambu_panel")?GN_PRINT:0;
    if(!m)return 0;
    gn_saved=usb_service_get_mode();
    if(gn_saved!=USB_SVC_MODE_EPASS && usb_service_set_mode(USB_SVC_MODE_EPASS))return -1;
    taskENTER_CRITICAL();
    gn_id=++gn_next;gn_ping=xTaskGetTickCount()-pdMS_TO_TICKS(5000);
    gn_mode=m;
    taskEXIT_CRITICAL();
    return 1;
}
int gn_usb_service_enter_temp_rndis(usb_svc_mode_t *prev){
    if(prev)*prev=gn_saved;
    return gn_mode?0:-1;
}
void gn_usb_service_restore_temp_mode(usb_svc_mode_t old){(void)old; /* gn_end handles all exits */}
static bool gn_online(void){return gn_mode && xTaskGetTickCount()-gn_ping<pdMS_TO_TICKS(3000);}
void gn_net_service_get_status(net_status_t *s){
    if(!s)return;
    memset(s,0,sizeof *s);
    s->active=gn_mode!=0;s->link_up=gn_online();
    strcpy(s->ip_str,"INTERTIDAL USB");strcpy(s->peer_ip_str,gn_mode!=GN_CAST?"WinUSB":channels[0].eof?"X":channels[0].peer?"Y":"Wait");
}
void gn_net_service_set_pcmon_cb(net_udp_rx_cb_t cb,void *ctx){
    taskENTER_CRITICAL();gn_monitor=cb;gn_ctx=ctx;taskEXIT_CRITICAL();
}
static int gn_open(int i,unsigned cap){
    if((unsigned)i>1 || !gn_mode)return -1;
    gn_close(i);
    uint8_t *p=malloc(cap+4096);
    if(!p)return -1;
    taskENTER_CRITICAL();
    channels[i]=(gn_chan){.id=++gn_next,.ring=p,.out=p+cap,.space=cap};
    taskEXIT_CRITICAL();
    return 0;
}
static bool gn_expired(gn_chan *c){
    if(c->peer&&!gn_online())c->eof=true;
    return c->eof||!c->id;
}
int gn_net_cast_start(void){return gn_open(0,65536);}
void gn_net_cast_stop(void){gn_close(0);}
/* Called by the RX worker only. A partial frame must be abandoned
 * before a new USB stream can use its ring. Keep a declined request idle. */
static void gn_rearm(gn_chan *c){
    c->peer=c->eof=false;
    c->tx=c->r=c->w=0;
    gn_id=++gn_next;
    c->id=++gn_next;
    gn_ping=xTaskGetTickCount()-pdMS_TO_TICKS(5000);
}
bool gn_net_cast_is_connected(void){
    taskENTER_CRITICAL();
    gn_chan *c=&channels[0];
    bool ok=c->peer && !gn_expired(c);
    if(!ok && c->peer && c->id && gn_mode==GN_CAST) gn_rearm(c);
    taskEXIT_CRITICAL();
    return ok;
}
int gn_net_tunnel_acquire_ch(int i,uint32_t ms){
    if(gn_open(i,32768))return -1;
    TickType_t start=xTaskGetTickCount();
    do{
        if(channels[i].peer)return 0;
        vTaskDelay(1);
    }while(xTaskGetTickCount()-start<pdMS_TO_TICKS(ms));
    gn_close(i);return -1;
}
/* Only the authenticated printer plugin's CONNECT path is supported. */
int gn_net_tcp_connect_ch(int i,const char *h,uint16_t port,uint32_t ms){
    (void)i;(void)h;(void)port;(void)ms;return -1;
}
void gn_net_tcp_close_ch(int i){gn_close(i);}
int gn_net_tcp_send_ch(int i,const uint8_t *p,size_t n,uint32_t ms){
    if((unsigned)i>1||!p)return -1;
    unsigned sent=0;
    TickType_t start=xTaskGetTickCount();
    for(;;){
        taskENTER_CRITICAL();
        gn_chan *c=&channels[i];
        bool closed=gn_expired(c);
        if(!closed){
            unsigned k=4096-c->tx;if(k>n-sent)k=n-sent;
            memcpy(c->out+c->tx,p+sent,k);c->tx+=k;sent+=k;
        }
        taskEXIT_CRITICAL();
        if(closed||sent==n||xTaskGetTickCount()-start>=pdMS_TO_TICKS(ms))break;
        vTaskDelay(1);
    }
    return sent?(int)sent:-1;
}
int gn_net_cast_send_ctrl(const uint8_t *p,size_t n){return gn_net_tcp_send_ch(0,p,n,20);}
int gn_net_tcp_recv_ch(int i,uint8_t *dst,size_t n,uint32_t ms){
    if((unsigned)i>1||!dst||!n)return -1;
    TickType_t start=xTaskGetTickCount();
    for(;;){
        taskENTER_CRITICAL();
        gn_chan *c=&channels[i];
        unsigned k=c->w-c->r;
        if(k>n)k=n;
        if(k){
            unsigned at=c->r&(c->space-1),first=c->space-at;
            if(first>k)first=k;
            memcpy(dst,c->ring+at,first);memcpy(dst+first,c->ring,k-first);c->r+=k;
        }
        bool closed=gn_expired(c);
        taskEXIT_CRITICAL();
        if(k)return (int)k;
        if(closed)return 0;
        if(xTaskGetTickCount()-start>=pdMS_TO_TICKS(ms))return -2;
        vTaskDelay(1);
    }
}
int gn_net_cast_recv(uint8_t *dst,size_t n,uint32_t ms){
    int r=gn_net_tcp_recv_ch(0,dst,n,ms);
    return r==-2?0:r==0?-1:r;
}
/* Five LE words: magic, session, plugin, channel generation, RX credit.
 * Host reply word 4: connected (1), closed (2), or waiting (0). */
unsigned gn_exchange(const uint8_t *p,unsigned n,uint8_t *out){
    unsigned h[5],bytes=0;
    taskENTER_CRITICAL();
    if(!gn_mode){taskEXIT_CRITICAL();return 0;}
    if(n>=20){
        memcpy(h,p,20);n-=20;p+=20;
        if(h[0]==GN_MAGIC&&h[1]==gn_id&&h[2]==gn_mode){
            gn_ping=xTaskGetTickCount();
            if(gn_mode==GN_MON && gn_monitor && n==128)
                gn_monitor(p,n,0,9001,gn_ctx);
            for(int j=0;j<2;j++){
                gn_chan *c=&channels[j];
                if(!c->id||h[3]!=c->id)continue;
                if(h[4]==2||n>c->space-(c->w-c->r))c->eof=true;
                if(h[4]==1&&!c->eof){
                    c->peer=true;
                    unsigned at=c->w&(c->space-1),first=c->space-at;
                    if(first>n)first=n;
                    memcpy(c->ring+at,p,first);memcpy(c->ring,p+first,n-first);c->w+=n;
                }
            }
        }
    }
    unsigned i=gn_turn++&1;
    if(!channels[i].id)i^=1;
    gn_chan *c=&channels[i];
    h[0]=GN_MAGIC;h[1]=gn_id;h[2]=gn_mode;h[3]=c->id;
    h[4]=c->space-(c->w-c->r);
    if(c->tx){bytes=c->tx;memcpy(out+20,c->out,bytes);c->tx=0;}
    memcpy(out,h,20);
    taskEXIT_CRITICAL();
    return 20+bytes;
}
