/* NO_SYS: all lwIP and TLS calls execute on lwip_net, never the UI or ISR. */
#include "lwip/dhcp.h"
#include "lwip/dns.h"
#include "suniv_regs.h"
#include "jitterentropy.h"
#include "mbedtls/ssl.h"
#include "mbedtls/ctr_drbg.h"
#include "mbedtls/x509_crt.h"
#include <strings.h>
extern int gm_app_key(unsigned);
volatile int phone_mode,phone_stage;
static volatile int stop_network,job_active,job_cancel,close_stream,phone_initialized;
static int pc_link,pc_connected,external_client;
volatile int gm_https_cancel;
extern int gm_pc_rpc(unsigned,const void*,unsigned,void*,unsigned);
static struct netif nic;
static int linked;
static struct {
    const char *uri,*cookie,*form;
    char *headers;unsigned hdr_cap;
    char *buf;
    unsigned cap,off,range,total;
    int result;
    volatile unsigned *cancel;
} job;

static uint32_t ms_now(void){return (uint32_t)(bsp_timer_get_us64()/1000);}
uint64_t gm_ticks(void){return (uint32_t)~REG32(SUNIV_TIMER_BASE+0x28);}
mbedtls_ms_time_t mbedtls_ms_time(void){return bsp_timer_get_us64()/1000;}
time_t gm_time(time_t *p){time_t now=(time_t)soft_clock_now_epoch();if(p)*p=now;return now;}
static uint32_t started,limit;
static int expired(void){
    return gm_https_cancel || (!pc_link&&!s_net_active) || stop_network || job_cancel || (job_active && *job.cancel) || ms_now()-started>=limit;
}
static void pump_net(void){
    for(int i=0;i<16 && s_net_active;i++){
        struct pbuf *p=phone_mode==USB_SVC_MODE_ECM?usbd_cdc_ecm_eth_rx():usbd_rndis_eth_rx();
        if(!p)break;
        s_rx_pkts++;
        if(nic.input(p,&nic)!=ERR_OK)pbuf_free(p);
    }
    sys_check_timeouts();
}
static void step_net(void){
    xSemaphoreTake(s_rx_sem,1);
    pump_net();
}
static unsigned dns_id;
static int dns_state;
static ip_addr_t answer;
static void resolved(const char *name,const ip_addr_t *addr,void *tag){
    (void)name;
    if((uintptr_t)tag!=dns_id)return;
    if(addr){answer=*addr;dns_state=1;}else dns_state=-1;
}
static int lookup_host(const char *name,ip_addr_t *addr){
    dns_state=0;
    err_t e=dns_gethostbyname(name,addr,resolved,(void*)(uintptr_t)++dns_id);
    if(e==ERR_OK)return 1;
    if(e!=ERR_INPROGRESS)return 0;
    while(!expired()&&!dns_state)step_net();
    dns_id++;
    if(dns_state==1){*addr=answer;return 1;}
    return 0;
}
static uint8_t nonce[8];
static uint32_t received_time;
static void ntp_rx(void *arg,struct udp_pcb *pcb,struct pbuf *p,const ip_addr_t *addr,u16_t port){
    (void)arg;(void)pcb;(void)addr;
    uint8_t b[48];
    if(port==123&&pbuf_copy_partial(p,b,48,0)==48&&(b[0]&7)==4&&(b[0]>>6)!=3&&b[1]>=1&&b[1]<=15&&!memcmp(b+24,nonce,8)){
        uint32_t t=((uint32_t)b[40]<<24|(uint32_t)b[41]<<16|(uint32_t)b[42]<<8|b[43])-2208988800u;
        if(t>=1735689600U&&t<2147483647U)received_time=t;
    }
    pbuf_free(p);
}
static int sync_time(const char *name){
    ip_addr_t addr;received_time=0;
    if(!lookup_host(name,&addr)||expired())return 0;
    struct udp_pcb *u=udp_new();if(!u)return 0;
    udp_bind_netif(u,&nic);
    if(udp_connect(u,&addr,123)==ERR_OK){
        udp_recv(u,ntp_rx,NULL);
        struct pbuf *p=pbuf_alloc(PBUF_TRANSPORT,48,PBUF_RAM);
        if(p){
            uint8_t b[48]={0x23};
            for(int i=0;i<8;i++)nonce[i]=b[40+i]=(uint8_t)(LWIP_RAND()^gm_ticks());
            pbuf_take(p,b,sizeof b);
            err_t rc=udp_send(u,p);pbuf_free(p);
            if(rc==ERR_OK)while(!received_time&&!expired())step_net();
        }
    }
    udp_remove(u);
    if(received_time)soft_clock_set(received_time,soft_clock_get_tz());
    return received_time!=0;
}

static struct tcp_pcb *conn;
static struct pbuf *queued;
static int established,eof_rx;
static void conn_error(void *a,err_t e){(void)a;(void)e;conn=NULL;eof_rx=1;}
static err_t conn_ok(void *a,struct tcp_pcb*p,err_t e){(void)a;(void)p;established=(e==ERR_OK);return e;}
static err_t conn_rx(void *a,struct tcp_pcb *pcb,struct pbuf*p,err_t e){
    (void)a;(void)pcb;
    if(e!=ERR_OK)return e;
    if(!p){eof_rx=1;return ERR_OK;}
    if(!queued)queued=p;else pbuf_cat(queued,p);
    return ERR_OK;
}
static int bio_read(void *ctx,unsigned char *b,size_t n){
    (void)ctx;
    if(pc_link){int r=gm_pc_rpc(4,NULL,0,b,n>16384?16384:n);return r<0?MBEDTLS_ERR_SSL_TIMEOUT:r;}
    while(!queued&&!eof_rx&&!expired())step_net();
    if(expired())return MBEDTLS_ERR_SSL_TIMEOUT;
    if(!queued)return conn?0:MBEDTLS_ERR_SSL_INTERNAL_ERROR;
    if(n>queued->tot_len)n=queued->tot_len;
    u16_t got=pbuf_copy_partial(queued,b,n,0);
    queued=pbuf_free_header(queued,got);
    if(conn)tcp_recved(conn,got);
    return got;
}
static int bio_write(void *ctx,const unsigned char *b,size_t n){
    (void)ctx;
    if(pc_link){unsigned sz=n>6000?6000:n;return gm_pc_rpc(3,b,sz,NULL,0)<0?MBEDTLS_ERR_SSL_TIMEOUT:(int)sz;}
    while(conn&&!expired()){
        u16_t sz=tcp_sndbuf(conn);
        if(n<sz)sz=n;
        if(sz){
            err_t rc=tcp_write(conn,b,sz,TCP_WRITE_FLAG_COPY);
            if(rc==ERR_OK){tcp_output(conn);return sz;}
            if(rc!=ERR_MEM)break;
        }
        step_net();
    }
    return MBEDTLS_ERR_SSL_TIMEOUT;
}
static const uint8_t root_der[]={
#include "roots.inc"
};
static mbedtls_x509_crt ca;
static mbedtls_ssl_context ssl;
static mbedtls_ssl_config conf;
static mbedtls_ctr_drbg_context drbg;
static struct rand_data *rng;
static int tls_ready;
static int jitter(void *ctx,unsigned char *p,size_t n){
    return jent_read_entropy(ctx,(char*)p,n)==(ssize_t)n?0:MBEDTLS_ERR_CTR_DRBG_ENTROPY_SOURCE_FAILED;
}
static void tls_release(void){
    mbedtls_ssl_config_free(&conf);
    mbedtls_ctr_drbg_free(&drbg);
    mbedtls_x509_crt_free(&ca);
    if(rng)jent_entropy_collector_free(rng);
    rng=NULL;tls_ready=0;
}
static int tls_init_local(void){
    if(tls_ready)return 1;
    mbedtls_x509_crt_init(&ca);
    mbedtls_ctr_drbg_init(&drbg);
    mbedtls_ssl_config_init(&conf);
    if(jent_entropy_init() || !(rng=jent_entropy_collector_alloc(1,0)))goto fail;
    if(mbedtls_ctr_drbg_seed(&drbg,jitter,rng,s_dev_mac,sizeof s_dev_mac))goto fail;
    unsigned good=0;
    for(size_t i=0;i+2<sizeof(root_der);){
        size_t n=((unsigned)root_der[i]<<8)|root_der[i+1];i+=2;
        if(!n||n>sizeof(root_der)-i||stop_network||(!pc_link&&!s_net_active))goto fail;
        if(!mbedtls_x509_crt_parse_der_nocopy(&ca,root_der+i,n))good++;
        i+=n;
        if(!pc_link&&(good&7)==0)pump_net();
    }
    if(!good||mbedtls_ssl_config_defaults(&conf,MBEDTLS_SSL_IS_CLIENT,MBEDTLS_SSL_TRANSPORT_STREAM,MBEDTLS_SSL_PRESET_DEFAULT))goto fail;
    mbedtls_ssl_conf_ca_chain(&conf,&ca,NULL);
    mbedtls_ssl_conf_authmode(&conf,MBEDTLS_SSL_VERIFY_REQUIRED);
    mbedtls_ssl_conf_rng(&conf,mbedtls_ctr_drbg_random,&drbg);
    tls_ready=1;return 1;
fail:
    tls_release();return 0;
}
static void disconnect_tls(void){
    if(pc_connected){gm_pc_rpc(5,NULL,0,NULL,0);pc_connected=0;}
    if(conn){tcp_err(conn,NULL);tcp_recv(conn,NULL);tcp_abort(conn);conn=NULL;}
    if(queued){pbuf_free(queued);queued=NULL;}
    established=eof_rx=0;
    mbedtls_ssl_free(&ssl);
}
static int open_tls(const char *host){
    ip_addr_t addr;
    if(pc_link){
        if(gm_pc_rpc(2,host,strlen(host),NULL,0)<0)return 0;
        pc_connected=1;
        if(!soft_clock_is_set())return 0;
    }else{
    if(!lookup_host(host,&addr)||expired())return 0;
    conn=tcp_new();if(!conn)return 0;
    tcp_bind_netif(conn,&nic);tcp_err(conn,conn_error);tcp_recv(conn,conn_rx);
    if(tcp_connect(conn,&addr,443,conn_ok)!=ERR_OK)return 0;
    while(!established&&conn&&!expired())step_net();
    if(!conn||expired())return 0;
    }
    mbedtls_ssl_init(&ssl);
    if(mbedtls_ssl_setup(&ssl,&conf)||mbedtls_ssl_set_hostname(&ssl,host))return 0;
    mbedtls_ssl_set_bio(&ssl,NULL,bio_write,bio_read,NULL);
    return !mbedtls_ssl_handshake(&ssl)&&!mbedtls_ssl_get_verify_result(&ssl);
}
static int read_tls(unsigned char*p,size_t n){
    if(expired())return -1;
    int r=mbedtls_ssl_read(&ssl,p,n);
    return r==MBEDTLS_ERR_SSL_PEER_CLOSE_NOTIFY?0:r;
}
static int send_tls(const char *p,size_t n){
    while(n){
        int rc=mbedtls_ssl_write(&ssl,(const unsigned char*)p,n);
        if(rc<=0)return 0;
        p+=rc;n-=rc;
    }
    return 1;
}
#include "http.inc"

static void link_down(void){
    reset_http();
    if(linked){
        dhcp_release_and_stop(&nic);dhcp_cleanup(&nic);netif_set_down(&nic);netif_remove(&nic);linked=0;
    }
}
static void done_job(int n){
    job.result=n;
    taskENTER_CRITICAL();job_active=0;taskEXIT_CRITICAL();
}
static void phone_tick(void){
    static uint32_t since;
    static int tries;
    if(!phone_initialized){
        netif_set_link_down(&s_netif);netif_set_down(&s_netif);
        phone_initialized=1;
    }
    if(close_stream){reset_http();close_stream=0;}
    if(stop_network||!s_net_active){
        gm_https_cancel=0;
        if(linked)link_down();
        if(job_active)done_job(-1);
        phone_stage=0;
        if(stop_network){
            tls_release();
            netif_set_default(&s_netif);netif_set_up(&s_netif);
            taskENTER_CRITICAL();
            phone_initialized=phone_mode=stop_network=job_cancel=0;
            taskEXIT_CRITICAL();
        }
        return;
    }
    if(!linked){
        memset(&nic,0,sizeof nic);
        if(!netif_add(&nic,NULL,NULL,NULL,NULL,rndis_netif_init_cb,ethernet_input))return;
        netif_set_default(&nic);netif_set_up(&nic);netif_set_link_up(&nic);
        linked=1;since=ms_now();tries=0;
        if(dhcp_start(&nic)!=ERR_OK){link_down();phone_stage=7;return;}
    }
    pump_net();
    if(!dhcp_supplied_address(&nic)||ip4_addr_isany_val(*netif_ip4_gw(&nic))){
        phone_stage=ms_now()-since>12000?7:1;
        if(job_active)done_job(-1);
        return;
    }
    if(!soft_clock_is_set()||soft_clock_now_epoch()<1735689600U){
        static const char *servers[]={"ntp.aliyun.com","time.cloudflare.com","ntp.tencent.com"};
        phone_stage=tries>2?6:2;
        started=ms_now();limit=3600;job_cancel=0;
        if(!sync_time(servers[tries++%3]))return;
    }
    if(!tls_ready){
        if(phone_stage==5)return;
        phone_stage=3;
        if(!tls_init_local()){phone_stage=s_net_active?5:0;return;}
    }
    phone_stage=4;
    if(job_active){
        started=ms_now();limit=22000;
        int n=fetch_http();
        if(n<0||expired()){reset_http();n=-1;}
        done_job(n);
    }
}
void phone_stop(void){
    if(!phone_mode)return;
    net_service_set_active(false);
    job_cancel=stop_network=1;
    if(s_net_task){
        xSemaphoreGive(s_rx_sem);
        while(stop_network)vTaskDelay(1);
    }else{phone_mode=job_cancel=stop_network=0;}
    usb_service_set_mode(USB_SVC_MODE_NONE);
}
void phone_close_stream(void){close_stream=1;if(s_rx_sem)xSemaphoreGive(s_rx_sem);}
int phone_fetch(const char *uri,const char *cookie,char *buf,unsigned cap,unsigned off,unsigned range,unsigned *total,volatile unsigned *epoch,volatile unsigned *cancel){
    taskENTER_CRITICAL();
    if(!phone_mode||phone_stage!=4||!s_net_active||stop_network||job_active||*cancel){taskEXIT_CRITICAL();return -1;}
    job.uri=uri;job.cookie=cookie;job.buf=buf;job.cap=cap;job.off=off;job.range=range;
    job.total=0;job.result=-1;job.cancel=cancel;job_cancel=0;job_active=1;
    taskEXIT_CRITICAL();
    xSemaphoreGive(s_rx_sem);
    while(job_active){
        if(!range&&!external_client){int k=gm_app_key(4);if(k==4||k==8)job_cancel=1;}
        else vTaskDelay(1);
    }
    *total=job.total;*epoch=soft_clock_now_epoch();return job.result;
}

#include "gm_http.inc"
