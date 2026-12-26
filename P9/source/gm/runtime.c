#include "api.h"
#include "bsp_lradc.h"
#include "bsp_disp.h"
#include "config.h"
#include "vfs_storage.h"
#include "usb_service.h"
#include "usb_epm_responder.h"
#include "FreeRTOS.h"
#include "task.h"
#include "utils/cJSON.h"
#include "qrcodegen.h"
#include <string.h>
#include <stdio.h>
#include <stdlib.h>
extern uint32_t *ui_host_get_scanout_fb(void);
extern void arm926_dcache_clean_invalidate_all(void);
extern void gm_print16(uint16_t*,int,int,int,const char*,unsigned,int);
extern int gm_video(int,int,const char*);
extern int gm_get(const char*,const char*,char*,unsigned);
extern unsigned gm_epoch(void);
extern int stbi_zlib_decode_noheader_buffer(char*,int,const char*,int);
typedef unsigned U;
static uint16_t *screen,*canvas;
static char savefile[240];
static U held,raw,changed,down,sent,armed;
int gm_app_key(U wait){
    U t=xTaskGetTickCount();
    do{
        U k=bsp_lradc_poll_key(vfs_get_syscfg()->board_rev);
        k=k>=EPASS_KEY_1&&k<=EPASS_KEY_4?k-EPASS_KEY_1+1:0;
        U now=xTaskGetTickCount();
        if(k!=raw){raw=k;changed=now;}
        if(now-changed>=pdMS_TO_TICKS(18)){
            if(!armed)armed=!raw;
            else if(held!=raw){
                U v=sent?0:held;held=raw;down=now;sent=0;if(v)return v;
            }else if(held&&!sent&&now-down>=pdMS_TO_TICKS(600)){sent=1;return held+4;}
        }
        vTaskDelay(pdMS_TO_TICKS(4)+1);
    }while(xTaskGetTickCount()-t<pdMS_TO_TICKS(wait));
    return 0;
}
static void box(int x,int y,int w,int h,U c){
    if(x<0||x>=360||y<0||y>=640||w<=0||h<=0)return;
    if(w>360-x)w=360-x;
    if(h>640-y)h=640-y;
    uint16_t px=((c>>8)&0xf800)|((c>>5)&0x7e0)|((c>>3)&31);
    for(int j=0;j<h;j++)for(int i=0;i<w;i++)canvas[(j+y)*360+x+i]=px;
}
static void text(int x,int y,int end,const char*s,U color,int bold){
    if(x>=0&&x<360&&y>=16&&y<=622)gm_print16(canvas,x,y,end,s,color,bold);
}
static void show(int mode){
    int layer=DRM_WARPPER_LAYER_UI;
    if(mode<0){bsp_disp_layer_enable(layer,false);bsp_disp_commit();return;}
    if(!mode){
        memcpy(screen,canvas,460800);
        bsp_disp_layer_config(layer,2,DISP_FMT_RGB565,DISP_SAFE_OFFSET_X,0,360,640,720,screen,255,false);
    }else{
        uint32_t *p=(uint32_t*)screen;
        for(int y=0;y<56;y++)for(int x=0;x<360;x++){
            U v=canvas[y*360+x];
            p[mode==2?x*56+55-y:y*360+x]=v?0xff000000|((v&0xf800)<<8)|((v&0x7e0)<<5)|((v&31)<<3):0x58000000;
        }
        int w=mode==2?56:360;
        bsp_disp_layer_config(layer,2,DISP_FMT_ARGB8888,DISP_SAFE_OFFSET_X+(mode==2?304:0),0,w,mode==2?360:56,w*4,p,255,true);
    }
    bsp_disp_layer_enable(layer,true);bsp_disp_commit();(void)bsp_disp_wait_vsync(25);
}
static void qr(const char *s){
    uint8_t tmp[qrcodegen_BUFFER_LEN_FOR_VERSION(10)],data[sizeof(tmp)];
    if(!qrcodegen_encodeText(s,tmp,data,qrcodegen_Ecc_LOW,1,10,qrcodegen_Mask_AUTO,true))return;
    int n=qrcodegen_getSize(data),z=304/(n+8),a=180-z*n/2;
    box(26,146,308,308,0xffffff);
    for(int i=0;i<n;i++)for(int j=0;j<n;j++)if(qrcodegen_getModule(data,j,i))box(a+j*z,a+120+i*z,z,z,0);
}
static int store(void *buf,U n,int write){
    FIL f;UINT bytes=0;
    if(n>131072||f_open(&f,savefile,write?FA_WRITE|FA_CREATE_ALWAYS:FA_READ))return -1;
    FRESULT e=write?f_write(&f,buf,n,&bytes):f_read(&f,buf,n,&bytes);
    return f_close(&f)||e?-1:(int)bytes;
}
static void *parse(const char*s){return cJSON_Parse(s);}
static void *member(void*p,const char*k,int i){return !p?NULL:k?cJSON_GetObjectItemCaseSensitive(p,k):cJSON_GetArrayItem(p,i);}
static const char *str(void*p){return cJSON_IsString(p)?((cJSON*)p)->valuestring:"";}
static int64_t num(void*p){return cJSON_IsNumber(p)?(int64_t)((cJSON*)p)->valuedouble:0;}
static void drop(void*p){cJSON_Delete(p);}
extern void *gm_table[];
extern void gm_end_https(void);
static char gm_session[240];
const char *gm_session_path(void){return gm_session;}
void gm_worker_finished(void *arg){
    *(TaskHandle_t volatile *)arg=NULL;
    vTaskDelete(NULL);
    for(;;){}
}
static const GMA api={1,1,sizeof(GMA),63,malloc,free,snprintf,gm_app_key,box,text,show,gm_get,gm_epoch,parse,member,str,num,drop,store,gm_video,stbi_zlib_decode_noheader_buffer,qr,gm_table};
static void run(const char *path){
    FIL f;U h[8];UINT n;
    if(f_open(&f,path,FA_READ))goto bad;
    if(f_read(&f,h,32,&n)||n!=32||h[0]!=0x31414d47||h[1]!=api.major||h[2]>api.minor||
       h[3]<4||h[3]>h[4]||h[4]>524288||h[5]>=h[3]||(h[5]&3)||h[6]>16384||
       f_size(&f)!=32+h[3]+h[6]*4){f_close(&f);goto bad;}
    U sz=h[3]+h[6]*4;
    uint8_t*mem=calloc(1,sz>h[4]?sz:h[4]);
    if(!mem){f_close(&f);goto bad;}
    int ok=!f_read(&f,mem,sz,&n)&&n==sz&&epm_crc32(mem,sz)==h[7];
    f_close(&f);
    for(U i=0;ok&&i<h[6];i++){
        U at;memcpy(&at,mem+h[3]+4*i,4);
        if(at>h[3]-4||(at&3)||*(U*)(mem+at)>h[4])ok=0;
        else *(U*)(mem+at)+=(U)mem;
    }
    if(!ok){free(mem);goto bad;}
    memset(mem+h[3],0,h[6]*4);
    arm926_dcache_clean_invalidate_all();
    U zero=0;__asm__ volatile("mcr p15,0,%0,c7,c10,4\n mcr p15,0,%0,c7,c5,0"::"r"(zero):"memory");
    ((void(*)(const GMA*))(mem+h[5]))(&api);
    gm_end_https();gm_video(STOP,0,NULL);
    memset(mem,0,h[4]);free(mem);return;
bad:
    box(0,0,360,640,0x101825);text(22,260,350,"应用损坏或运行库版本不兼容",0xff89a8,1);
    text(22,305,350,"按键返回",0xffffff,0);show(0);gm_app_key(4500);
}
#include "phone.h"
static void net_title(void){
    box(0,0,360,640,0x0d151e);
    box(20,34,35,4,0x55e6dd);
    text(20,55,344,"INTERTIDAL /   NETWORK",0x55e6dd,1);
    text(20,101,344,"选择联网方式",0xffffff,1);
}
static int select_network(void){
    static const char*labels[]={"安卓以太网   /   ECM","安卓以太网   /   RNDIS","电脑网络桥   /   USB"};
    static const char*state[]={"等待手机识别网卡","正在获取 IP 地址","正在校准时间","正在建立安全环境","连接成功","安全环境初始化失败","校时失败，请检查网络","未获得地址，请开启共享"};
    int sel=0;
    for(;;){
        net_title();
        for(int i=0;i<3;i++){
            box(20,152+74*i,320,62,i==sel?0xdff6fc:0x1d2c3b);
            if(i==sel)box(20,152+74*i,5,62,0x21d0e0);
            text(38,174+74*i,334,labels[i],i==sel?0x101d29:0xd6e8ef,i==sel);
        }
        text(20,420,345,sel==2?"在电脑上运行 GunmuBridge":"手机打开 OTG，连接通行证",0xe6eff4,0);
        text(20,454,345,sel==2?"使用 USB 数据线连接":"选定后，开启以太网网络共享",0xa7bcca,0);
        text(20,588,345,"1 / 2 选择     3 确认     4 返回",0x9eb4c3,0);show(0);
        int k=0;
        while(!k)k=gm_app_key(120);
        if(k==4||k==8)return 0;
        if(k==1||k==5)sel=(sel+2)%3;
        if(k==2||k==6)sel=(sel+1)%3;
        if(k!=3)continue;
        if(usb_service_is_transfer_active())return 0;
        if(sel==2)return usb_service_get_mode()==USB_SVC_MODE_EPASS||!usb_service_set_mode(USB_SVC_MODE_EPASS);
        usb_service_set_mode(USB_SVC_MODE_NONE);
        phone_stage=0;
        phone_mode=sel?USB_SVC_MODE_RNDIS:USB_SVC_MODE_ECM;
        usb_service_set_mode(phone_mode);
        U start=xTaskGetTickCount();int last=-1;
        while(xTaskGetTickCount()-start<pdMS_TO_TICKS(65000)){
            int phase=phone_stage;
            if(phase!=last){
                last=phase;
                net_title();
                text(20,173,345,labels[sel],0xffffff,1);
                for(int i=0;i<4;i++)box(20+81*i,220,76,5,phase<=4&&phase>i?0x55e6dd:0x354656);
                text(20,262,345,state[phase],phase>4?0xff9a99:0x55e6dd,1);
                text(20,375,345,"请开启手机的以太网网络共享",0xffffff,0);
                text(20,410,345,"无反应可返回切换网卡类型",0xa7bcca,0);
                text(20,588,345,"4 返回",0xa7bcca,0);show(0);
            }
            if(phase==4){vTaskDelay(pdMS_TO_TICKS(400));return 1;}
            k=gm_app_key(80);if(k==4||k==8)break;
        }
        phone_stop();
    }
}

int gm_run(const char*path){
    if(!path||!strrchr(path,'/')||strlen(path)>210||usb_service_is_transfer_active())return -1;
    strcpy(savefile,path[0]=='@'?path+1:path);strcpy(strrchr(savefile,'/')+1,"data.bin");
    strcpy(gm_session,savefile);strcpy(strrchr(gm_session,47)+1,".session");
    screen=(uint16_t*)ui_host_get_scanout_fb();if(!screen)return -1;
    canvas=screen+360*640;armed=held=raw=changed=down=sent=0;
    usb_svc_mode_t was=usb_service_get_mode();
    if(was==USB_SVC_MODE_EPASS && path[0]=='@')run(path+1);
    else if(select_network())run(path);
    show(-1);memset(screen,0,921600);
    if(phone_mode)phone_stop();
    if(was!=usb_service_get_mode())usb_service_set_mode(was);
    for(int i=0;i<100&&bsp_lradc_poll_key(vfs_get_syscfg()->board_rev)!=EPASS_KEY_NONE;i++)vTaskDelay(pdMS_TO_TICKS(10));
    return 0;
}
