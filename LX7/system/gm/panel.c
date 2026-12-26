/* EPASS ARM926 front panel. All surfaces are assembled from masks and
   live LVGL state. Only the current screen owns pixels, including in Eco. */
#include "core.h"
#include "art.h"
/* Index by role only at paint boundaries. Never filter the RGB565
   framebuffer, video plane, bitmaps or the hardware battery overlay. */
enum {BG,CELL,EDGE,SOFT,ACCENT,INK,PAPER,DARK,OFF,TRACK,SHADE,SURFACE,
      COLD,GRID,FACE,RIM,FAINT,SCRIM,LINE,SOFTINK,TINT,KEY,FRAME,TEXT,ALERT,LABEL,ROLES};
_Static_assert(ROLES==26,"palette size");
/* LABEL is the foreground accent on light surfaces. It must stay legible
   even when bright yellow is used for controls and registration marks. */
static const U colors[4][ROLES]={
    {0x16191e,0x1f2229,0x434952,0xc0c7d0,0xffeb57,0x1a202a,0xf6f4ea,
     0x47402a,0x69737d,0xcacac1,0x303740,0x10141a,0x13171d,0x22272f,
     0xe9e7dc,0xd6d5c9,0x333436,0x090c11,0x899197,0x51575e,0xd8dbd7,0x272c32,0x3a3b3d,0xf5f6f7,0xff9287,0xffed80},
    {0x101c27,0x182938,0x385365,0xb8ceda,0x6adff2,0x112432,0xe3f3f9,
     0x12647a,0x597788,0xb3cbd9,0x284051,0x091822,0x0b1723,0x122a39,
     0xd4e9f1,0xbcd4e5,0x263c50,0x080e16,0x89aaba,0x405d70,0xbad2df,0x192f41,0x30475b,0xf4fbff,0xff978d,0x8deafb},
    {0xe4e6e5,0xf1f2ee,0xb5bfc2,0x41505b,0xffe642,0xfffef7,0x26313c,
     0xffec6c,0x9eacb7,0x52616a,0xcdd6d6,0xf7f8f5,0xeff0ea,0xdde1dc,
     0x35444b,0x485860,0xeaece7,0xbcc2bf,0x667681,0xc5d2d1,0x435058,0xe0e5df,0xd4dad4,0x172633,0xab3936,0x404334},
    {0xdce8ef,0xedf2f6,0xa9bfcd,0x3c5669,0x007993,0xf4fbff,0x183345,
     0x78e4ef,0x94afc1,0x506d82,0xc4d6e0,0xf2f8fc,0xe8f1f7,0xd8e6f0,
     0x204761,0x335c75,0xe2edf5,0xb7cbd9,0x44687e,0xb6d2e3,0x335770,0xd6e6f1,0xc9dce8,0x172633,0xa83839,0x00627a}
};
static inline U tone(U c){
    return c<ROLES ? S->palette[c] : c;
}
#define W 360
#define HGT 640
#define TH (78*74)
#define ATX(x,y) (S->fb+(y)*W+(x))
#define CFGI(i) g.values[i]
#define CURRENT g.current
#define TOTAL g.total
State gm_state;
GmView g;
B *glyph_bitmap(U i){return i<29550?S->font+i*64:NULL;}
int index_of(U cp){
    if(cp>=0x3400 && cp<0x4dc0)return cp-0x3400;
    if(cp>=0x4e00 && cp<0xa000)return cp-0x4e00+6592;
    if(cp>=0x20 && cp<0x100)return cp-0x20+27584;
    if(cp>=0x3000&&cp<0x3100)return cp-0x3000+27808;
    if(cp>=0xff00&&cp<0xfff0)return cp-0xff00+28064;
    if(cp>=0x2000&&cp<0x2300)return cp-0x2000+28304;
    static const unsigned short more[]={257,275,283,299,324,328,333,363,462,464,466,468,470,472,474,476,593,609,711,713,714,715,729,913,914,915,916,917,918,919,920,921,922,923,924,925,926,927,928,929,931,932,933,934,935,936,937,945,946,947,948,949,950,951,952,953,954,955,956,957,958,959,960,961,963,964,965,966,967,968,969,1025,1040,1041,1042,1043,1044,1045,1046,1047,1048,1049,1050,1051,1052,1053,1054,1055,1056,1057,1058,1059,1060,1061,1062,1063,1064,1065,1066,1067,1068,1069,1070,1071,1072,1073,1074,1075,1076,1077,1078,1079,1080,1081,1082,1083,1084,1085,1086,1087,1088,1089,1090,1091,1092,1093,1094,1095,1096,1097,1098,1099,1100,1101,1102,1103,1105,8978,9312,9313,9314,9315,9316,9317,9318,9319,9320,9321,9332,9333,9334,9335,9336,9337,9338,9339,9340,9341,9342,9343,9344,9345,9346,9347,9348,9349,9350,9351,9352,9353,9354,9355,9356,9357,9358,9359,9360,9361,9362,9363,9364,9365,9366,9367,9368,9369,9370,9371,9472,9473,9474,9475,9476,9477,9478,9479,9480,9481,9482,9483,9484,9485,9486,9487,9488,9489,9490,9491,9492,9493,9494,9495,9496,9497,9498,9499,9500,9501,9502,9503,9504,9505,9506,9507,9508,9509,9510,9511,9512,9513,9514,9515,9516,9517,9518,9519,9520,9521,9522,9523,9524,9525,9526,9527,9528,9529,9530,9531,9532,9533,9534,9535,9536,9537,9538,9539,9540,9541,9542,9543,9544,9545,9546,9547,9552,9553,9554,9555,9556,9557,9558,9559,9560,9561,9562,9563,9564,9565,9566,9567,9568,9569,9570,9571,9572,9573,9574,9575,9576,9577,9578,9579,9580,9581,9582,9583,9584,9585,9586,9587,9601,9602,9603,9604,9605,9606,9607,9608,9609,9610,9611,9612,9613,9614,9615,9619,9620,9621,9632,9633,9650,9651,9654,9655,9660,9661,9670,9671,9675,9678,9679,9698,9699,9700,9701,9733,9734,9737,9792,9794,9825,9829,9889,10003,10004,12549,12550,12551,12552,12553,12554,12555,12556,12557,12558,12559,12560,12561,12562,12563,12564,12565,12566,12567,12568,12569,12570,12571,12572,12573,12574,12575,12576,12577,12578,12579,12580,12581,12582,12583,12584,12585,12832,12833,12834,12835,12836,12837,12838,12839,12840,12841,12849,12963,13198,13199,13212,13213,13214,13217,13252,13262,13265,13266,13269,63788,63865,63893,63975,63985,64012,64013,64014,64015,64017,64019,64020,64024,64031,64032,64033,64035,64036,64039,64040,64041,65072,65073,65075,65076,65077,65078,65079,65080,65081,65082,65083,65084,65085,65086,65087,65088,65089,65090,65091,65092,65097,65098,65099,65100,65101,65102,65103,65104,65105,65106,65108,65109,65110,65111,65113,65114,65115,65116,65117,65118,65119,65120,65121,65122,65123,65124,65125,65126,65128,65129,65130,65131};
    unsigned l=0,r=sizeof(more)/sizeof(more[0]);
    while(l<r){
        unsigned m=(l+r)/2;
        if(more[m]==cp)return 29072+m;
        if(more[m]<cp) l=m+1;else r=m;
    }
    return -1;
}
typedef struct {U off;H w,h;} Mask;
static inline Mask mask(U id){return ((Mask*)(S->font+ART_BASE))[id];}
static inline U rgb(U c){return ((c>>8)&0xf800)|((c>>5)&0x7e0)|((c>>3)&31);}
/* Switch only at startup, preview, confirm or cancellation. No ADC,
   decoder, timer or frame callback needs to select a theme. */
SEC(2) void select_colors(void){
    const U *p=colors[S->theme];
    if(S->palette==p)return;
    S->palette=p;
    for(int j=0;j<ROLES;j++){
        U c=rgb(p[j]);
        S->brush[j]=c|(c<<16);
    }
    memset(S->by_role,0,sizeof(S->by_role));
    S->hand=0;
    S->fg=~0U;
}
/* ARM926 has no unaligned word stores. Peel one halfword at odd
 * columns and issue complete groups of 16 pixels with STMIA. */
SEC(5) __attribute__((naked)) static void span_fill(H *dst,U width,U rows,U pair){
    __asm__ volatile(".syntax unified\n"
        "push {r4-r11,lr}\n"
        "mov r4,r3\nmov r5,r3\nmov r6,r3\nmov r7,r3\n"
        "mov r8,r3\nmov r9,r3\nmov r10,r3\n"
        "mov r11,#720\nsub r11,r11,r1,lsl #1\n"
        "1: mov ip,r1\ntst r0,#2\nstrhne r3,[r0],#2\nsubne ip,ip,#1\n"
        "subs ip,ip,#16\nblo 3f\n"
        "2: stmia r0!,{r3-r10}\nsubs ip,ip,#16\nbhs 2b\n"
        "3: tst ip,#8\nstmiane r0!,{r3-r6}\ntst ip,#4\nstmiane r0!,{r3-r4}\n"
        "tst ip,#2\nstrne r3,[r0],#4\ntst ip,#1\nstrhne r3,[r0],#2\n"
        "add r0,r0,r11\nsubs r2,r2,#1\nbne 1b\npop {r4-r11,pc}\n");
}
/* Each byte is a byte offset in a table of two RGB565 pixels.
 * Remaining single pixels use the low half only. Never read past a row. */
SEC(5) __attribute__((naked)) static void span_mask(H *dst,const B *src,const U *lut,U wh){
    __asm__ volatile(".syntax unified\n"
        "push {r4-r9,lr}\n"
        "mov r9,r3,lsr #16\nmov r3,r3,lsl #16\nmov r3,r3,lsr #16\n"
        "mov r8,#720\nsub r8,r8,r3,lsl #1\n"
        "tst r0,#2\nbne 5f\n"
        "1: subs ip,r3,#8\nblo 3f\n"
        "2: ldrb r4,[r1]\nldrb r5,[r1,#1]\nldrb r6,[r1,#2]\nldrb r7,[r1,#3]\n"
        "ldr r4,[r2,r4]\nldr r5,[r2,r5]\nldr r6,[r2,r6]\nldr r7,[r2,r7]\n"
        "add r1,r1,#4\nstmia r0!,{r4-r7}\nsubs ip,ip,#8\nbhs 2b\n"
        "3: tst ip,#4\nldrbne r4,[r1],#1\nldrbne r5,[r1],#1\n"
        "ldrne r4,[r2,r4]\nldrne r5,[r2,r5]\nstmiane r0!,{r4,r5}\n"
        "tst ip,#2\nldrbne r4,[r1],#1\nldrne r4,[r2,r4]\nstrne r4,[r0],#4\n"
        "tst ip,#1\nldrbne r4,[r1],#1\nldrne r4,[r2,r4]\nstrhne r4,[r0],#2\n"
        "add r0,r0,r8\nsubs r9,r9,#1\nbne 1b\npop {r4-r9,pc}\n"
        "5: mov ip,r3\n"
        "ldrb r4,[r1],#1\nldr r4,[r2,r4]\nstrh r4,[r0],#2\n"
        "subs ip,ip,#1\nbeq 8f\n"
        "mov r4,r4,lsr #16\nsubs ip,ip,#2\nblo 7f\n"
        "6: ldrb r5,[r1],#1\nldr r5,[r2,r5]\norr r4,r4,r5,lsl #16\n"
        "str r4,[r0],#4\nmov r4,r5,lsr #16\nsubs ip,ip,#2\nbhs 6b\n"
        "7: tst ip,#1\nstrhne r4,[r0],#2\n"
        "8: add r0,r0,r8\nsubs r9,r9,#1\nbne 5b\npop {r4-r9,pc}\n");
}
SEC(5) static void box(int x,int y,int w,int h,U col){
    if(w<=0||h<=0||x<0||y<0||(unsigned)x+w>W||(unsigned)y+h>HGT)return;
    U c;
    if(col<ROLES)c=S->brush[col];
    else {c=rgb(col);c|=c<<16;}
    H *p=ATX(x,y);
    if(h==1&&w<8){while(w--)*p++=c;return;}
    // A one-pixel vertical edge needs just one halfword store per row.
    if(w==1){for(int i=0;i<h;i++)p[i*W]=c;return;}
    span_fill(p,w,h,c);
}
/* Bounded cache shared by all masks. Continuous tween colors use a
   separate scratch ramp, so they cannot evict static label colors. */
SEC(12) static U *ramp(U col,U back){
    U *pairs;
    if(col<ROLES&&back<ROLES){
        U key=col*ROLES+back;
        U i=S->by_role[key];
        if(i)return S->ramps[i-1];
        i=S->hand;
        S->hand=i==9?0:i+1;
        U old=S->keys[i];
        if(S->by_role[old]==i+1)S->by_role[old]=0;
        S->keys[i]=key;
        S->by_role[key]=i+1;
        pairs=S->ramps[i];
        col=S->palette[col];back=S->palette[back];
    }else{
        pairs=S->pairs;
        if(col==S->fg&&back==S->bg_color)return pairs;
        S->fg=col;S->bg_color=back;
        col=tone(col);back=tone(back);
    }
    H *lut=S->blends;
    for(int i=0;i<8;i++){
        U a=i+(i>=4);
        U rb=((col&0xff00ff)*a+(back&0xff00ff)*(8-a))>>3;
        U g=((col&0xff00)*a+(back&0xff00)*(8-a))>>3;
        lut[i]=rgb((rb&0xff00ff)|(g&0xff00));
    }
    for(U hi=0;hi<8;hi++){
        U top=(U)lut[hi]<<16;
        U *out=pairs+hi*8;
        for(U lo=0;lo<8;lo++)out[lo]=top|lut[lo];
    }
    return pairs;
}
static U blend(U a,U b,int q);
#include "frost.h"
/* x < 0 anchors the right edge; x >= W denotes the midpoint + W. */
SEC(5) static void put(U id,int x,int y,U col,U back){
    Mask m=mask(id);
    int w=m.w,h=m.h;
    if(x<0)x=-x-w;
    if(x>=W)x-=W+w/2;
    y-=h/2;
    if(x<0||x+w>W||y<0||y+h>HGT)return;
    B *q=S->font+ART_BASE+m.off;
    H *p=ATX(x,y);
    if(back==GLASS)glass_mask(p,q,w,h,col);
    else if(w&&h)span_mask(p,q,ramp(col,back),w+(h<<16));
}
SEC(5) static void arrow(int x,int y,int side,U c){
    for(int i=-5;i<=5;i++)box(x+side*(5-(i<0?-i:i)),y+i,2,2,c);
}
/* Motion is exact at both ends. The cubic starts promptly at key-down
   and eases to rest. Keep all intermediate products inside 32 bits. */
SEC(1) static int ease(U time,U duration){
    if(time>=duration)return ONE;
    int p=(time*ONE+duration/2)/duration;
    return p+((((p*(ONE-p)+2048)>>12)*p+2048)>>12);
}
SEC(1) static U blend(U a,U b,int q){
    a=S->palette[a];b=S->palette[b];
    U t=(q+8)>>4;
    U rb=((a&0xff00ff)*(256-t)+(b&0xff00ff)*t)>>8;
    U g=((a&0xff00)*(256-t)+(b&0xff00)*t)>>8;
    return (rb&0xff00ff)|(g&0xff00);
}
/* Foil and diagonal indexing marks. Off the text masks and the meter. */
SEC(5) static void marks(int x,int y,int n,U c){
    for(int i=0;i<6;i++)
        for(int j=0;j<n;j++)box(x+(5-i)/2+6*j,y+i,3,1,c);
}
static void backdrop(int width){
    box(0,0,width,HGT,BG);
    box(width-1,0,1,HGT,EDGE);
    box(width-1,0,1,64,ACCENT);
    box(46,0,width-47,1,EDGE);
    box(0,0,46,HGT,SURFACE);
    box(45,0,1,HGT,EDGE);
    /* Read-only telemetry strip. The physical keys are handled separately. */
    put(A_LOGO,0,608,SOFT,SURFACE);
    box(10,576,24,1,EDGE);
}
SEC(5) static void head(U scene,U code){
    int w=drawer_width();
    if(w==GM_ADJUST){
        put(A_TITLE+scene,55,41,TEXT,BG);
        put(A_ID+3,-188,42,SOFT,BG);
    }else{
        put(A_TITLE+scene,61,25,TEXT,BG);
        put(A_SUB+scene,62,47,LABEL,BG);
        if(code<3)put(A_ID+code,14-w,46,SOFT,BG);
    }
    box(56,64,w-67,1,EDGE);
    box(56,63,38,2,ACCENT);
}
SEC(6) static char *number(char *p,int n,int digits){
    if(n>=10||digits>1)p=number(p,n/10,digits-1);
    *p++='0'+n%10;*p=0;return p;
}
/* The width pass and both paint paths use identical glyph advances.
 * A negative x must never reach put(), where it means right alignment. */
enum { NORMAL_RUN, TITLE_RUN, MEASURE_RUN };
static int text_run(const char *s,int x,int y,int left,int right,U ink,U bg,int large,int mode){
    const B *a=(const B*)s;
    if(right>W)right=W;
    while((mode==MEASURE_RUN||x<right)&&*a&&*a!='\n'&&*a!='\r'){
        U c=*a++;
        if(c>=128){
            if(c<0xc2||c>0xf4)continue;
            int n=c<0xe0?1:c<0xf0?2:3;
            U min=n==1?128:n==2?2048:65536;
            c&=63>>n;
            while(n&&(*a&192)==128){c=(c<<6)|(*a++&63);n--;}
            if(n||c<min||c>0x10ffff||(c>=0xd800&&c<=0xdfff))continue;
        }
        if(c<32)continue;
        int k=c>=127?index_of(c):-1;
        if(c>=127&&k<0)c='?';
        U id=(large?A_LATIN:A_ASCII)+(c<127?c-32:0);
        int w=c<127?mask(id).w:(large?18:16);
        int end=x+w;
        if(mode==MEASURE_RUN||end<=left){x=end;continue;}
        if(mode==NORMAL_RUN&&end>right)break;
        if(c<127){
            if(x>=left&&end<=right)put(id,x,y,ink,bg);
            else{
                /* Only the focused, opaque card can have partial glyphs. */
                Mask m=mask(id);
                const B *q=S->font+ART_BASE+m.off;
                U *lut=ramp(ink,bg);
                for(int j=0;j<m.h;j++,q+=(w+1)/2)
                    for(int i=x<left?left-x:0;i<w&&x+i<right;i++)
                        *ATX((x+i),y-m.h/2+j)=(H)lut[(q[i>>1]>>(2+3*(i&1)))&7];
            }
        }else{
            /* 16x16, four coverage levels. Read the backdrop on glass. */
            const B *q=glyph_bitmap(k);
            int l=x+!!large,lo=l<left?left-l:0,hi=cap(right-l,0,16);
            U fg=rgb(tone(ink)),packed=(fg|(fg<<16))&0x07e0f81f;
            U *lut=bg==GLASS?NULL:ramp(ink,bg);
            for(int j=0;j<16;j++,q+=4){
                for(int i=lo;i<hi;i++){
                    U v=(q[i>>2]>>(2*(i&3)))&3;
                    if(!v)continue;
                    H *p=ATX((l+i),y-8+j);
                    if(v==3){*p=fg;continue;}
                    U alpha=v==1?3:5;
                    if(lut){*p=(H)lut[v==1?3:4];continue;}
                    U d=*p;
                    d=(d|(d<<16))&0x07e0f81f;
                    d=((d*(8-alpha)+packed*alpha)>>3)&0x07e0f81f;
                    *p=(H)(d|(d>>16));
                }
            }
        }
        x=end;
    }
    return x;
}
static int line(const char *s,int x,int y,int max,U ink,U bg,int large){
    return text_run(s,x,y,0,max,ink,bg,large,NORMAL_RUN);
}
/* The 45 px strip is separate from list focus and video sampling.
 * Fixed-width tabular digits avoid jitter as utilization changes. */
static void stat_number(int y,int value,int percent){
    char s[5]="--";
    if(value>=0)number(s,value,1);
    int width=0;
    for(char *p=s;*p;p++)width+=mask(A_LATIN+*p-32).w;
    int unit=percent && value>=0;
    int x=(46-width-(unit?8:0))/2;
    x=line(s,x,y,45,TEXT,SURFACE,1);
    if(unit)put(A_ASCII+'%'-32,x+1,y+2,TEXT,SURFACE);
    if(percent){
        int fill=value>0?(value*32+50)/100:0;
        box(7,y+18,32,4,EDGE);
        if(fill)box(7,y+18,fill,4,LABEL);
    }
}
void gm_metrics(const int values[MON_COUNT],U changed,int full,H *scan){
    static const int y[MON_COUNT]={118,278,165,438};
    if(full){
        marks(11,20,4,LABEL);
        line("SYS",12,44,45,TEXT,SURFACE,0);
        box(0,64,45,1,EDGE);
        line("CPU",12,93,45,LABEL,SURFACE,0);
        line("MHz",12,186,45,SOFT,SURFACE,0);
        box(8,218,29,1,EDGE);
        line("RAM",12,253,45,LABEL,SURFACE,0);
        stat_number(325,S->ram==32||S->ram==64?(int)S->ram:-1,0);
        line("MiB",12,346,45,SOFT,SURFACE,0);
        box(8,378,29,1,EDGE);
        line("FPS",12,413,45,LABEL,SURFACE,0);
    }
    for(U i=0;i<MON_COUNT;i++){
        if(!full && !(changed&(1u<<i)))continue;
        int top=y[i]-12,percent=i==MON_CPU||i==MON_RAM;
        int h=percent?34:24;
        if(!full)box(0,top,45,h,SURFACE);
        stat_number(y[i],values[i],percent);
        /* Do not expand an unrelated row or battery update to a full copy. */
        if(!full)for(int j=top;j<top+h;j++)
            memcpy(scan+j*W,ATX(0,j),46*sizeof(H));
    }
}
SEC(6) static void counter(U n,U total){
    char s[20],*a=number(s,n,2);
    *a++=' ';*a++='/';*a++=' ';
    a=number(a,total,2);
    line(s,274-(a-s)*7,46,276,SOFT,BG,0);
}
SEC(12) static void damage(int x,int y,int w,int h);
enum {FOCUS=2,LAMP,SWITCH,LOCATOR,ENTER};
SEC(13) static void locator(int x,int y,int h,int phase){
    int gap=((h-7)*(ONE-phase)+2048)>>12;
    if(gap)box(x,y,6,h,PAPER);
    box(x,y+(S->reverse?gap:0),6,h-gap,ACCENT);
    if(phase!=ONE)box(x,y+(S->reverse?gap:h-gap-2),6,2,INK);
}
static inline int cal_y(int i){return i<3?84+112*i:418+60*(i-3);}
enum {LEFT=58,ROW_W=220,ROW_END=LEFT+ROW_W,APP_H=100,APP_STEP=110};
static inline int app_y(int i){return 78+APP_STEP*i;}
SEC(13) static void locate(U scene,int pos,int arg,int phase){
    int x=LEFT,y,h;
    if(!scene){y=app_y(pos%5);h=APP_H;}
    else if(S->page){x=54;y=cal_y(pos);h=pos<3?100:54;}
    else{
        int n=pos==3?3:pos==5?5:4;
        x=66;y=308-n*22+arg*44;h=41;
    }
    locator(x,y,h,phase);
    damage(x,y,6,h);
}
SEC(9) static void app_list(int partial){
    int page=S->app_ix/5,total=S->app_count;
    if(!partial){head(S->app_page==1?7:8,4);counter(page+1,total?(total+4)/5:1);}
    for(int i=0;i<5;i++){
        int ix=5*page+i;
        if(ix>=total)break;
        AppEntry *a=S->apps+ix;
        int y=app_y(i),on=ix==S->app_ix;
        if(partial&&!on&&ix!=(S->token>>1))continue;
        if(partial)damage(LEFT,y,ROW_W,APP_H);
        U b=panel(LEFT,y,ROW_W,APP_H,on),c=on?INK:TEXT,accent=on?DARK:SOFT;
        if(on)box(LEFT,y,6,APP_H,ACCENT);
        if(a->icon>0&&a->icon<=ICON_COUNT&&S->app_icons){
            H *src=S->app_icons+(a->icon-1)*ICON_W*ICON_W;
            for(int j=0;j<ICON_W;j++)memcpy(ATX(70,y+9+j),src+j*ICON_W,ICON_W*2);
        }else{
            char num[6];number(num,ix+1,2);
            line(num,74,y+31,112,accent,b,1);
        }
        box(116,y+20,1,22,on?TRACK:EDGE);
        line(a->title,126,y+31,272,c,b,1);
        box(72,y+59,192,1,on?TRACK:EDGE);
        static const char *const messages[]={
            "", "启动失败，请重试", "请安装到内置盘", "请重新安装应用",
            "不支持此屏幕", "脚本超过 256 KB", "缺少 linux.gmx", "组件校验失败", "可用内存不足", "更新确认中，请稍后"
        };
        const char *detail=on && S->app_error ? messages[S->app_error<=9?S->app_error:1] : a->note;
        line(detail,72,y+78,269,on&&S->app_error?INK:accent,b,0);
    }
    if(partial)return;
    if(!total)line(S->app_page==1?"暂无可用应用":"没有匹配的文件",72,304,270,LABEL,BG,0);
}
SEC(10) static void segments(int level,U ink,U off){
    for(int i=0;i<9;i++){
        int q=cap(level-i*256,0,256)*11,w=q>>8,x=111+i*14;
        if(w)box(x,481,w,12,ink);
        if(w<11)box(x+w,481,11-w,12,off);
        if(q&255)box(x+w,481,1,12,blend(off,ink,(q&255)<<4));
    }
}
/* One physical step always moves by one row. The menu IDs and the key
 * handler still use the persisted order, including Apps before brightness. */
static inline int home_y(int i){return i<6?78+i*63:526+(i-6)*54;}
SEC(2) static void menu(int focus,U edit,int partial){
    if(!partial)head(0,0);
    for(int i=0;i<8;i++){
        int id=i==5?8:i;
        if(partial==2 ? id!=focus : partial&&(focus==(S->token>>1)||(id!=focus&&id!=(S->token>>1))))continue;
        int on=id==focus,y=home_y(i),h=i<6?57:47;
        int q=on&&S->active==FOCUS?S->phase:ONE;
        int d=((ONE-q)*7+2048)>>12;
        if(partial)damage(LEFT,y,ROW_W,h);
        U b=panel(LEFT,y,ROW_W,h,on);
        U ink=on?INK:TEXT,muted=on?DARK:SOFT;
        if(i==7)ink=on?(S->theme&2?0xffb5a9:0x9e3434):ALERT;
        if(on){
            int len=12+(((h-12)*q+2048)>>12);
            box(LEFT,y+(S->reverse?h-len:0),5,len,i==7?ALERT:ACCENT);
            box(LEFT,y+h-2,1+(((ROW_W-1)*q)>>12),2,i==7?ALERT:ACCENT);
        }
        if(i<6){
            put(A_ICON+i,72+d,y+28,ink,b);
            put(A_MENU+i,120+d,y+20,ink,b);
            put(A_EN+i,121+d,y+41,muted,b);
            if(on)arrow(255,y+28,1,ink);
            else marks(247,y+26,3,LINE);
        }else{
            put(A_ICON+i,78+d,y+23,ink,b);
            put(A_POWER+i-6,120+d,y+23,ink,b);
            if(on)arrow(255,y+23,1,ink);
        }
    }
    if(partial==2&&focus!=5)return;
    if(partial&&S->option==CFGI(0)&&focus!=5&&(S->token>>1)!=5)return;
    if(partial)damage(LEFT,462,ROW_W,51);
    int light=cap(CFGI(0),0,9);
    U selected=focus==5,fg=selected?INK:TEXT;
    int inset=selected&&S->active==FOCUS?(ONE-S->phase+256)>>9:0;
    if(inset)box(LEFT,462,ROW_W,51,CELL);
    U b=panel(LEFT+inset,462,ROW_W-inset,51,selected);
    put(A_LIGHT,72+inset/2,487,fg,b);
    if(selected)box(LEFT+inset,462,5,51,edit?INK:ACCENT);
    if(!selected&&S->theme==2)box(109,479,127,16,SOFT);
    segments(S->active==LAMP?S->current:light*256,edit?INK:selected?DARK:ACCENT,selected?TRACK:EDGE);
    char value[4]={'0'+light,'/','9',0};
    line(value,245,487,274,fg,b,0);
}
static inline int row_y(int i){return 76+i*48+(i>=8?24:0);}
SEC(10) static void toggle(int y,int on,U track,int level){
    U c=on?PAPER:INK;
    int pos=level*17,x=229+(pos>>8),a=(pos&255)<<4;
    box(227,y+14,35,16,track);
    if(!on && (S->theme==2) && level) c=PAPER;
    box(x,y+16,14,12,c);
    if(a){
        box(x,y+16,1,12,blend(c,track,a));
        box(x+14,y+16,1,12,blend(track,c,a));
    }
}
static void scheme_badge(int x,int y,int id,int chosen,U bg){
    U paint=colors[id|(S->theme&2)][ACCENT];
    box(x,y-9,18,18,chosen?TRACK:EDGE);
    box(x+3,y-6,12,12,paint);
    put(A_SCHEME+id,x+25,y,chosen?INK:TEXT,bg);
}
static void palette_choices(void){
    box(LEFT,220,ROW_W,1,EDGE);box(LEFT,220,54,2,ACCENT);
    put(A_SLOT+8,66,251,LABEL,BG);
    for(int i=0;i<2;i++){
        int on=i==(S->theme&1),y=275+i*60;
        U b=panel(LEFT,y,ROW_W,54,on);
        scheme_badge(78,y+27,i,on,b);
        if(on){box(LEFT,y,5,54,ACCENT);marks(242,y+24,3,INK);}
    }
}
SEC(7) static void settings(U focus,int edit,U choice,int partial){
    int update=partial==2;
    if(!partial)head(6,1);
    if(S->picker){palette_choices();return;}
    if(!(edit&&focus>=3&&focus<=5)){
        for(int i=0;i<11;i++){
            if(partial&&i!=focus&&i!=(S->token>>1))continue;
            int y=row_y(i),on=i==focus;
            if(partial)damage(LEFT,y,ROW_W,44);
            int d=on&&S->active==FOCUS?ONE-S->phase:0;
            int dx=(d*5+2048)>>12;
            U b=panel(LEFT,y,ROW_W,44,on),c=on?INK:TEXT;
            if(on){
                int gap=(d*36+2048)>>12;
                box(LEFT,y+(S->reverse?gap:0),5,44-gap,ACCENT);
            }
            put(i==9?A_LIGHT_MODE+on:(on?A_SLOT:A_REGULAR)+(i==10?9:i),70+dx,y+22,c,b);
            if(i==8){
                scheme_badge(189,y+22,S->theme&1,on,b);
                arrow(258,y+22,1,c);
            }else if(i<3||i==7||i==9){
                int yes=i==9?S->theme>>1:i==7?ECO:(g.mode>>i)&1;
                U a=yes?(on?DARK:ACCENT):(on?OFF:SOFT);
                put(A_TOGGLE+yes,-218,y+22,yes&&!on?LABEL:a,b);
                toggle(y,on,a,on&&S->active==SWITCH?S->current:yes*256);
            }else{
                if(i<6){
                    U v=CFGI(i==3?2:i==4?1:3);
                    put(A_OPT+(i==3?0:i==4?3:7)+cap(v,0,i==3?2:i==5?4:3),-246,y+22,c,b);
                }else if(i==6)put(A_TUNE,-263,y+23,on?DARK:SOFT,b);
                if(i!=6)arrow(258,y+23,i==10?-1:1,c);
            }
        }
        if(!partial)line("视频 15 FPS  /  亮度上限 4 档",60,469,281,SOFT,BG,0);
        return;
    }
    int n=focus==3?3:focus==5?5:4,y=308-n*22;
    if(!update){
        box(LEFT,y-50,ROW_W,n*44+62,EDGE);box(LEFT+1,y-49,ROW_W-2,n*44+60,BG);
        box(LEFT,y-50,64,3,ACCENT);marks(234,y-28,4,SOFT);
        put(A_SLOT+focus,70,y-25,LABEL,BG);
    }
    for(int j=0;j<n;j++){
        if(update&&j!=choice&&j!=S->option)continue;
        int yy=y+j*44;
        if(update)damage(66,yy,204,41);
        U b=panel(66,yy,204,41,choice==j);
        put(A_OPT+(focus==3?0:focus==4?3:7)+j,80,yy+21,j==choice?INK:TEXT,b);
        if(j==choice){box(66,yy,6,41,ACCENT);arrow(246,yy+21,1,INK);}
    }
}
SEC(8) static void calibration(int partial){
    if(!partial)head(3,3);
    Tune t={.word=S->set.word};
    for(int i=0;i<6;i++){
        int on=S->focus==i;
        if(partial&&!on&&i!=(S->token>>1))continue;
        int y=cal_y(i),h=i<3?100:54;
        U c=on?INK:TEXT,b=PAPER;
        if(partial&&S->edit&&(S->token&1)&&(S->token>>1)==i){
            box(131,y+10,58,36,b);box(61,y+56,128,19,b);
            damage(61,y+10,128,65);
        }else{
            if(partial)damage(54,y,138,h);
            b=panel(54,y,138,h,on);
            if(on)box(54,y,6,h,S->edit?INK:ACCENT);
            if(i==4){
                line("红蓝互换",64,y+16,135,c,b,0);
                put(A_TOGGLE+!!S->swap_br,-182,y+16,c,b);
                /* Explicit labels make the physical order verifiable
                 * even if the entire display is currently reversed. */
                static const U chips[3]={0xff2424,0x17d05c,0x2868ff};
                for(int j=0;j<3;j++){
                    int x=65+40*j;
                    box(x,y+32,18,12,chips[j]);
                    put(A_ASCII+"RGB"[j]-32,x+22,y+38,c,b);
                }
                continue;
            }
            if(i>=3){put(A_CAL+(i==5?4:3),W+124,y+27,c,b);continue;}
            put(A_CAL+i,66,y+28,c,b);
        }
        int v=((I8*)&t)[i],lim=i==0?5:i==1?10:6;
        int id=i==1?21+v:(i==2?32:0)+(v<0?lim-v:v);
        put(A_VAL+id,-183,y+28,c,b);
        for(int j=-lim;j<=lim;j++){
            int x=68+(56*(j+lim)+lim/2)/lim,h=j?3:6;
            box(x,y+65-h,1,2*h+1,LINE);
        }
        int p=68+(56*(v+lim)+lim/2)/lim;
        U a=on?DARK:ACCENT;
        box(p<124?p:124,y+64,(p<124?124-p:p-124)+1,3,a);
        if(!on && S->theme==2)box(p-4,y+57,9,17,SOFT);
        box(p-3,y+58,7,15,a);
    }
    if(partial){
        if(S->edit==(S->token&1)&&S->sub==1+S->message)return;
        box(54,600,138,40,BG);damage(54,600,138,40);
    }
    int msg=S->disabled?17:S->message==2?11:S->message==1?10:0;
    if(msg)put(A_HINT+msg,W+123,617,LABEL,BG);
}
/* A single page of cropped avatars. Cache only successful decodes and
   explicit fallbacks. stbi is already linked into the player. */
SEC(9) int thumbnail(U n,H *out){
    char *file=g.cards[n%3].icon;
    int w,h;
    B *raw=gm_icon(file,&w,&h);
    if(!raw)return 0;
    int side=w<h?w:h,step=(side<<12)/78;
    for(int j=0;j<74;j++){
        int y=(h-side)/2+((step*(j+2)+step/2)>>12);
        B *p=raw+4*(y*w+(w-side)/2);
        for(int i=0;i<78;i++){
            B *q=p+4*((i*step+step/2)>>12);
            int a=q[3];
            U c=(q[0]<<16)|(q[1]<<8)|q[2];
            if(a<255){
                int b=256-a;
                c=(((q[0]*a+54*b)>>8)<<16)|(((q[1]*a+68*b)>>8)<<8)|((q[2]*a+84*b)>>8);
            }
            *out++=rgb(c);
        }
    }
    gm_icon_free(raw);
    return 1;
}
SEC(9) static void avatar(int n,int y){
    int i=n%3;
    H *bank=S->thumbs;
    U *ids=S->ids;
    // Preserve the previous page on reversal. Allocate the second bank
    // only for a second page, with the original three-slot fallback.
    if(((n/3)&1)&&!ECO&&bank){
        if(!S->other_thumbs)S->other_thumbs=(H*)malloc(TH*6);
        if(S->other_thumbs){bank=S->other_thumbs;ids=S->other_ids;}
    }
    H *out=bank?bank+i*TH:0;
    if(bank&&ids[i]/2!=n+1){
        /* Touch destination pages before an optional virtual MTP transfer. */
        memset(out,0,TH*2);
        ids[i]=(n+1)*2+thumbnail(n,out);
    }
    if(!bank||!(ids[i]&1)){
        box(59,y,68,74,SHADE);
        put(A_FALL,64,y+36,SOFT,SHADE);
        return;
    }
    for(int j=0;j<74;j++)
        memcpy(ATX(59,y+j),out+78*j,(78-((j+2)/7))*2);
}
enum {CARD_X=LEFT,CARD_W=ROW_W,CARD_H=146,CARD_Y=78,CARD_DY=156};
enum { TITLE_LEFT=144, TITLE_RIGHT=273, TITLE_SPAN=TITLE_RIGHT-TITLE_LEFT };
static struct {U started,limit,offset;} scroll_title;
static void title_slice(const char *name,int cy,int offset){
    text_run(name,TITLE_LEFT-offset,cy,TITLE_LEFT,TITLE_RIGHT,INK,PAPER,1,TITLE_RUN);
}
static void title_tick(void){
    if(!scroll_title.limit||S->active||g.pos>=g.total||g.pos/3!=g.page)return;
    U elapsed=clockms()-scroll_title.started;
    U travel=scroll_title.limit*30u;
    if(elapsed<950u)return;
    U phase=(elapsed-950u)%(2*travel+1900u);
    U px=phase<travel?phase/30u:phase<travel+950u?scroll_title.limit:
         phase<2*travel+950u?(2*travel+950u-phase)/30u:0;
    if(px==scroll_title.offset)return;
    scroll_title.offset=px;
    int row=g.pos%3,cy=CARD_Y+row*CARD_DY+32;
    box(TITLE_LEFT,cy-12,TITLE_SPAN,24,PAPER);
    title_slice(g.cards[row].title,cy,px);
    gm_damage(TITLE_LEFT,cy-12,TITLE_SPAN,24);
}
SEC(11) static void card(int n,int y,int on){
    U b=panel(CARD_X,y,CARD_W,CARD_H,on),c=on?INK:TEXT;
    U accent=on?DARK:LABEL,muted=on?SOFTINK:SOFT;
    Card *p=&g.cards[n%3];char num[8];number(num,n+1,3);
    avatar(n,y+17);
    if(on){
        int width=text_run(p->title,0,0,0,0,INK,PAPER,1,MEASURE_RUN);
        scroll_title.limit=width>TITLE_SPAN?width-TITLE_SPAN:0;
        scroll_title.offset=0;
        scroll_title.started=clockms();
        title_slice(p->title,y+32,0);
    }else line(p->title,TITLE_LEFT,y+32,TITLE_RIGHT,c,b,1);
    int x=144;
    if(p->name[0]){
        x=line(p->name,x,y+58,218,accent,b,0);
        char *code=p->code;
        if(*code){
            if(code[0]=='A'&&code[1]=='R'&&code[9]==' '&&code[10]=='-')code+=12;
            line(code,x+20,y+58,272,accent,b,0);
            line("/",x+7,y+58,272,accent,b,0);
        }
    }else line("OPERATOR",x,y+58,264,accent,b,0);
    line(num,144,y+82,200,muted,b,0);
    if(CURRENT==n){
        box(207,y+82,2,5,accent);box(211,y+77,2,10,accent);box(215,y+80,2,7,accent);
        put(A_PLAY,225,y+82,accent,b);
    }
    box(70,y+105,196,1,on?TRACK:EDGE);
    if(p->note[0])line(p->note,70,y+124,265,muted,b,0);
    else put(A_DESC+!!p->intro+(p->overlay?2:0),70,y+124,muted,b);
}
SEC(11) static void roster(int focus,int page,int partial){
    scroll_title.limit=0;
    int count=cap(TOTAL,0,128);
    if(!partial){head(1,4);counter(page+1,count?(count+2)/3:1);}
    for(int j=0;j<3;j++){
        int n=page*3+j,y=CARD_Y+CARD_DY*j;
        if(partial){
            if(n>=count||(n!=focus&&n!=(S->token>>1)))continue;
            damage(CARD_X,y,CARD_W,CARD_H);
        }
        if(n>=count){
            box(CARD_X,y,CARD_W,CARD_H,SURFACE);
            marks(70,y+14,4,EDGE);
        }else card(n,y,n==focus);
    }
    if(partial){
        damage(46,75,12,546);
        if(focus!=count&&(S->token>>1)!=count)return;
        damage(CARD_X,554,CARD_W,64);
    }
    U b=panel(CARD_X,554,CARD_W,64,focus==count),c=focus==count?INK:TEXT;
    if(focus==count)box(CARD_X,554,5,64,ACCENT);
    put(A_HOME,74,586,c,b);
    line("HOME",202,586,240,focus==count?DARK:SOFT,b,0);
    arrow(250,586,-1,c);

}
SEC(12) static void damage(int x,int y,int w,int h){gm_damage(x,y,w,h);}
/* While the drawer owns the plane the 32-bit host allocation scans out
 * only its first RGB565 half. Pack the three cards into the unused tail.
 * No extra heap, no access to a hidden row in the visible 640 lines. */
extern uint32_t *ui_host_get_scanout_fb(void);
_Static_assert(3*CARD_W*CARD_H<=W*HGT,"turn scratch fits scanout tail");
SEC(16) static void begin_turn(int flip,int page){
    S->direction=0;
    if(ECO||!flip)return;
    S->slide=(H*)ui_host_get_scanout_fb()+W*HGT;
    S->direction=page>S->sub?1:-1;
    for(int k=0;k<3;k++)S->row_offset[k]=0;
}
SEC(16) static void turn(U dt,int changed){
    int rev=S->direction<0;
    for(int k=0;k<3;k++){
        int delay=(rev?2-k:k)*16;
        int p0=cap((int)dt-delay,0,208)*ONE/208;
        int q=((((p0*p0+2048)>>12)*(3*ONE-2*p0))+2048)>>12;
        int off=(CARD_W*q+2048)>>12,prev=S->row_offset[k],step=off-prev;
        if(!changed&&step<=0)continue;
        int row=CARD_Y+CARD_DY*k;
        H *p=ATX(CARD_X,row),*next=S->slide+k*CARD_W*CARD_H;
        if(changed){
            /* The scanout still holds the last presented frame. Reuse it
             * even on reversal. Only the new pixels need staging. */
            const H *old=S->slide-W*HGT+row*W+CARD_X;
            for(int i=0;i<CARD_H;i++){
                memcpy(next+i*CARD_W,p+i*W,CARD_W*2);
                memcpy(p+i*W,old+i*W,CARD_W*2);
            }
        }
        if(step<=0)continue;
        S->row_offset[k]=off;
        for(int j=0;j<CARD_H;j++,p+=W,next+=CARD_W){
            if(off==CARD_W)memcpy(p,next,CARD_W*2);
            else{
                memmove(rev?p+step:p,rev?p:p+step,2*(CARD_W-step));
                memcpy(rev?p:p+CARD_W-step,next+(rev?CARD_W-off:prev),2*step);
            }
        }
        damage(CARD_X,row,CARD_W,CARD_H);
    }
}
SEC(12) static void rail(U n,int changed,int first){
    int home=n==TOTAL,size=home?20:41;
    U now=clockms();
    if(changed){
        S->oldy=S->y;
        S->target=home?586:CARD_Y+CARD_H/2+(n%3)*CARD_DY;
        S->start=S->next_frame=now;
        S->active=S->direction||!(first||ECO);
        S->n=n;
    }
    U u=now-S->start;
    int span=S->direction?240:192;
    if(u>=span||ECO||!S->active){u=span;S->active=0;}
    int phase=ease(u,span);
    if(S->direction){
        turn(u,changed);
        if(!S->active)S->direction=0;
    }
    int y=S->oldy+(((int)(S->target-S->oldy)*phase+2048)>>12);
    y=cap(y,125,586);size=cap(size,0,618-y);
    box(46,75,12,546,BG);box(50,78,1,540,EDGE);
    box(46,y-size,5,size*2+1,ACCENT);
    for(int k=0;k<6;k++)box(51+k,y-5+k,1,11-2*k,ACCENT);
    S->y=y;
    if(!changed)damage(46,75,12,546);
    if(!home&&!S->direction){
        int a=CARD_Y+CARD_H-2+CARD_DY*(n%3);
        box(CARD_X,a,1+((CARD_W-1)*phase>>12),2,ACCENT);
        if(!changed)damage(CARD_X,a,CARD_W,2);
    }
}
SEC(12) static void device(int f){
    head(2,2);
    put(A_EPASS,64,105,TEXT,BG);
    put(A_CPU+(S->ram==64?1:S->ram==32?0:2),64,145,LABEL,BG);
    line("INTERTIDAL / 7",64,178,190,SOFT,BG,0);
    marks(243,101,4,EDGE);
    for(int i=0;i<6;i++){
        int y=225+i*42;
        box(LEFT,y-21,ROW_W,1,EDGE);
        if(i==3)line("构建编号",62,y,144,SOFT,BG,0);else put(A_DIAG+i,62,y,SOFT,BG);
        if(i<2)put(A_DEV+i,-272,y,TEXT,BG);
        if(i==2)line("潮间带 7",202,y,274,TEXT,BG,0);
        if(i==3){
            char msg[9];
            for(int j=0;j<8;j++)msg[j]="0123456789ABCDEF"[(S->crc>>(28-4*j))&15];
            msg[8]=0;line(msg,216,y,274,TEXT,BG,0);
        }
        if(i>=4)put(A_STATUS+(i==4?!!g.sd:2+ECO),-272,y,TEXT,BG);
    }
    put(A_WARN,62,485,SOFT,BG);
    for(int i=0;i<2;i++){
        int y=512+58*i;
        U b=panel(LEFT,y,ROW_W,50,i==f);
        if(i==f)box(LEFT,y,6,50,i?ACCENT:ALERT);
        put(A_DIAG+6+i,75,y+25,i==f?INK:TEXT,b);
        arrow(258,y+25,i?-1:1,i==f?INK:TEXT);
    }
}
void gm_lx_panel(unsigned mode,unsigned rev,unsigned item,unsigned n,unsigned wait,unsigned state){
    static const char *boards[]={"0.2","0.3 / 0.3.1 / 0.4","0.5","0.6"};
    static const char *info[]={"6 键   /   PE3","4 键   /   PE3","4 键   /   PE11","4 键 + 电源   /   PE11"};
    static const char *buttons[]={"返回","启动 Linux","校准按键","恢复默认按键"};
    backdrop(GM_DRAWER);head(7,4);gm_battery();
    frost(LEFT,98,ROW_W,108);box(LEFT,98,54,3,ACCENT);
    line(mode==8?"选择主板版本":mode==9?"校准按键":"启动 Linux",70,131,272,TEXT,GLASS,1);
    line("LX3   /   360 x 640",70,173,272,LABEL,GLASS,0);
    if(mode==8){
        for(unsigned i=0;i<4;i++){
            int y=224+i*73,sel=i==rev;
            U b=panel(LEFT,y,ROW_W,66,sel);
            if(sel)box(LEFT,y,5,66,ACCENT);
            line(boards[i],71,y+19,272,sel?INK:TEXT,b,1);
            line(info[i],71,y+47,270,sel?INK:LABEL,b,0);
        }
        line("1 / 2 选择    3 确认",62,552,278,LABEL,BG,0);
        line("4 返回",62,581,278,LABEL,BG,0);
    }else if(mode==9){
        static const char *ask[]={"按住第 1 键","按住第 2 键","按住第 3 键","按住第 4 键"};
        line("按机身从上到下的顺序",62,240,277,LABEL,BG,0);
        line("只按四颗操作键",62,268,277,LABEL,BG,0);
        box(LEFT,303,ROW_W,66,PAPER);
        line(wait?"请松开按键":ask[n&3],75,336,272,INK,PAPER,1);
        for(unsigned i=0;i<4;i++)box(LEFT+56*i,380,51,5,i<n?ACCENT:EDGE);
        if(state==2)line("键值重复，请重试",62,421,277,ALERT,BG,0);
        line("15 秒无操作自动返回",62,495,277,LABEL,BG,0);
    }else{
        line(boards[rev],63,232,275,TEXT,BG,1);
        line(state==1?"本次已校准":state==3?"超时，保留原按键":"使用主板默认按键",63,262,277,LABEL,BG,0);
        for(unsigned i=0;i<4;i++){
            int y=291+i*60,sel=i==item;
            U b=panel(LEFT,y,ROW_W,54,sel);
            if(sel)box(LEFT,y,5,54,ACCENT);
            line(buttons[i],72,y+27,272,sel?INK:TEXT,b,1);
            if(sel)arrow(255,y+27,1,INK);
        }
        line("退出应用后重启回系统",62,558,277,LABEL,BG,0);
        line("1 / 2 选择    3 确认",62,587,278,LABEL,BG,0);
    }
}


void gm_dialog(const char *title,const char *sub,int yes){
    backdrop(GM_DRAWER);
    head(g.scene==2?2:S->app_page?7:0,g.scene==2?2:S->app_page?4:0);
    gm_battery();
    frost(LEFT,170,ROW_W,128);box(LEFT,170,60,3,ACCENT);
    line(title,68,210,274,TEXT,GLASS,1);
    line(sub,64,259,276,LABEL,GLASS,0);
    if(yes<0){
        box(LEFT,312,ROW_W,60,PAPER);
        box(LEFT,312,5,60,ACCENT);
        line("关闭",76,342,272,INK,PAPER,1);
        return;
    }
    for(int i=0;i<2;i++){
        int y=312+68*i;
        U b=panel(LEFT,y,ROW_W,60,i==yes);
        if(i==yes)box(LEFT,y,5,60,ACCENT);
        line(i?"确认":"取消",76,y+30,272,i==yes?INK:TEXT,b,1);
        if(i==yes)arrow(254,y+30,1,INK);
    }
}
SEC(14) void authorization(U count){
    U b=COLD,t=KEY;
    box(0,0,W,HGT,b);
    for(int i=0;i<360;i+=24){box(i,43,1,327,GRID);if(i>42)box(0,i,360,1,GRID);}
    box(0,0,360,43,t);
    put(A_TERM,16,21,TEXT,t);put(A_INFO+1,-343,22,LABEL,t);
    put(A_BOOT,59,182,TEXT,b);
    for(int i=0;i<4;i++){
        int x=(i%2)?301:59,y=i<2?69:296;
        box(x-(i%2?12:0),y,13,1,SOFT);box(x,y-(i<2?0:12),1,13,SOFT);
    }
    put(A_START,540,327,TEXT,b);
    put(A_INFO,540,358,LABEL,b);
    box(18,384,324,1,EDGE);
    for(int i=0;i<4;i++){
        int y=405+28*i;
        put(A_ITEM+i,20,y,SOFT,b);if(i==2)line("潮间带 7",264,y,345,TEXT,b,0);else put(A_DETAIL+i+(i<2?(S->ram==64?5:S->ram==32?0:7):(i==3&&g.sd)),-340,y,TEXT,b);
    }
    put(A_COUNT,20,517,SOFT,b);
    put(A_COUNT+1,-340,517,LABEL,b);
    char s[6];char *last=number(s,cap(count,0,128),1);
    line(s,296-(last-s)*7,517,296,LABEL,b,0);
    box(18,544,324,1,EDGE);
    put(A_HELLO,19,572,TEXT,b);
    box(19,593,322,4,ACCENT);
    put(A_INFO+2,19,616,SOFT,b);
}
SEC(8) void scan_boot(int progress){
    U bg0=tone(COLD),ink=tone(TEXT);
    int y=67+(progress-50)*225/50;

    if(S->y>=67&&S->y<=292){
        int a=S->y;
        Mask m=mask(A_BOOT);
        B *q=S->font+ART_BASE+m.off+(a-61)*121;
        H *p=ATX(59,a);
        for(int i=0;i<242;i++){
            U alpha=(q[i/2]>>((i&1)?5:2))&7;
            U k=alpha+(alpha>=4);
            U rb=((ink&0xff00ff)*k+(bg0&0xff00ff)*(8-k))>>3;
            U g=((ink&0xff00)*k+(bg0&0xff00)*(8-k))>>3;
            p[i]=rgb((rb&0xff00ff)|(g&0xff00));
        }
    }
    if(progress<100){
        box(59,y,242,1,ACCENT);
    }
    S->y=y;
    box(19,593,322,4,EDGE);box(19,593,322*progress/100,4,ACCENT);
    char s[8];char *last=number(s,progress,1);*last++='%';*last=0;
    box(308,604,40,24,bg0);
    line(s,340-(last-s)*7,616,346,LABEL,bg0,0);
}
/* Full-screen Eco gallery uses the original atlas and layout. The drawer
 * has released this buffer before LVGL sees it and will repaint on return. */
H *gm_gallery_frame(int present,int loaded,const char *count){
    if(!init_panel())return NULL;
    S->last=~0U;
    box(0,0,W,HGT,BG);
    box(0,0,W,3,ACCENT);
    put(A_LOGO,10,33,TEXT,BG);
    put(A_TITLE+4,61,26,TEXT,BG);
    put(A_SUB+4,62,48,LABEL,BG);
    box(15,65,330,1,EDGE);
    box(16,601,328,1,EDGE);
    put(A_HINT+2,-343,619,SOFT,BG);
    if(present){
        int n=strlen(count);
        line(count,343-8*cap(n,1,10),35,348,SOFT,BG,0);
        put(A_HINT,16,619,SOFT,BG);
    }
    if(loaded) {
        line("3  全屏",150,619,345,SOFT,BG,0);
    }else{
        put(A_SEAL,108,216,EDGE,BG);
        if(present){
            line("图片无法读取",126,354,333,TEXT,BG,1);
            line("请检查文件或切换图片",100,402,333,SOFT,BG,0);
        }else{
            put(A_STATUS+4,540,354,TEXT,BG);
            line("请将图片放入 dispimg 目录",85,402,340,SOFT,BG,0);
        }
    }
    return S->fb;
}
SEC(14) int init_panel(void){
    if(!S->font)return 0;
    if(S->fb)return 1;
    select_colors();
    H *p=(H*)malloc(W*HGT*2);
    if(!p)return 0;
    S->fb=p;
    S->thumbs=(H*)malloc(TH*6);
    S->last=~0U;
    U *d=S->desc;
    d[0]=0x1219;d[1]=W+(HGT<<16);d[2]=W*2;
    d[3]=W*HGT*2;d[4]=(U)p;
    return 1;
}
static inline U order(U f){return f==8?5:f+(f>=5);}
/* Start on the input event. Keys always change the actual LVGL state
   immediately. A reversal starts at the last painted thumb or bar. */
__attribute__((noinline)) static void start_motion(U scene,U pos,U edit,U arg,int partial){
    U old=S->token>>1,was=S->active;
    S->active=0;
    if(!partial||ECO)return;
    int from=0,to=256;
    U kind;
    if((scene==0&&S->app_page)||(scene==6&&S->page)){
        if(edit||pos==old)return;
        kind=LOCATOR;S->reverse=pos<old;
    }else if(partial==2){
        if(arg==S->option)return;
        kind=LOCATOR;S->reverse=arg<S->option;
    }else if(old!=pos){
        kind=FOCUS;
        S->reverse=scene==6?pos<old:order(pos)<order(old);
    }else if(scene==0&&pos==5&&edit&&S->option!=arg){
        kind=LAMP;
        from=cap(S->option,0,9)*256;
        to=cap(arg,0,9)*256;
    }else if(scene==6&&pos<3&&((g.mode^S->mode)&(1u<<pos))){
        kind=SWITCH;
        to=((g.mode>>pos)&1)*256;
        from=256-to;
    }else return;
    if(was==kind&&kind!=FOCUS)from=S->current;
    S->from=S->current=from;S->to=to;
    S->phase=0;
    S->start=S->next_frame=clockms();
    S->active=kind;
}
__attribute__((noinline)) static void motion_frame(U scene,U pos,U edit,U arg){
    U kind=S->active;
    U elapsed=clockms()-S->start;
    U duration=kind==FOCUS?208:176;
    int phase=ECO?ONE:ease(elapsed,duration);
    S->phase=phase;
    S->current=S->from+(((S->to-S->from)*phase+2048)>>12);
    if(phase==ONE)S->active=0;
    if(kind==LOCATOR)locate(scene,pos,arg,phase);
    else if(kind==FOCUS){
        if(!scene)menu(pos,edit,2);
        else settings(pos,edit,arg,1);
    }else if(kind==LAMP){
        segments(S->current,INK,TRACK);
        damage(111,481,123,12);
    }else{
        int y=row_y(pos);
        toggle(y,1,S->to?DARK:OFF,S->current);
        damage(227,y+14,35,16);
    }
}
/* Follow the focused row in the clear gutter. Like the roster, commit
   the selection on key-down and retarget from the last visible cursor. */
SEC(0) static void guide(U scene,U pos,int phase,int update){
    int row=scene?row_y(pos):app_y(pos%5);
    int h=scene?44:APP_H,cy=row+h/2,ext=h/2-3;
    int y=S->origin+(((cy-S->origin)*phase+2048)>>12);
    int len=1+(((ROW_W-1)*phase)>>12);
    S->cursor=y;
    box(46,70,12,560,BG);
    box(50,76,1,548,EDGE);
    box(47,y-ext,5,2*ext+1,ACCENT);
    for(int k=0;k<5;k++)box(52+k,y-4+k,1,9-2*k,ACCENT);
    box(LEFT,row+h-2,len,2,ACCENT);
    if(update){
        damage(46,70,12,560);
        damage(LEFT,row+h-2,ROW_W,2);
    }
}
/* Slide the already rasterized cards into their gutters, staggering from
   the leading edge. The canvas is shared with video UI; no second image. */
SEC(9) static void nudge(int x,int y,int w,int h,int delta,int update){
    H *p=ATX(x,y);
    for(int j=0;j<h;j++,p+=W)memmove((p+delta),p,w*2);
    if(delta>0)box(x,y,delta,h,BG);
    else box(x+w+delta,y,-delta,h,BG);
    if(update)damage(48,y,238,h);
}
SEC(11) static void bring(U scene,U pos,int first){
    U dt=first?0:clockms()-S->start;
    int n=scene?11:cap((int)S->app_count-pos/5*5,0,5);
    int delay=scene?8:16;
    for(int j=0;j<n;j++){
        int t=delay*(S->reverse?n-1-j:j);
        int step=ease(dt<t?0:dt-t,176);
        /* Symmetric travel fits x=50..285. Preserve the right bevel
         * and keep the key column completely outside the moving rows. */
        int dx=((ONE-step)*8+2048)>>12;
        if(!S->reverse)dx=-dx;
        int old=first?0:S->shift[j];
        if(dx!=old){
            S->shift[j]=dx;
            nudge(LEFT+old,scene?row_y(j):app_y(j),ROW_W,scene?44:APP_H,dx-old,!first);
        }
    }
    if(dt>=176+(n-1)*delay){
        S->active=0;
        guide(scene,pos,ONE,1);
    }
}

SEC(15) void render(U force){
    U scene=g.scene;
    if(!init_panel())return;
    U page=0,edit=g.edit,pos=g.pos,arg=0;
    if(scene==0){
        page=S->app_page;
        if(page)pos=S->app_ix;
        arg=page?S->app_error:CFGI(0);
    }else if(scene==1){page=g.page;arg=CURRENT;}
    else if(scene==6){
        if(pos==8||pos==9){edit=S->picker!=0;arg=S->theme+S->picker*4;}
        if(pos>=3&&pos<=5)arg=g.choice;
        if(S->page){pos=S->focus;edit=S->edit;arg=S->set.word;page=1+S->message;}
    }
    U token=pos*2+edit;
    int changed=force||scene!=S->last||token!=S->token||arg!=S->option||page!=S->sub||g.mode!=S->mode;
    if(!changed){
        if(S->active==ENTER)bring(scene,pos,0);
        else if(scene==1){if(S->active)rail(pos,0,0);else title_tick();}
        else if(S->active>=FOCUS){
            U moving=S->active;
            motion_frame(scene,pos,edit,arg);
            if((moving==FOCUS&&scene==6)||(moving==LOCATOR&&!scene))guide(scene,pos,S->phase,1);
        }
        return;
    }
    {
        // Preserve the complete redraw for scene changes, popups, interrupted
        // page slides, and edits that affect several settings at once.
        int partial=!force&&scene==S->last&&S->sub==page&&edit==(S->token&1)&&
            S->mode==g.mode&&((scene==0&&(!page||(!arg&&!S->option&&(S->token>>1)/5==pos/5)))||
            (scene==1&&!S->direction&&S->option==arg&&S->last_count==TOTAL)||
            (scene==6&&(page||!edit)));
        if(!force&&scene==6&&S->last==6&&page&&S->sub&&
           (pos!=3||arg==S->option)&&S->mode==g.mode)partial=1;
        /* While a dropdown is open only the old and new choices change.
         * The dot matrix behind the dialog remains static. */
        if(!force&&scene==6&&edit&&!page&&pos>=3&&pos<=5&&S->last==6&&
           !S->sub&&S->token==token&&S->mode==g.mode)partial=2;
        int list=(!scene&&page&&S->app_count)||(scene==6&&!page&&!edit);
        int entry=list&&!ECO&&(scene!=S->last||(!scene&&(S->sub!=page||pos/5!=(S->token>>1)/5)));
        if(S->active==ENTER||(scene==6&&!page&&pos==9&&S->option!=arg))partial=0;
        if(scene==1)begin_turn(!force&&S->last==1&&S->sub!=page,page);
        else {
            if(scene==6&&!page&&!edit&&pos<3&&!force&&S->last==6&&!S->sub&&
               token==S->token&&(S->mode^g.mode)==(1u<<pos))partial=1;
            start_motion(scene,pos,edit,arg,partial);
        }
        if(!partial)backdrop(drawer_width());
        switch(scene){
            case 0:if(page)app_list(partial);else menu(pos,edit,partial);break;
            case 1:roster(pos,page,partial);S->last_count=TOTAL;break;
            case 2:device(pos);break;


            case 6:if(page)calibration(partial);else settings(pos,edit,arg,partial);break;

        }
        if(entry){
            S->active=ENTER;
            S->start=S->next_frame=clockms();
            S->reverse=!scene&&S->last==scene&&S->sub==page&&pos<(S->token>>1);
            bring(scene,pos,1);
        }else if(list){
            S->origin=S->cursor;
            guide(scene,pos,(S->active==FOCUS||S->active==LOCATOR)?0:ONE,partial);
        }
        if(scene!=1&&S->active==LOCATOR)locate(scene,pos,arg,0);
        if(!partial)gm_damage(0,0,drawer_width(),HGT);
    }
    if(scene==1)rail(pos,1,force||S->last!=1||page!=S->sub);
    if((!force||S->active==ENTER)&&(scene==6||scene==1||scene==0)){
        S->dirty=1;
        S->first_slide=scene==1?S->direction!=0:S->active!=0;
    }
    S->last=scene;S->token=token;S->option=arg;S->sub=page;S->mode=g.mode;
}

void gm_battery(void){
    U on=(S->theme&2)?0x008940:0x7aff42,off=(S->theme&2)?0xb1bfc5:0x42545c;
    int x=drawer_width()-100;
    box(x,7,92,23,BG);
    for(int j=0;j<10;j++)for(int i=0;i<11;i++)
        box(x+1+j*7+(10-i)/2,12+i,4,1,j<S->bars?on:off);
    U c=S->charging?0x25db76:off;
    for(int i=0;i<8;i++){box(x+82-i/2,9+i,6,1,c);box(x+82-i/2,16+i,6-i*5/7,1,c);}
    gm_damage(x,7,92,23);
}

void bili_wait(H *fb,int lost){
    H *old=S->fb;S->fb=fb;
    for(int i=0;i<360*640;i++)fb[i]=rgb(0x0d1620);
    line("INTERTIDAL     /     USB",28,50,346,0x68ddf4,0x0d1620,0);
    line("哔哩哔哩",28,194,342,0xff80ab,0x0d1620,1);
    line(lost?"连接断开，等待重连":"等待电脑连接",28,241,342,0xf7f9fa,0x0d1620,1);
    line("请用数据线连接电脑",28,297,342,0xbed1dd,0x0d1620,0);
    line("打开潮间带哔哩哔哩上位机",28,328,342,0xbed1dd,0x0d1620,0);
    line("长按 4 退出",28,582,342,0x68ddf4,0x0d1620,0);
    S->fb=old;
}

void gm_print16(H*fb,int x,int y,int end,const char*s,U color,int big){
 H *old=S->fb;S->fb=fb;line(s,x,y,end,color,GLASS,big);S->fb=old;
}
