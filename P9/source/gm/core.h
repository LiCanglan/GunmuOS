#pragma once
#include <string.h>
#include <stdlib.h>
#include <stdint.h>
typedef unsigned int U;
typedef unsigned char B;
typedef signed char I8;
typedef unsigned short H;
#define SEC(n)
#define ECO (gm_eco!=0)
#define ONE 4096
#define GM_DRAWER 288
#define GM_ADJUST 200
H *gm_gallery_frame(int present, int loaded, const char *count);
void gm_gallery_from_menu(void);
void gm_glass_open(void);
void gm_frost_sample(const B *,const B *,U,U);

void sync_meter(void);
void select_colors(void);
typedef union {U word;struct {I8 sharp,level,temp;B magic;};} Tune;
typedef struct { U drm[7];U owner; } Frame;
typedef struct {U id,period,due;} Tick;
typedef struct {
    B *font;
    U terminal;
    volatile Tune set;
    Tune saved;
    U keybutton,box,tip,rows[5],value[3],fill[3],message;
    U page,edit,focus;
    U themed,rail,active,line,screen,start,oldy,target,y,n;
    U mist[16][10]; // UI-owned, frozen at drawer entry
    volatile U disabled;
    U next_frame;
    int bars,charging;
    U meter[7],pixels[88*15];

    H *fb,*thumbs;
    U desc[7],view[9],ids[3],crc,last,token,sub,option,mode;
    H *slide;
    int direction;
    U auth_start;
    U fg,bg_color;
    H blends[8];
    U last_count;
    U dirty,first_slide;
    H *other_thumbs;
    U other_ids[3];
    U app_focus,app_page,app_ix,app_parent,app_count;
    struct AppEntry *apps;
    U app_error;
    H *app_icons;
    volatile U video_ready,first_wait;
    int scroll_px;
    U glyph_lock[16];
    volatile U pending;
    int phase,from,current,to,reverse; // panel tween, Q8 for brightness and switches
    Tick ticks[16];
    U ram,swap_br;
    volatile U tick_seq;
    U tick_count,waiting;
    volatile U retry_size,init_failed;
    int row_offset[3];
    U color_key,theme,stored_theme,picker;

    U pairs[64];
    U light_key;
    int cursor,origin,shift[11];
    U meter_theme;
    /* Remaining space in the original BSS. Slot 0 is a miss. */
    const U *palette;
    U brush[26], ramps[10][64], hand;
    H keys[10];
    B by_role[26*26];
} State;
typedef struct AppEntry {
    char title[96],note[80];
    U folder,icon;
} AppEntry;
#define APP_MAX 64
#define ICON_W 44
#define ICON_COUNT 8


typedef struct {char title[256],note[260],icon[144],name[28],code[48];int intro,overlay;} Card;
typedef struct {U scene,pos,edit,page,choice,mode,total,current,values[4],sd; Card cards[3];} GmView;
extern GmView g;
extern State gm_state;
extern volatile unsigned gm_eco,gm_frames;
#define S (&gm_state)
extern B gm_art[];
static inline int cap(int v,int low,int hi){return v<low?low:v>hi?hi:v;}
U clockms(void);
B *gm_icon(char *file,int *w,int *h);
void gm_icon_free(void*);
void gm_damage(int x,int y,int w,int h);
void gm_battery(void);
enum {MON_CPU,MON_RAM,MON_MHZ,MON_FPS,MON_COUNT};
void gm_metrics(const int values[MON_COUNT],U changed,int full,H *scan);
void render(U force);
void authorization(U count);
void scan_boot(int progress);
int init_panel(void);
void gm_dialog(const char *title,const char *sub,int yes);
