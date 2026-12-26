/* INTERTIDAL UI adapter. All panel mutations and catalog snapshots run on the UI task. */
#include "FreeRTOS.h"
#include "task.h"
#include "bsp_disp.h"
#include "bsp_pwm.h"
#include "bsp_ccu.h"
#include "gm_memory.h"
#include "gm_panel.h"
#include "bsp_lradc.h"
#include "bsp_timer.h"
#include "plat_soc.h"
#include "config.h"
#include "prts/prts.h"
#include "app_leave.h"
#include "lvgl.h"
#include "key_rtos.h"
#include "utils/stb_image.h"
#include "usb_service.h"
#include "ui_screens/screen_manager.h"
#include "ui_screens/ui_plane.h"
#include "next_ui/ui_status_bar_next.h"
#include "epass_apps/epass_apps_rtos.h"
#include "mpy_app_host.h"
#include "render/mediaplayer.h"
extern mediaplayer_t g_mediaplayer;
extern void mediaplayer_release_dma(mediaplayer_t *);
#include "vfs_storage.h"
#include "ota_updater.h"
#include "core.h"
#include <stdio.h>
extern prts_t g_prts;
extern settings_t g_settings;
extern uint32_t *ui_host_get_scanout_fb(void);
extern void gm_govern(bool busy),gm_event(void);
extern volatile uint32_t gm_tune;
static unsigned opened,modal,yes,force,restore,home,return_home,ready;
static unsigned key_queue[8],key_head,key_tail;
static int x0=360,y0=640,x1,y1,exposed,goal,start_width,plane_w,closing,alpha;
static int stored_light;
static U move_t,bat_at,route;
enum { BUILTINS=9 };
static AppEntry apps[BUILTINS + MPY_MAX_APPS];
static const unsigned intervals[]={0,2,3,4}, modes[]={0,1,2,3,5}, order[]={0,1,2,3,4,8,5,6,7};
static U wrap(int v,int count){return count>0?(v+count)%count:0;}
U clockms(void){return xTaskGetTickCount();}
void gm_damage(int x,int y,int w,int h){
    if(x<x0)x0=cap(x,0,360);
    if(y<y0)y0=cap(y,0,640);
    if(x+w>x1)x1=cap(x+w,0,360);
    if(y+h>y1)y1=cap(y+h,0,640);
}
/* Sample existing counters only while a drawer is visible. No timer,
 * task list walk or framebuffer allocation. Use the same microsecond
 * clock for both sides of the FreeRTOS idle-time ratio. */
static struct {
    U valid,at,us,idle,frames;
    int values[MON_COUNT];
} stats;
static int used_ram_percent(void){
    U mib=gm_ram.mib;
    if(mib!=32 && mib!=64)return -1;
    U used=gm_used_ram_bytes()>>10;
    U total=mib<<10;
    return used<=total?(int)((used*100+total/2)/total):-1;
}
static void monitor(U now,int full,H *scan){
    U changed=0;
    if(!stats.valid || now-stats.at>=(ECO?2000u:1000u)){
        U time=portGET_RUN_TIME_COUNTER_VALUE();
        U idle=ulTaskGetIdleRunTimeCounter(),frames=gm_frames;
        U dt=time-stats.us,rest=idle-stats.idle,count=frames-stats.frames;
        int next[MON_COUNT];
        next[MON_CPU]=next[MON_FPS]=-1;
        /* Unsigned subtraction works across wrap. Discard discontinuities
         * after a stall. A missing measurement must not read as zero. */
        if(stats.valid && dt>=500000u && dt<=10000000u){
            if(rest<=dt)next[MON_CPU]=((dt-rest)*100u+dt/2)/dt;
            if(count<=4000u){
                U rate=(count*1000000u+dt/2)/dt;
                if(rate<=999)next[MON_FPS]=rate;
            }
        }
        next[MON_RAM]=used_ram_percent();
        U hz=bsp_ccu_get_cpu_hz();
        next[MON_MHZ]=hz>=1000000u && hz<1000000000u?(int)(hz/1000000u):-1;
        for(U i=0;i<MON_COUNT;i++){
            if(next[i]!=stats.values[i])changed|=1u<<i;
            stats.values[i]=next[i];
        }
        stats.at=now;stats.us=time;stats.idle=idle;stats.frames=frames;stats.valid=1;
    }
    if(full||changed)gm_metrics(stats.values,changed,full,scan);
}
static void copy_damage(H *dst){
    if(x1>x0 && y1>y0){
        if(x1-x0>300)memcpy(dst+y0*360,S->fb+y0*360,(y1-y0)*720);
        else for(int y=y0;y<y1;y++)memcpy(dst+y*360+x0,S->fb+y*360+x0,(x1-x0)*2);
    }
    x0=360;y0=640;x1=y1=0;
}
B *gm_icon(char *file,int *w,int *h){
    char path[272];FIL f;UINT n;int channels;
    if(!file[0])return NULL;
    if(file[0]=='A'&&file[1]==':')file+=2;
    if(!vfs_resolve_path(file,path,sizeof(path)) || f_open(&f,path,FA_READ)!=FR_OK)return NULL;
    size_t bytes=f_size(&f); B *data=NULL,*out=NULL;
    if(bytes && bytes<=1024*1024 && (data=malloc(bytes))!=NULL &&
       f_read(&f,data,bytes,&n)==FR_OK && n==bytes &&
       stbi_info_from_memory(data,n,w,h,&channels) && *w>0&&*h>0&&*w<=1024&&*h<=1024)
        out=stbi_load_from_memory(data,n,w,h,&channels,4);
    f_close(&f);free(data);return out;
}
void gm_icon_free(void *p){stbi_image_free(p);}
static void catalog(void){
    pthread_mutex_lock(&g_prts.catalog_lock);
    g.total=cap(g_prts.operator_count,0,128);
    g.current=cap(g_prts.operator_index,0,g.total?g.total-1:0);
    if(g.pos>g.total)g.pos=g.total;
    if(g.pos<g.total)g.page=g.pos/3;
    else if(g.page*3>=g.total)g.page=g.total?(g.total-1)/3:0;
    memset(g.cards,0,sizeof(g.cards));
    for(int j=0;j<3 && g.page*3+j<g.total;j++){
        const prts_operator_entry_t *o=g_prts.operators[g.page*3+j];
        if(!o)continue;
        Card *c=&g.cards[j];
        _Static_assert(sizeof(c->title)==sizeof(o->operator_name),"catalog title size");
        memcpy(c->title,o->operator_name,sizeof(c->title));
        c->title[sizeof(c->title)-1]=0;
        snprintf(c->note,sizeof(c->note),"%.256s",o->description);
        snprintf(c->icon,sizeof(c->icon),"%.128s",o->icon_path);
        c->intro=o->intro_video.enabled;
        c->overlay=o->opinfo_params.type!=OPINFO_TYPE_NONE;
        if(o->opinfo_params.type==OPINFO_TYPE_ARKNIGHTS){
            snprintf(c->name,sizeof(c->name),"%.20s",o->opinfo_params.operator_name);
            snprintf(c->code,sizeof(c->code),"%.40s",o->opinfo_params.operator_code);
        }
    }
    pthread_mutex_unlock(&g_prts.catalog_lock);
}
void gm_invalidate(void){memset(S->ids,0,sizeof(S->ids));memset(S->other_ids,0,sizeof(S->other_ids));force=1;}
static int current_width(void){return !modal&&g.scene==6&&S->page?GM_ADJUST:GM_DRAWER;}
bool gm_ready(void){return ready && S->fb;}
bool gm_active(void){return opened!=0;}
static void drop(void){
    if(!opened)return;
    opened=0;modal=0;S->app_page=S->page=S->active=S->edit=S->picker=0;g.edit=0;
    ui_plane_release();
    exposed=goal=start_width=closing=plane_w=alpha=route=0;
    stats.valid=0;
    memset(ui_host_get_scanout_fb(),0,360*640*4);
    ui_status_bar_next_set_visible(true);
    lv_obj_invalidate(lv_screen_active());
}
static void view(unsigned scene,unsigned pos){
    if(!opened){
        ui_status_bar_next_set_visible(false);
        bsp_disp_hwc_battery_set(false,0,false,true,0);
        memset(ui_host_get_scanout_fb(),0,360*640*4);
        if(!ui_plane_acquire()){ui_status_bar_next_set_visible(true);return;}
        gm_glass_open();
        bsp_disp_layer_enable(DRM_WARPPER_LAYER_UI,false);
        bsp_disp_commit();
        opened=1;
    }
    modal=0;yes=0;closing=0;
    g.scene=scene;g.pos=pos;g.edit=S->picker=S->app_page=S->app_error=S->page=S->edit=0;
    g.sd=vfs_storage_is_sd_mounted();
    S->active=0;S->direction=0;
    force=1;
    if(scene==1)catalog();
}
static void menu(void){view(0,order[home]);}
static void read_config(void){
    syscfg_data_t *c=vfs_get_syscfg();
    g.mode=c->ctrl_word&7;
    g.values[0]=cap(c->brightness,0,9);
    g.values[1]=c->switch_interval>=2&&c->switch_interval<=4?c->switch_interval-1:0;
    g.values[2]=cap(c->switch_mode,0,2);
    g.values[3]=c->usb_mode==5?4:cap(c->usb_mode,0,3);
    S->set.word=0;S->theme=0;S->swap_br=!!c->swap_br;
    if(c->reserved[0]==0x47 && c->reserved[1]==7){
        S->theme=c->reserved[2]&3;
        gm_eco=c->reserved[3]&1;
        S->set.sharp=cap((int8_t)c->reserved[4],-5,5);
        S->set.level=cap((int8_t)c->reserved[5],-10,10);
        int temp=(int8_t)c->reserved[6];
        S->set.temp=temp>=-6 && temp<=6 ? temp : 0;
    }
    gm_tune=S->set.word;
    if(ECO && g.values[0]>4)g.values[0]=4;
    select_colors();
}
/* Preserve the existing power-on minimum of level 1 and the Eco limit. */
int gm_run_brightness(void){
    const syscfg_data_t *cfg=vfs_get_syscfg();
    return cap(cfg?cfg->brightness:6,1,ECO?4:9);
}
static int save(void){
    syscfg_data_t *c=vfs_get_syscfg();
    if(ECO && g.values[0]>4)g.values[0]=4;
    settings_lock(&g_settings);
    c->ctrl_word=g.mode;
    g_settings.ctrl_word.lowbat_trip=g.mode&1;
    g_settings.ctrl_word.no_intro_block=(g.mode>>1)&1;
    g_settings.ctrl_word.no_overlay_block=(g.mode>>2)&1;
    g_settings.brightness=c->brightness=g.values[0];
    g_settings.switch_interval=c->switch_interval=intervals[g.values[1]];
    g_settings.switch_mode=c->switch_mode=g.values[2];
    g_settings.usb_mode=c->usb_mode=modes[g.values[3]];
    c->reserved[0]=0x47;c->reserved[1]=7;c->reserved[2]=S->theme;c->reserved[3]=gm_eco;
    c->reserved[4]=S->set.sharp;c->reserved[5]=S->set.level;c->reserved[6]=S->set.temp;
    settings_unlock(&g_settings);
    bsp_pwm0_set_brightness_level(c->brightness);
    return vfs_save_syscfg();
}
void gm_welcome(uint16_t *fb,unsigned count){
    S->font=gm_art; S->ram=gm_ram.mib;
    
    g.sd=vfs_storage_is_sd_mounted();S->apps=apps;
    read_config();
    if(!init_panel())return;
    S->crc=syscfg_crc32("INTERTIDAL-LX7P",15);
    authorization(count);
    scan_boot(50);
    memcpy(fb,S->fb,360*640*2);
    ready=1;
}
void gm_scan(uint16_t *fb,int progress){
    if(!ready)return;
    int old=S->y;
    scan_boot(progress);
    if(old>=67&&old<=292)memcpy(fb+360*old,S->fb+360*old,720);
    memcpy(fb+360*S->y,S->fb+360*S->y,720);
    memcpy(fb+360*592,S->fb+360*592,720*38);
}
static void list_apps(void){
    static const AppEntry builtins[]={
        {"潮间带系统维护","固件更新 / A/B 槽位"}, {"潮间带视频播放器","H.264 / MP4"},
        {"潮间带图片查看器","图片浏览"}, {"潮间带电子书阅读器","文本阅读"},
#ifdef GM_SD_ONLY
        {"潮间带恢复模式","按住操作键开机"},
#else
        {"潮间带恢复模式","重启进入中文引导程序"},
#endif
        {"潮间带2048","数字合并"},{"潮间带贪吃蛇","方向控制"},{"潮间带俄罗斯方块","方块消除"},{"潮间带飞行小鸟","跳跃挑战"}
    };
    /* Pin maintenance. Put installed apps directly below it, promoting
     * an equivalent built-in only once rather than duplicating its row. */
    _Static_assert(sizeof(builtins)/sizeof(*builtins)==BUILTINS,"app slots");
    for(unsigned j=0;j<BUILTINS;j++){
        apps[j]=builtins[j];
        apps[j].folder=j;
    }
    unsigned used=1;
    S->app_count=1;
    for(int i=0;i<mpy_app_host_count();i++){
        const mpy_app_entry_t *m=mpy_app_host_get(i);
        if(!m)continue;
        if(S->app_count>=APP_MAX-BUILTINS)break;
        int id=m->action;
        if(id>BUILTINS)continue;
        int native=id>0;
        unsigned target=native?(unsigned)(id-1):BUILTINS+(unsigned)i;
        if(native && target && (used&(1U<<target)))continue;
        AppEntry *a=&apps[target?S->app_count++:0];
        *a=(AppEntry){.folder=target};
        const char *kind="MicroPython";
        if(native){
            used|=1U<<target;
            /* A manifest cannot rename a built-in maintenance action. */
            kind="打开内置版";
            snprintf(a->title,sizeof(a->title),"%s",builtins[target].title);
        }else{
            const char *label=m->name;
            if(strstr(m->script_path,"/video_player/"))label="潮间带视频播放器";
            if(strstr(m->script_path,"/image_viewer/"))label="潮间带图片查看器";
            if(strstr(m->script_path,"/ebook_reader/"))label="潮间带电子书阅读器";
            if(strstr(m->script_path,"/usb_cast/"))label="潮间带USB 副屏投屏";
            if(strstr(m->script_path,"/pc_monitor/"))label="潮间带电脑性能监控";
            if(strstr(m->script_path,"/bambu_panel/"))label="潮间带拓竹副屏";
            if(strstr(m->script_path,"/GunmuBili/"))label="潮间带哔哩哔哩";
            snprintf(a->title,sizeof(a->title),"%s",label);
            if(id==APP_EPAPP){
                kind="EPAPP";
                if(strstr(m->script_path,"/video_player/"))used|=1U<<1;
                if(strstr(m->script_path,"/image_viewer/"))used|=1U<<2;
                if(strstr(m->script_path,"/ebook_reader/"))used|=1U<<3;
            }
            if(id==APP_GMA)kind="GMA / 本机";
            if(id==APP_INCOMPLETE)kind="文件不全";
            else if(id==APP_WRONG_PANEL)kind="屏幕不匹配";
            else if(id==APP_TOO_LARGE)kind="脚本过大";
            else if(id==APP_LINUX_ONLY)kind=m->is_bg?"仅限 Linux":m->from_sd?"Linux":"Linux / 需 TF 卡";
        }
        snprintf(a->note,sizeof(a->note),"%s / %s",m->from_sd?"TF 卡":"内置盘",kind);
    }
    for(unsigned j=1;j<BUILTINS;j++)if(!(used&(1U<<j))){
        AppEntry *a=&apps[S->app_count++];
        *a=builtins[j];a->folder=j;
    }
    S->app_page=1;S->app_ix=0;S->app_error=0;force=1;
}
static void focus_app(unsigned action){
    for(unsigned i=0;i<S->app_count;i++)if(apps[i].folder==action){S->app_ix=i;return;}
}
void gm_rescan_apps(void){
    bool live=opened && S->app_page && g.scene==0;
    unsigned old=live?apps[S->app_ix].folder:0;
    char path[sizeof(((mpy_app_entry_t*)0)->script_path)]={0};
    if(old>=BUILTINS){
        const mpy_app_entry_t *m=mpy_app_host_get((int)(old-BUILTINS));
        if(m)memcpy(path,m->script_path,sizeof(path));
    }
    mpy_app_host_rescan();
    if(!live)return;
    list_apps();
    S->active=0;
    if(old<BUILTINS){focus_app(old);return;}
    if(path[0])for(int i=0;i<mpy_app_host_count();i++){
        const mpy_app_entry_t *m=mpy_app_host_get(i);
        if(m&&!strcmp(path,m->script_path)){focus_app(BUILTINS+i);return;}
    }
}
static void prompt(unsigned which){modal=which;yes=0;force=1;S->active=0;}
/* Linux profiles are transient. Never rewire the running RTOS or change syscfg. */
extern void gm_lx_panel(unsigned mode,unsigned rev,unsigned item,unsigned n,unsigned wait,unsigned state);
extern void lx_config(unsigned rev,const unsigned *raw);
static unsigned lx_board, lx_samples[4], lx_hint, lx_n, lx_wait, lx_last, lx_stable, lx_at, lx_start;
static unsigned lx_have[4],lx_saved[4][4];
static void lx_begin(void){
    const syscfg_data_t *cfg=vfs_get_syscfg();
    lx_board=cfg && cfg->board_rev<=3 ? cfg->board_rev : 1;
    lx_hint=lx_have[lx_board];lx_n=lx_wait=0;
    prompt(8);
}
static void lx_capture(unsigned now,unsigned raw){
    if(now-lx_start>15000){
        lx_hint=3;prompt(7);return;
    }
    if(now-lx_at<10)return;
    lx_at=now;
    if(lx_wait){
        if(raw<=55){lx_stable=0;return;}
        if(++lx_stable<3)return;
        lx_wait=lx_stable=0;lx_last=64;force=1;lx_start=now;
        if(lx_n==4){
            if(lx_hint!=2){
                memcpy(lx_saved[lx_board],lx_samples,sizeof(lx_samples));
                lx_hint=lx_have[lx_board]=1;
                prompt(7);
            }else lx_n=0;
        }
        return;
    }
    if(raw>55){lx_stable=0;return;}
    if(!lx_stable || raw+1<lx_last || raw>lx_last+1){
        lx_last=raw;lx_stable=1;return;
    }
    if(++lx_stable<3)return;
    lx_wait=1;lx_stable=0;force=1;lx_start=now;
    for(unsigned i=0;i<lx_n;i++){
        if(raw+3>=lx_samples[i] && lx_samples[i]+3>=raw){
            lx_hint=2;return;
        }
    }
    lx_hint=0;
    lx_samples[lx_n++]=raw;
}


static char lx_path[192];
extern int lx_launch(const char *);
static void run_app(void){
    if(S->app_ix>=S->app_count)return;
    unsigned i=apps[S->app_ix].folder;
#ifdef GM_SD_ONLY
    if(i==4){prompt(6);return;}
#else
    if(i==4){prompt(4);return;}
#endif
    
    if(i>=5&&i<=8){
        char id[2]={'0'+i-5,0};
        if(epass_apps_request_launch(EPASS_APP_GM_PLAY,id)){restore=i+1;drop();}
        else {S->app_error=1;force=1;}
        return;
    }
    if(i>=BUILTINS){
        const mpy_app_entry_t *m=mpy_app_host_get(i-BUILTINS);
        if(!m||m->action==APP_INCOMPLETE)S->app_error=3;
        else if(m->action==APP_WRONG_PANEL)S->app_error=4;
        else if(m->action==APP_TOO_LARGE)S->app_error=5;
        else if(m->action==APP_GMA||m->action==APP_EPAPP){
            if(usb_service_is_transfer_active()){prompt(5);return;}
            if(epass_apps_request_launch(EPASS_APP_GM_PLAY,m->script_path)){restore=i+1;drop();return;}
            S->app_error=1;
        }
        else if(m->action==APP_LINUX_ONLY && !m->is_bg && m->from_sd){
            memcpy(lx_path,m->script_path,sizeof(lx_path));
            lx_begin();
        }else if(m->action!=APP_SCRIPT)S->app_error=m->is_bg?1:2;
        else if(!mpy_app_host_launch(i-BUILTINS)){drop();return;}
        else S->app_error=1;
        force=1;return;
    }
    if(epass_apps_request_launch((epass_app_id_t)(i+1),NULL)){restore=i+1;drop();}
    else {S->app_error=1;force=1;}
}
void gm_restored(void){
    if(restore){menu();list_apps();focus_app(restore-1);restore=0;}
}
static void handle_dialog(int dir,int ok,int back){
    if(modal==8){
        if(dir){lx_board=(lx_board+dir+4)%4;lx_hint=lx_have[lx_board];force=1;return;}
        if(ok)prompt(7);
        else if(back)prompt(0);
        return;
    }
    if(modal==7){
        if(dir){yes=(yes+dir+4)%4;force=1;return;}
        if(back||(ok && !yes)){prompt(8);return;}
        if(!ok)return;
        if(yes==2){
            lx_at=lx_start=clockms();lx_n=lx_stable=lx_hint=0;lx_wait=1;
            key_head=key_tail;prompt(9);return;
        }
        if(yes==3){lx_hint=lx_have[lx_board]=0;prompt(7);return;}
    }
    if(dir){if(modal<5){yes=!yes;force=1;}return;}
    unsigned action=modal;
    modal=0;force=1;
    if(back||!ok||!yes||action==5||action==6)return;
    if(usb_service_is_transfer_active()){prompt(5);return;}
    if(action==7){
        unsigned i=apps[S->app_ix].folder;
        const mpy_app_entry_t *m=i>=BUILTINS?mpy_app_host_get(i-BUILTINS):NULL;
        if(!m||!m->from_sd||m->is_bg||m->action!=APP_LINUX_ONLY||strcmp(m->script_path,lx_path)){prompt(5);return;}
        usb_svc_mode_t was=usb_service_get_mode();
        if(usb_service_set_mode(USB_SVC_MODE_NONE)){prompt(5);return;}
        prts_hold_playback(&g_prts);
        mediaplayer_release_dma(&g_mediaplayer);
        lx_config(lx_board,lx_have[lx_board]?lx_saved[lx_board]:NULL);
        S->app_error=lx_launch(lx_path);
        prts_resume_playback(&g_prts);
        usb_service_set_mode(was);
        return;
    }
    if(action==1)epass_safe_reboot();
    if(action==2)app_leave(0,EXITCODE_SHUTDOWN);
    if(action==3){
        if(!vfs_storage_is_sd_mounted()){prompt(5);return;}
        prts_hold_playback(&g_prts);
        if(usb_service_set_mode(USB_SVC_MODE_NONE)==0 && vfs_storage_format_sd_safe()==0)epass_safe_reboot();
        usb_service_set_mode(modes[g.values[3]]);
        prts_resume_playback(&g_prts);
        prompt(5);
    }
    if(action==4){
        if(ota_request_bootloader()==OTA_OK)epass_safe_reboot();
        else prompt(5);
    }
}
static void calibration_key(int dir,int ok,int back){
    if(S->edit){
        if(dir){
            Tune t={.word=S->set.word};
            int lim=S->focus==0?5:S->focus==1?10:6;
            I8 *x=(I8*)&t+S->focus;*x=cap(*x+dir,-lim,lim);
            S->set.word=t.word;
        }else{
            if(back)S->set=S->saved;
            if(ok)S->message=save()?2:1;
            S->edit=0;
        }
    }else if(dir){S->focus=wrap(S->focus+dir,6);S->message=0;}
    else if(back||S->focus==5){S->page=0;force=1;}
    else if(S->focus==3||S->focus==4){
        syscfg_data_t *c=vfs_get_syscfg();
        U was=!!c->swap_br;
        Tune old=S->set;
        if(S->focus==3){
            S->set.word=0;
            c->swap_br=gm_panel_swap(c->board_rev,c->screen_type,was);
        }else c->swap_br=!was;
        if(save()){
            c->swap_br=was;S->set=old;S->message=2;
            c->reserved[4]=old.sharp;c->reserved[5]=old.level;c->reserved[6]=old.temp;
        }else S->message=1;
        S->swap_br=!!c->swap_br;
        if(S->swap_br!=was)bsp_disp_set_swap_br(S->swap_br);
        force=1;
    }
    else {S->saved=S->set;S->edit=1;S->message=0;}
    gm_tune=S->set.word;
}
static void pref_key(int dir,int ok,int back){
    unsigned i=g.pos;
    if(S->page){calibration_key(dir,ok,back);return;}
    if(S->picker){
        if(dir){S->theme^=1;select_colors();force=1;}
        else {if(back){S->theme=S->stored_theme;select_colors();}else save();S->picker=0;force=1;}
        return;
    }
    if(g.edit){
        unsigned field=i==3?2:i==4?1:3;
        if(dir)g.choice=wrap(g.choice+dir,i==3?3:i==4?4:5);
        else{
            if(ok){
                if(i==5 && (usb_service_is_transfer_active() || usb_service_set_mode(modes[g.choice])!=0))prompt(5);
                else {g.values[field]=g.choice;save();}
            }
            g.edit=0;force=1;
        }
        return;
    }
    if(dir){g.pos=wrap(i+dir,11);return;}
    if(back||i==10){menu();return;}
    if(i<3)g.mode^=1u<<i;
    else if(i<6){g.edit=1;g.choice=g.values[i==3?2:i==4?1:3];return;}
    else if(i==6){S->swap_br=!!vfs_get_syscfg()->swap_br;S->page=1;S->focus=S->message=0;force=1;return;}
    else if(i==7){gm_eco^=1;force=1;}
    else if(i==8){S->stored_theme=S->theme;S->picker=1;force=1;return;}
    else if(i==9){S->theme^=2;select_colors();force=1;}
    save();
}

static void select_key(unsigned k){
    if(k==EPASS_LV_KEY_HOME){
        key_head=key_tail;
        return_home=0;
        if(!opened || closing)return;
        /* Leave live previews without committing or confirming a dialog. */
        if(g.scene==6 && S->picker){S->theme=S->stored_theme;select_colors();}
        if(g.scene==6 && S->page && S->edit){S->set=S->saved;gm_tune=S->set.word;}
        if(!g.scene && g.edit){g.values[0]=stored_light;bsp_pwm0_set_brightness_level(stored_light);}
        S->active=0;
        closing=1;
        return;
    }
    int dir=k==LV_KEY_LEFT?-1:k==LV_KEY_RIGHT?1:0,ok=k==LV_KEY_ENTER,back=k==LV_KEY_ESC;
    if(closing){
        closing=0;
        if(dir)view(1,g_prts.operator_index<0?0:g_prts.operator_index);
        return;
    }
    if(!opened){
        if(dir){view(1,g_prts.operator_index<0?0:g_prts.operator_index);}
        else menu();
        return;
    }
    if(modal){handle_dialog(dir,ok,back);return;}
    if(g.scene==6){pref_key(dir,ok,back);return;}
    if(g.scene==1){
        if(dir){g.pos=wrap(g.pos+dir,g.total+1);catalog();}
        else if(back||g.pos==g.total)menu();
        else if(prts_request_set_operator(&g_prts,g.pos))drop();
        return;
    }
    if(g.scene==2){
        if(dir)g.pos^=1;
        else if(back||g.pos)menu();
        else prompt(3);
        return;
    }
    if(S->app_page){
        if(S->app_error && !dir){S->app_error=0;force=1;return;}
        if(back)menu();
        else if(dir){S->app_error=0;S->app_ix=wrap(S->app_ix+dir,S->app_count);}
        else run_app();
        return;
    }
    if(g.edit){
        if(dir){
            g.values[0]=cap((int)g.values[0]+dir,0,ECO?4:9);
            bsp_pwm0_set_brightness_level(g.values[0]);
        }else{
            g.edit=0;
            if(back){g.values[0]=stored_light;bsp_pwm0_set_brightness_level(stored_light);}
            else save();
        }
        return;
    }
    if(dir){home=wrap(home+dir,9);g.pos=order[home];return;}
    if(back){closing=1;S->active=0;return;}
    switch(g.pos){
    case 0:view(1,g_prts.operator_index<0?0:g_prts.operator_index);break;
    case 1:view(6,0);break;
    case 2:view(2,1);break;
    case 3:case 4:{
        unsigned gallery=g.pos==4;
        drop();
        if(gallery)gm_gallery_from_menu();
        else screen_show(SCREEN_FILEMANAGER);
        break;
    }
    case 8:list_apps();break;
    case 5:stored_light=g.values[0];g.edit=1;break;
    case 6:prompt(1);break;
    case 7:prompt(2);break;
    }
}
bool gm_key(unsigned k){
    if(modal==9 && opened)return true;
    if(!ready || (!opened && screens_current()!=SCREEN_SPINNER))return false;
    if(k!=EPASS_LV_KEY_HOME && k!=LV_KEY_ESC && k!=LV_KEY_ENTER && k!=LV_KEY_RIGHT && k!=LV_KEY_LEFT)return false;
    if(!opened && k==LV_KEY_ENTER)return false;
    gm_event();
    unsigned next=(key_tail+1U)&7U;
    if(next!=key_head){key_queue[key_tail]=k;key_tail=next;}
    return true;
}
bool gm_wants_home(void){if(!ready)return false;return_home=1;return true;}
static void battery(void){
    static unsigned strikes;
    bsp_battery_info_t b;
    if(!bsp_battery_read(&b)||!b.present){strikes=0;return;}
    if(b.capacity_reliable || !S->meter_theme)S->bars=cap((b.percent+9)/10,0,10);
    S->charging=b.charging;S->meter_theme=1;
    if((g.mode&1) && b.capacity_reliable && !b.charging && b.percent<=2){
        if(++strikes>=6 && !usb_service_is_transfer_active())app_leave(0,EXITCODE_SHUTDOWN);
    }else strikes=0;
}
static volatile unsigned remote_page;
void gm_remote_page(unsigned page){remote_page=page;}
void gm_before_app(void){
    remote_page=0;
    if(opened){restore=1;drop();}
}
void gm_pump(void){
    if(!ready)return;
    U now=clockms();
    unsigned requested=remote_page;
    if(requested && screens_current()==SCREEN_SPINNER){
        remote_page=return_home=0;
        if(requested==1)drop();
        else if(requested==2)menu();
        else if(requested==3){menu();if(opened)list_apps();}
        else if(requested==4)view(6,0);
        else if(requested==5)view(2,1);
    }
    if(return_home && screens_current()==SCREEN_SPINNER){return_home=0;menu();}
    if(opened && modal==9){key_head=key_tail;lx_capture(now,bsp_lradc_read_raw());}
    if(key_head!=key_tail){
        unsigned k=key_queue[key_head];key_head=(key_head+1U)&7U;
        select_key(k);
        if(!opened)key_head=key_tail;
    }
    int refresh=now-bat_at>=1500 || !bat_at;
    if(refresh){bat_at=now;battery();}
    gm_govern(force||closing||S->active||exposed!=goal||screens_current()!=SCREEN_SPINNER||g_prts.state!=PRTS_STATE_IDLE);
    if(!opened){force=0;return;}
    if(!modal && g.scene==1 && (force||g.total!=(unsigned)g_prts.operator_count||g.current!=(unsigned)g_prts.operator_index))catalog();
    if(modal){
        if(refresh&&!force)gm_battery();
        if(force){
            const char *titles[]={"","重启系统","关闭电源","格式化存储卡","进入恢复模式","操作未完成","恢复模式","启动 Linux"};
            if(modal>=7)gm_lx_panel(modal,lx_board,yes,lx_n,lx_wait,lx_hint);
            else gm_dialog(titles[modal],modal==6?"按住操作键开机":modal==3?"将清空存储卡，请先备份":modal==5?"请检查介质和传输状态":"请选择是否继续",(modal==5||modal==6)?-1:(int)yes);
            gm_damage(0,0,GM_DRAWER,640);
        }
    }else{
        render(force);
        if(force||refresh||y0<28)gm_battery();
    }
    H *scan=(H*)ui_host_get_scanout_fb();
    monitor(now,!x0&&!y0&&y1==640,scan);
    copy_damage(scan);force=0;
    /* Crop the left part of each RGB565 row as the drawer travels.
     * Only aligned, in-range addresses are ever sent to DEBE. */
    int width=current_width(),to=closing?0:width;
    U next_route=1+g.scene+16*S->app_page+64*S->page+128*!!modal;
    int changed=route&&route!=next_route&&!closing;
    route=next_route;
    if(goal!=to||plane_w!=width||changed){
        /* Keep the monitor stationary when switching pages. */
        start_width=changed?width:cap(exposed,0,width);
        goal=to;move_t=now;
    }
    int visible=to;
    U duration=closing?152:224;
    if(!ECO&&now-move_t<duration){
        int t=(now-move_t)*1024/duration;
        int z=((t*t>>10)*(3072-2*t))>>10;
        visible=(start_width+(goal-start_width)*z/1024)&~1;
    }
    /* One global hardware blend, no extra frame copies or CPU video loop. */
    int opacity=(S->theme&2)?212:206;
    if(visible!=exposed||plane_w!=width||opacity!=alpha){
        if(visible){
            bsp_disp_layer_config(DRM_WARPPER_LAYER_UI,2,DISP_FMT_RGB565,DISP_SAFE_OFFSET_X,0,
                                  visible,640,720,scan+width-visible,opacity,true);
            bsp_disp_layer_enable(DRM_WARPPER_LAYER_UI,true);
            bsp_disp_commit();
        }
        exposed=visible;plane_w=width;alpha=opacity;
    }
    if(closing&&!visible)drop();
}
bool gm_covered(void){return false;}
bool gm_animating(void){return opened&&(closing||exposed!=goal||S->active);}
