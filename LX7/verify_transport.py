from pathlib import Path
import tempfile,subprocess
c=(Path(__file__).parent/'system/port/epass_apps/gmnet.inc').read_text()
mock=r'''
#include <assert.h>
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
typedef unsigned TickType_t;
static unsigned tick,received;
typedef int usb_svc_mode_t;
typedef void (*net_udp_rx_cb_t)(const uint8_t *, unsigned, unsigned, unsigned, void *);
typedef struct {int active,link_up;char ip_str[32],peer_ip_str[32];} net_status_t;
static int current=3;
#define USB_SVC_MODE_EPASS 7
#define taskENTER_CRITICAL()
#define taskEXIT_CRITICAL()
#define xTaskGetTickCount() tick
#define vTaskDelay(k) tick+=(k)
#define pdMS_TO_TICKS(x) (x)
int usb_service_get_mode(void){return current;}
int usb_service_set_mode(int m){current=m;return 0;}
static void cb(const uint8_t *p,unsigned n,unsigned ip,unsigned port,void *ctx){
  assert(n==128 && port==9001 && ctx==&tick && p[127]==32);received++;
}
'''
tests=r'''
int main(void){
    unsigned h[5];uint8_t out[6200],p[24596],buf[24576];
    assert(!gn_begin("image_viewer")&&current==3);
    assert(gn_begin("usb_cast")==1&&current==7);
    assert(!gn_net_cast_start() && gn_exchange(NULL,0,out)==20);
    memcpy(h,out,20);assert(h[4]==65536 && h[2]==1);
    unsigned old=h[1];h[4]=1;memcpy(p,h,20);memset(p+20,23,24576);
    for(int i=0;i<12;i++){
        assert(gn_exchange(p,sizeof p,out)==20 && gn_net_cast_is_connected());
        assert(gn_net_cast_recv(buf,24576,2)==24576&&!memcmp(buf,p+20,24576));
    }
    assert(gn_net_cast_send_ctrl(buf,8)==8&&gn_exchange(NULL,0,out)==28&&!memcmp(out+20,buf,8));
    tick+=3100;assert(!gn_net_cast_is_connected());
    assert(gn_id!=old && channels[0].id!=h[3] && channels[0].r==0 && channels[0].w==0);
    assert(gn_exchange(p,21,out)==20 && !gn_net_cast_is_connected());
    memcpy(p,out,20);p[16]=1;p[17]=p[18]=p[19]=0;
    assert(gn_exchange(p,21,out)==20 && gn_net_cast_is_connected());
    assert(gn_net_cast_recv(buf,1,10)==1 && buf[0]==23);
    gn_end();assert(current==3&&gn_exchange(NULL,0,out)==0);
    assert(gn_begin("usb_cast")==1&&!gn_net_cast_start());
    assert(gn_exchange(p,sizeof p,out)==20 && gn_id!=old && !gn_net_cast_is_connected());
    assert(gn_net_cast_recv(buf,1,5)==0);
    gn_end();
    assert(gn_begin("pc_monitor")==1);
    gn_net_service_set_pcmon_cb(cb,&tick);
    gn_exchange(NULL,0,p);p[147]=32;
    gn_exchange(p,147,out);assert(!received);
    gn_exchange(p,148,out);assert(received==1);
    gn_end();
    assert(gn_begin("bambu_panel")==1);
    assert(gn_net_tunnel_acquire_ch(2,1)<0 && gn_net_tunnel_acquire_ch(0,1)<0);
    assert(!gn_open(0,32768)&&!gn_open(1,32768));
    for(int i=0;i<2;i++){
        gn_exchange(NULL,0,p);memcpy(h,p,20);
        h[4]=1;memcpy(p,h,20);p[20]=h[3];
        gn_exchange(p,21,out);
        int ch=channels[0].id==h[3]?0:1;
        assert(gn_net_tcp_recv_ch(ch,buf,1,1)==1&&buf[0]==(uint8_t)h[3]);
        gn_close(ch);
    }
    gn_end();assert(current==3);
    puts("PASS GN2 stream, reconnect, timeout, control, monitor, printer, mode restore");
}
'''
with tempfile.TemporaryDirectory() as d:
    text=mock+'\n'.join(l for l in c.splitlines() if not l.startswith('#include'))+tests
    exe=d+'/gn2'
    subprocess.run(['cc','-x','c','-g','-no-pie','-fsanitize=address,undefined','-','-o',exe],input=text,text=True,check=True)
    subprocess.run([exe],check=True)
