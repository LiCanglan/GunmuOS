/* a2.1_d8b0d53 only. The extension calls the linked LVGL, DRM and libc entry points. */
typedef unsigned int U;
typedef unsigned char B;
typedef signed char I8;
typedef unsigned short H;
#define AT(x) (*(volatile U *)(x))
#define FN(addr) ((U(*)(U,...))(addr))
#define CALL(addr,...) FN(addr)(__VA_ARGS__)
#define SEC(n) __attribute__((section(".bank" #n),noinline))
#define O(k) AT(0x298e84+(k)*4)
#define CFG 0x250410
#define SCENE AT(0x24b5d0)
#define ECO ((AT(CFG+28)>>16)==0xec00)
#define METER_X 257
#define GRP AT(0x298e80)
#define G 0x298f5c
#define P 0x25edc0
#define REG 0x24a6e0
#define HEAVY 0x24a704
#define FONT_BASE 0x13d000
#define END_FONT 0x226000
#define CONFIG "/root/display.bin"
#define THEME_FILE "/root/theme.bin"
#define THEME_TAG 0x314d4854u  // THM1, high byte 1..4: bit 0 of index is accent, bit 1 light
void load_theme(void);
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
    U grade;
    Frame ring[4];
    B ytab[768],uv[512];
    short edge[1024];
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
    U ram;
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

B *glyph_bitmap(U i);
int try_surface(U d,U layer,U *b);
void prime_video(U *item);
#define S ((State *)0x299c00)
_Static_assert(sizeof(State)<0x3400,"BSS size");
static inline void loc(U obj,int x,int y,int w,int h) {CALL(0x368a0,obj,x,y);CALL(0x36aa0,obj,w,h);}
static inline U clockms(void){return ((U(*)(void))0x66ddc)();}
static inline U color(U hex){return CALL(0x583d4,hex);}
static inline void bg(U obj,U rgb,U state){CALL(0x3dc9c,obj,color(rgb),state);}
static inline void ink(U obj,U rgb,U state){CALL(0x3e170,obj,color(rgb),state);}
static inline void settext(U obj,const char *text){CALL(0x78064,obj,text);}
static inline void coord(int y){CALL(0x15940,AT(0x25eca4),2,0,y);}
static inline int cap(int v,int low,int hi){return v<low?low:v>hi?hi:v;}
