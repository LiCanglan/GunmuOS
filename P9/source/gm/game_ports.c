#include "epass_game.h"
#include "bsp_lradc.h"
#include "bsp_disp.h"
#include "config.h"
#include "vfs_storage.h"
#include "FreeRTOS.h"
#include "task.h"
#include <string.h>
extern uint32_t *ui_host_get_scanout_fb(void);
extern int gm_game_2048(void),gm_snake(void),gm_tetris(void),gm_flappy_bird(void);
static struct {
    unsigned raw,held,press,repeat,wait,period;
    bool released;
    uint64_t next,time,started;
} pad;
static uint16_t *back;
int gm_game_run(int id){
    static int (*const fn[])(void)={gm_game_2048,gm_snake,gm_tetris,gm_flappy_bird};
    if((unsigned)id>=4)return -1;
    int rc=fn[id]();
    bsp_disp_layer_enable(DRM_WARPPER_LAYER_UI,false);bsp_disp_commit();
    return rc;
}
bool game_platform_init(game_platform_t *platform){
    (void)platform;
    memset(&pad,0,sizeof(pad));pad.wait=350;pad.period=110;
    back=(uint16_t *)ui_host_get_scanout_fb();
    if(!back)return false;
    memset(back,0,360*640*4);
    bsp_disp_layer_config(DRM_WARPPER_LAYER_UI,2,DISP_FMT_RGB565,DISP_SAFE_OFFSET_X,0,360,640,720,back,255,false);
    bsp_disp_layer_enable(DRM_WARPPER_LAYER_UI,true);
    bsp_disp_commit();return true;
}
bool game_platform_acquire_frame(game_platform_t *p,game_framebuffer_t *fb){
    *fb=(game_framebuffer_t){(uint32_t *)(back+360*640),360,640,720,GAME_PIXEL_FORMAT_RGB565};return true;
}
bool game_platform_present(game_platform_t *p){
    (void)bsp_disp_wait_vsync(22);memcpy(back,back+360*640,360*640*2);return true;
}
void game_platform_destroy(game_platform_t *p){
    for(unsigned i=0;i<70 && bsp_lradc_poll_key(vfs_get_syscfg()->board_rev)!=EPASS_KEY_NONE;i++)vTaskDelay(15);
    memset(back,0,360*640*4);
}
int game_platform_width(const game_platform_t *p){return 360;}
int game_platform_height(const game_platform_t *p){return 640;}
void game_platform_idle(game_platform_t *p,uint32_t ms){vTaskDelay(ms?ms:1);}
void game_run(game_platform_t *p,game_tick_fn tick,void *userdata){
    while(tick(userdata))vTaskDelay(1);
}
void game_input_set_repeat(game_platform_t *p,uint32_t delay,uint32_t interval){pad.wait=delay;pad.period=interval;}
void game_input_update(game_platform_t *p){
    unsigned raw=bsp_lradc_poll_key(vfs_get_syscfg()->board_rev);
    uint64_t now=game_monotonic_ms();pad.press=pad.repeat=0;
    if(!pad.released){pad.released=raw==EPASS_KEY_NONE;return;}
    if(raw!=pad.raw){pad.time=now;pad.raw=raw;return;}
    if(now-pad.time<10)return;
    unsigned v=raw>=EPASS_KEY_1&&raw<=EPASS_KEY_4?1u<<(raw-EPASS_KEY_1):0;
    if(v!=pad.held){pad.press=pad.held=v;pad.next=now+pad.wait;}
    if(v&&now>=pad.next){pad.repeat=v;pad.next=now+pad.period;}
}
bool game_key_down(const game_platform_t *p,game_key_t k){return (pad.held>>k)&1;}
bool game_key_pressed(const game_platform_t *p,game_key_t k){return (pad.press>>k)&1;}
bool game_key_repeated(const game_platform_t *p,game_key_t k){return (pad.repeat>>k)&1;}
