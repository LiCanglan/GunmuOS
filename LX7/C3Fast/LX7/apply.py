from pathlib import Path
import sys,shutil
here=Path(__file__).resolve().parent
root=Path(sys.argv[1])
changes={}
def edit(rel,needle,repl):
    p=root/rel
    s=changes.get(p) or p.read_text()
    assert s.count(needle)==1,(p,needle)
    changes[p]=s.replace(needle,repl)
edit('gm/net.c','extern volatile int gm_https_cancel;', 'extern volatile int gm_https_cancel;\n#include <stdio.h>\n#include "c3.inc"\n#include "stream.inc"')
edit('gm/net.c','    if(n)memcpy(request,src,n);','''    if(cmd==2){
        route3=exchange3(1,NULL,0,NULL,0)==0;
        if(!route3&&!ready3&&!gm_https_cancel){
            vTaskDelay(pdMS_TO_TICKS(40)+1);
            route3=exchange3(1,NULL,0,NULL,0)==0;
        }
        if(!route3&&stream3)return -1;
    }
    if(route3)return rpc3(cmd,src,n,dest,capacity);
    if(n)memcpy(request,src,n);''')
edit('app/cli_shell.c','            char ch = buf[i];','''            char ch = buf[i];
            extern int c3_console_byte(unsigned char);
            if(c3_console_byte((unsigned char)ch))continue;''')
edit('bsp/suniv/bsp_uart.c','#define RX_RING_SIZE        256U','#define RX_RING_SIZE        4096U')
edit('bsp/suniv/bsp_uart.c','void bsp_uart0_putc(char c)\n{\n    log_ring_push(c);','''static volatile int c3_tx,c3_quiet;
// Divisor comes from the live APB, not a board-specific assumed clock.
unsigned c3_rate(unsigned tier){
    unsigned apb=bsp_ccu_get_apb_hz(),target=tier==0?1050000:tier==1?525000:tier==2?265000:115200;
    unsigned div=(apb+8*target)/(16*target);
    return apb/(16*(div?div:1));
}
void c3_set_rate(unsigned rate){
    c3_quiet=1;
    unsigned div=(bsp_ccu_get_apb_hz()+8*rate)/(16*rate);
    if(!div)div=1;
    taskENTER_CRITICAL();
    for(unsigned i=0;i<50000 && !(REG32(UART0_LSR)&BIT(6));++i){}
    REG32(UART0_LCR)=UART_LCR_DLAB|UART_LCR_WLEN8;
    REG32(UART0_DLL)=div&255;
    REG32(UART0_DLH)=div>>8;
    REG32(UART0_LCR)=UART_LCR_WLEN8;
    REG32(UART0_FCR)=UART_FCR_FIFO_EN|(rate==115200?0:BIT(6));
    c3_quiet=rate!=115200;
    taskEXIT_CRITICAL();
}

void c3_uart_write(const char *s){
    c3_tx=1;
    while(*s){
        while(!(REG32(UART0_LSR)&UART_LSR_THRE)){}
        REG32(UART0_THR)=(unsigned char)*s++;
    }
    c3_tx=0;
}
void bsp_uart0_putc(char c)
{
    log_ring_push(c);
    if(c3_tx||c3_quiet)return;''')
edit('port/gm_http.inc','limit=30000;', 'limit=60000;')
edit('gm/runtime.c','电脑网络桥   /   USB','ESP32-C3  /  USB 网络桥')
edit('gm/runtime.c','在电脑上运行 GunmuBridge','ESP32-C3 Wi-Fi   /   UART')
edit('gm/runtime.c','使用 USB 数据线连接','或使用电脑 USB 网络桥')
shutil.copyfile(here/'c3.inc',root/'gm/c3.inc')
shutil.copyfile(here.parent/'GunmuC3Bridge/frame.h',root/'gm/frame.h')


shutil.copyfile(here/'stream.inc',root/'gm/stream.inc')
edit('bsp/suniv/bsp_uart.c','''            if (s_rx_sem != NULL) {
                xSemaphoreGiveFromISR(s_rx_sem, &woken);
            }
        }''','''        }
        if (s_rx_sem != NULL) xSemaphoreGiveFromISR(s_rx_sem, &woken);''')
edit('gm/net.c','static U base,count,length;', 'static U base,count;\nstatic volatile U length;')
edit('gm/net.c','    return cache?block(0):-1;', '''    if(!cache)return -1;
    if(!phone_mode&&(route3||exchange3(1,NULL,0,NULL,0)==0))return begin3();
    return block(0);''')
edit('gm/net.c','    while(n){\n        if(cancel)', '''    if(stream3)return read3(out,n,at);
    while(n){
        if(cancel)''')
edit('gm/net.c','gm_remote_abort(void){cancel=1;', 'gm_remote_abort(void){cancel=1;if(stream3)gm_https_cancel=1;')
edit('gm/net.c','gm_remote_end(void){if(phone_mode)', 'gm_remote_end(void){stop3();if(phone_mode)')
edit('port/gm_http.inc','int gm_https(', 'static int gm_https_impl(')
edit('port/gm_http.inc','void gm_end_https(void){','''// Shared TLS state cannot be used simultaneously by the app and the reader.
static volatile int tls_busy3;
static void lock3(void){
    for(;;){
        taskENTER_CRITICAL();
        if(!tls_busy3){tls_busy3=1;taskEXIT_CRITICAL();return;}
        taskEXIT_CRITICAL();vTaskDelay(1);
    }
}
int gm_https(const char*u,const char*c,const char*f,char*h,unsigned hc,char*b,unsigned cap,unsigned off,unsigned*t){
    lock3();
    int r=gm_https_impl(u,c,f,h,hc,b,cap,off,t);
    tls_busy3=0;
    return r;
}
void gm_end_https(void){
    lock3();''')
edit('port/gm_http.inc','    gm_https_cancel=0;\n}', '    gm_https_cancel=0;tls_busy3=0;\n}')
edit('port/http.inc','static unsigned media_at,media_size;', 'static unsigned media_at,media_size,media_end;')
edit('port/http.inc','unsigned n=media_size-media_at;', 'unsigned n=media_end-media_at;')
edit('port/http.inc','if(media_at==media_size)reset_http();','if(media_at==media_end)reset_http();')
edit('port/http.inc','if(strncmp(buf+len,"HTTP/1.",7)||strncmp(buf+len+8,job.range?" 206":" 200",4))return -1;', '''int whole=job.range&&!job.off&&!strncmp(buf+len+8," 200",4);
    if(strncmp(buf+len,"HTTP/1.",7)||(!whole&&strncmp(buf+len+8,job.range?" 206":" 200",4)))return -1;''')
edit('port/http.inc','''        if(!has_range||chunked||first!=job.off||first>last||last+1!=total||(has_len&&bytes!=total-first))return -1;''','''        if(whole){
            if(has_range||!has_len||!bytes)return -1;
            first=0;last=bytes-1;total=bytes;
        }else if(!has_range)return -1;
        if(chunked||first!=job.off||first>last||last>=total||(has_len&&bytes!=last-first+1))return -1;
        media_end=last+1;''')
edit('port/epass_apps/vp_mediaplayer_rtos.c','''        if(gm_remote_begin(url)||vp_mp_init(&vp,NULL,360,640)||vp_mp_play_video(&vp,"@network")){
            gm_video(STOP,0,NULL);return -1;
        }''','''        int fail=gm_remote_begin(url)?-21:vp_mp_init(&vp,NULL,360,640)?-22:
                 vp_mp_play_video(&vp,"@network")?-23:0;
        if(fail){gm_video(STOP,0,NULL);return fail;}''')


edit('port/http.inc','static int media_part(void){','''extern void gm_c3_payload(int);
extern int gm_c3_connected(void);
static int media_part(void){''')
edit('port/phone.inc','    int r=mbedtls_ssl_read(&ssl,p,n);',"""    extern void gm_c3_payload(int);
    gm_c3_payload(pc_link);
    int r=mbedtls_ssl_read(&ssl,p,n);
    gm_c3_payload(0);""")
edit('port/http.inc','            if(!open_tls(host))return -1;',r'''            if(!open_tls(host)){
                if(pc_link)printf("[GM] TLS open failed, link=%s\n",gm_c3_connected()?"C3":"USB/probe");
                return -1;
            }''')
edit('port/http.inc','    int whole=job.range',r'''    if(pc_link&&strncmp(buf+len+8," 200",4)&&strncmp(buf+len+8," 206",4))
        printf("[GM] HTTP status %.3s\n",buf+len+9);
    int whole=job.range''')
edit('port/gm_http.inc','    if(n<0||expired()){reset_http();n=-1;}',r'''    if(n<0&&!expired()&&!form&&!total&&gm_c3_connected()&&
       (!strncmp(uri,"https://api.bilibili.com/x/web-interface/index/top/rcmd?",sizeof("https://api.bilibili.com/x/web-interface/index/top/rcmd?")-1)||
        !strncmp(uri,"https://api.bilibili.com/x/web-interface/popular?",sizeof("https://api.bilibili.com/x/web-interface/popular?")-1))){
        reset_http();
        if(!gm_https_cancel){
            if(headers&&hdr_cap)headers[0]=0;
            n=fetch_http();
        }
    }
    if(n<0||expired()){reset_http();n=-1;}''')
for p,s in changes.items():p.write_text(s)
