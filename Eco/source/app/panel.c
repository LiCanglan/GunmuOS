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
    {0x101113,0x26272a,0x47484b,0xc2c3c6,0xffea28,0x131416,0xf6f6f2,
     0x36332a,0x606164,0xc6c6bf,0x343536,0x1c1d1e,0x111214,0x202123,
     0xe4e3d9,0xd6d5c9,0x333436,0x08090b,0x868784,0x515254,0xcacac4,0x2a2b2d,0x3a3b3d,0xf6f7f8,0xff805c,0xffea28},
    {0x0b141e,0x1c2c3a,0x344e62,0xa9c1d1,0x5bdcff,0x091b28,0xe5f1fa,
     0x075875,0x506d82,0xb3cbd9,0x283f51,0x12212f,0x09141e,0x112637,
     0xd3e6f3,0xbcd4e5,0x263c50,0x050d16,0x789aaf,0x435c70,0xb3c8d7,0x173045,0x30475b,0xf6f7f8,0xff805c,0x5bdcff},
    /* Light modes keep the selected card dark for white labels. */
    {0xebece8,0xfefefa,0xbac1be,0x465358,0xffea28,0xfffef7,0x202e36,
     0xffea28,0xb5bfca,0x637078,0xd2d7d3,0xf7f8f5,0xeff0ea,0xdde1dc,
     0x35444b,0x485860,0xeaece7,0xbcc2bf,0x586765,0xc5d2d1,0x435058,0xe0e5df,0xd4dad4,0x172633,0xb7351d,0x343937},
    {0xe6eef4,0xfbfdff,0xaabfcf,0x40596c,0x007596,0xf4fbff,0x112e44,
     0x63e4ff,0xa6bdcb,0x506d82,0xc4d6e0,0xf2f8fc,0xe8f1f7,0xd8e6f0,
     0x204761,0x335c75,0xe2edf5,0xb7cbd9,0x44687e,0xb6d2e3,0x335770,0xd6e6f1,0xc9dce8,0x172633,0xb7351d,0x007596}
};
static inline U tone(U c){
    return c<ROLES ? S->palette[c] : c;
}
#define ONE 4096
#define W 360
#define HGT 640
#define TH (78*74)
#define ATX(x,y) (S->fb+(y)*W+(x))
#define CFGI(i) AT(CFG+12+4*(i))
#define TOTAL AT(P+0x3a008)
#define CURRENT AT(P+0x3a00c)
#define POS(i) ((B*)(P+8+(i)*0x740))
#define CJK(a) ((char*)(a))
extern int index_of(U c);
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
    CALL(0x12b34,(U)S->by_role,0,sizeof(S->by_role));
    S->hand=0;
    S->fg=~0U;
}
/* ARM926 has no unaligned word stores. Peel one halfword at odd
 * columns and issue complete groups of 16 pixels with STMIA. */
SEC(5) __attribute__((naked)) static void span_fill(H *dst,U width,U rows,U pair){
    __asm__ volatile(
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
    __asm__ volatile(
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
/* x < 0 anchors the right edge; x >= 360 denotes the midpoint + 360. */
SEC(5) static void put(U id,int x,int y,U col,U back){
    Mask m=mask(id);
    int w=m.w,h=m.h;
    if(x<0)x=-x-w;
    if(x>=W)x-=W+w/2;
    y-=h/2;
    if(x<0||x+w>W||y<0||y+h>HGT)return;
    B *q=S->font+ART_BASE+m.off;
    H *p=ATX(x,y);
    if(w&&h)span_mask(p,q,ramp(col,back),w+(h<<16));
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
SEC(5) static void head(U scene,U code){
    box(0,0,W,2,EDGE);
    box(0,0,62,2,ACCENT);
    put(A_LOGO,11,33,TEXT,BG);
    box(60,15,1,36,EDGE);
    put(A_TITLE+scene,72,26,TEXT,BG);
    put(A_SUB+scene,73,48,LABEL,BG);
    if(code<4)put(A_ID+code,-343,45,SOFT,BG);
    box(15,65,330,1,EDGE);
    box(15,64,39,2,TEXT);
    marks(317,61,5,EDGE);
}
SEC(5) static void hints(int y,int a,int b,int c){
    box(16,y-18,328,1,EDGE);
    put(A_HINT+a,17,y,SOFT,BG);
    put(A_HINT+b,542,y,TEXT,BG);
    put(A_HINT+c,-343,y,SOFT,BG);
    box(119,y-3,1,7,EDGE);box(244,y-3,1,7,EDGE);
}
SEC(6) static char *number(char *p,int n,int digits){
    if(n>=10||digits>1)p=number(p,n/10,digits-1);
    *p++='0'+n%10;*p=0;return p;
}
SEC(6) static int line(const char *s,int x,int y,int max,U ink0,U bg0,int large){
    H pixel=ink0<ROLES?S->brush[ink0]:rgb(ink0);
    const B *a=(const B*)s;
    if(max>W)max=W;
    while(x<max&&*a&&*a!='\n'&&*a!='\r'){
        U c=*a++;
        if(c>=128){
            int n=c<0xe0?1:c<0xf0?2:3;
            c&=63>>n;
            while(n--&&(*a&192)==128)c=(c<<6)|(*a++&63);
        }
        if(c<32)continue;
        if(c<127){
            U id=(large?A_LATIN:A_ASCII)+c-32;
            U w=mask(id).w;
            if(x+w>max)break;
            put(id,x,y,ink0,bg0);x+=w;
            continue;
        }
        if(large&&x+18<=max){
            U j=0;
            for(;j<sizeof(common)/2;j++)if(common[j]==c)break;
            if(j<sizeof(common)/2){put(A_CJK+j,x,y,ink0,bg0);x+=18;continue;}
        }
        int k=index_of(c),w=large?18:16;
        if(x+w>max)break;
        if(k<0)k=index_of('?');
        B *b=glyph_bitmap(k);
        if(!b){x+=w;continue;}
        for(int j=0;j<16;j++){
            U r=(b[j*2]<<8)+b[j*2+1];
            H *out=ATX(x,y-8+j);
            for(int i=0;i<16;i++)if(r&(32768>>i)){
                out[i]=pixel;if(large)out[i+1]=pixel;
            }
        }
        x+=w;
    }
    return x;
}
SEC(6) static void counter(U n,U total){
    char s[20],*a=number(s,n,2);
    *a++=' ';*a++='/';*a++=' ';
    a=number(a,total,2);
    line(s,343-(a-s)*7,44,349,SOFT,BG,0);
}
SEC(12) static void damage(int x,int y,int w,int h);
enum {FOCUS=2,LAMP,SWITCH,LOCATOR,ENTER};
SEC(13) static void locator(int x,int y,int h,int phase){
    int gap=((h-7)*(ONE-phase)+2048)>>12;
    if(gap)box(x,y,6,h,PAPER);
    box(x,y+(S->reverse?gap:0),6,h-gap,ACCENT);
    if(phase!=ONE)box(x,y+(S->reverse?gap:h-gap-2),6,2,INK);
}
SEC(13) static void locate(U scene,int pos,int arg,int phase){
    int x,y,h;
    if(!scene){x=15;y=76+pos%5*66;h=60;}
    else if(S->page){
        x=14+(pos==4?169:0);y=pos<3?77+58*pos:256;h=pos<3?53:42;
    }else{
        int n=pos==3?3:pos==5?5:4;
        x=44;y=308-n*22+arg*44;h=41;
    }
    locator(x,y,h,phase);
    damage(x,y,6,h);
}
SEC(9) static void app_list(int partial){
    int page=S->app_ix/5,total=S->app_count;
    if(!partial){head(S->app_page==1?7:8,4);
    counter(page+1,total?(total+4)/5:1);}
    for(int i=0;i<5;i++){
        int ix=5*page+i;
        if(ix>=total)break;
        AppEntry *a=S->apps+ix;
        int y=76+i*66,on=ix==S->app_ix;
        if(partial&&!on&&ix!=(S->token>>1))continue;
        if(partial)damage(15,y,330,60);
        U b=on?PAPER:CELL,c=on?INK:TEXT,accent=on?DARK:SOFT;
        box(15,y,330,60,b);
        if(on)box(15,y,6,60,ACCENT);
        if(a->icon>0&&a->icon<=ICON_COUNT&&S->app_icons){
            H *src=S->app_icons+(a->icon-1)*ICON_W*ICON_W;
            for(int j=0;j<ICON_W;j++)
                for(int k=0;k<ICON_W;k++)ATX(26,y+8+j)[k]=*src++;
        }else{
            char num[6];number(num,ix+1,2);
            line(num,34,y+29,70,accent,b,1);
        }
        line(a->title,82,y+18,331,c,b,1);
        line(a->note,82,y+42,334,accent,b,0);
    }
    if(partial)return;
    if(S->app_error||!total)
        line(S->app_error?"启动失败，请返回重试":S->app_page==1?"暂无可用应用":"没有匹配的文件",32,224,338,LABEL,BG,0);
    hints(428,0,13,2);
}
/* Focus uses one destination and its normal paint path, at most one
   moving rectangle. No snapshots, frame files, or per-key allocations. */

SEC(10) static void segments(int level,U ink,U off){
    for(int i=0;i<9;i++){
        int q=cap(level-i*256,0,256)*22,w=q>>8,x=68+i*25;
        if(w)box(x,311,w,13,ink);
        if(w<22)box(x+w,311,22-w,13,off);
        if(q&255)box(x+w,311,1,13,blend(off,ink,(q&255)<<4));
    }
}
SEC(3) static void facet(int x,int y,int on,int pad){
    // Sloped face with a fine highlight and a short break next to the index.
    H a=S->brush[on?FACE:FAINT],c=S->brush[on?RIM:FRAME];
    int end=x+104-pad;
    for(int j=0;j<64-pad;j++){
        H *p=ATX(end,y+39+j);
        int w=(j*7)>>4;
        if(w>0){for(int i=0;i<w;i++)p[-i]=a;p[-w]=c;}
    }
    box(x+76,y+27,16,2,on?INK:OFF);
}
SEC(1) static void tile(int i,int x,int y,int on,int q){
    int lift=((ONE-q)*9+2048)>>12;
    int pad=lift>>1;
    int trail=cap((ONE-q)*12-2048,0,10*ONE)>>12;
    U b=on?(q==ONE?PAPER:blend(TINT,PAPER,q)):CELL,c=on?INK:TEXT;
    if(pad)box(x,y,105,103,CELL);
    box(x+pad,y+pad,105-2*pad,103-2*pad,b);
    box(x+pad,y+pad,105-2*pad,1,on?TEXT:EDGE);
    if(on){
        int len=16+((89*q+2048)>>12);
        box(x+(S->reverse?105-pad-len:pad),y+pad,len,4,ACCENT);
    }
    int id=x+76;
    put(A_ICON+i,x+10,y+28+lift,c,b);
    char s[]={'0','1'+i,0};
    line(s,id+1,y+17,x+103,on?INK:SOFT,b,0);
    put(A_MENU+i,x+11+lift,y+63,c,b);
    put(A_EN+i,x+12+trail,y+86,on?DARK:SOFT,b);
    facet(x,y,on,pad);
    int reach=on?8+((q*18+2048)>>12):14;
    for(int j=0;j<reach;j++){
        int k=x+104-pad-j;
        box(k,y+103-pad-reach+j,j+1,1,on?ACCENT:EDGE);
    }
    if(on&&reach>20)marks(x+89-pad,y+94-pad,2,INK);
}
SEC(2) static void menu(int focus,U edit,int partial){
    if(!partial)head(0,0);
    for(int i=0;i<8;i++){
        int id=i==5?8:i;
        if(partial==2 ? id!=focus : partial&&(focus==(S->token>>1)||(id!=focus&&id!=(S->token>>1))))continue;
        int on=id==focus;
        int q=on&&S->active==FOCUS?S->phase:ONE;
        int d=(ONE-q+128)>>8;
        U bg0=on?(i==7?ALERT:PAPER):CELL,fg=on?INK:i==7?ALERT:TEXT;
        if(i<6){
            int x=15+i%3*112,y=78+i/3*110;
            if(partial)damage(x,y,105,103);
            tile(i,x,y,on,q);
        }else{
            int x=15+(i-6)*168;
            if(partial)damage(x,349,162,50);
            if(d)box(x,349,162,50,CELL);
            box(x+d,349,162-d,50,bg0);
            put(A_ICON+i,x+17+d,373,fg,bg0);
            put(A_POWER+i-6,x+51+d,373,fg,bg0);
            if(on)box(x+d,349,5,50,i==7?INK:ACCENT);
        }
    }
    if(partial==2&&focus!=5)return;
    if(partial&&S->option==CFGI(0)&&focus!=5&&(S->token>>1)!=5)return;
    if(partial)damage(15,298,330,40);
    int light=cap(CFGI(0),0,9);
    U selected=focus==5;
    U bg0=selected?PAPER:CELL,fg=selected?INK:TEXT;
    int inset=selected&&S->active==FOCUS?(ONE-S->phase+128)>>8:0;
    if(inset)box(15,298,330,40,CELL);
    box(15+inset,298,330-inset,40,bg0);put(A_LIGHT,26+inset/2,317,fg,bg0);
    if(selected)box(15+inset,298,5,40,edit?INK:ACCENT);
    segments(S->active==LAMP?S->current:light*256,edit?INK:selected?DARK:ACCENT,selected?TRACK:EDGE);
    char value[4]={'0'+light,'/','9',0};
    line(value,309,317,340,fg,bg0,0);
    if(partial)return;
    if(edit)hints(428,3,4,5);else hints(428,0,1,2);
}
static inline int row_y(int i){
    return 72+i*46+(i>=8?22:0);
}
SEC(10) static void toggle(int y,int on,U track,int level){
    U c=on?PAPER:INK;
    int pos=level*17,x=298+(pos>>8),a=(pos&255)<<4;
    box(296,y+15,35,16,track);
    box(x,y+17,14,12,c);
    if(a){
        box(x,y+17,1,12,blend(c,track,a));
        box(x+14,y+17,1,12,blend(track,c,a));
    }
}
SEC(6) static void index_mark(int y,int index,int on,int d){
    // Static index column. Stop before the longest menu string.
    char s[4];number(s,index+1,2);
    line(s,24,y+22,41,on?INK:SOFT,on?PAPER:CELL,0);
    box(44,y+15,1,14,on?TRACK:EDGE);
    if(on){
        int gap=(d*36+2048)>>12;
        box(14,y+(S->reverse?gap:0),6,44-gap,ACCENT);
        box(20,y,1,44,INK);
    }
}
SEC(11) static void swatch(int x,int y,int id,int on,U bg){
    box(x,y+13,18,18,colors[id|(S->theme&2)][BG]);
    box(x+3,y+16,12,12,colors[id|(S->theme&2)][ACCENT]);
    put(A_SCHEME+id,x+26,y+22,on?INK:TEXT,bg);
}
SEC(11) static void scheme_row(int y,int on){
    if(S->picker&&on){
        for(int i=0;i<2;i++){
            int x=164+i*84,chosen=i==(S->theme&1);
            box(x,y+5,80,34,chosen?INK:PAPER);
            swatch(x+10,y,i,!chosen,chosen?INK:PAPER);
            if(chosen)box(x,y+36,80,3,ACCENT);
        }
    }else{
        swatch(255,y,S->theme&1,on,on?PAPER:CELL);
        arrow(324,y+22,1,on?INK:TEXT);
    }
}
SEC(7) static void settings(U focus,int edit,U choice,int partial){
    int update=partial==2;
    if(!partial)head(6,1);
    if(!update&& !(edit&&focus>=3&&focus<=5)){
    for(int i=0;i<11;i++){
        if(partial&&i!=focus&&i!=(S->token>>1))continue;
        int y=row_y(i);
        int on=i==focus;
        U b=on?PAPER:CELL,c=on?INK:TEXT;
        if(partial)damage(14,y,332,44);
        int d=on&&S->active==FOCUS?ONE-S->phase:0;
        int dx=(d*14+2048)>>12;
        box(14,y,332,44,b);
        index_mark(y,i,on,d);
        put(i==9?A_LIGHT_MODE+on:(on?A_SLOT:A_REGULAR)+(i==10?9:i),54+dx,y+22,c,b);
        if(i==8)scheme_row(y,on);
        else if(i<3||i==7||i==9){
            int yes=i==9?S->theme>>1:i==7?ECO:(AT(CFG+28)>>i)&1;
            U a=yes?(on?DARK:ACCENT):(on?OFF:SOFT);
            put(A_TOGGLE+yes,-282,y+23,yes&&!on?LABEL:a,b);
            toggle(y,on,a,on&&S->active==SWITCH?S->current:yes*256);
        }else{
            if(i<6){
                U v=CFGI(i==3?2:i==4?1:3);
                put(A_OPT+(i==3?0:i==4?3:7)+cap(v,0,i==3?2:i==5?4:3),-315,y+22,c,b);

            }else if(i==6)put(A_TUNE,-313,y+23,on?DARK:SOFT,b);
            arrow(324,y+23,i==10?-1:1,c);
        }
    }
    if(partial)return;
    put(A_ECO,22,450,SOFT,BG);
    if(S->picker)hints(619,S->picker==2?11:6,7,8);
    else hints(619,0,1,2);
    }

    if(edit&&focus>=3&&focus<=5){
        int n=focus==3?3:focus==5?5:4,y=308-n*22;
        if(!update){
        for(int y0=92;y0<604;y0+=24)
            for(int x=24;x<344;x+=24)box(x,y0,2,2,EDGE);
        box(27,y-49,306,n*44+102,SCRIM);
        box(35,y-41,290,n*44+86,EDGE);box(36,y-40,288,n*44+84,BG);
        box(35,y-41,70,3,ACCENT);marks(288,y-22,4,SOFT);
        put(A_SLOT+focus,52,y-19,LABEL,BG);
        }
        for(int j=0;j<n;j++){
            if(update&&j!=choice&&j!=S->option)continue;
            int yy=y+j*44;
            if(update)damage(44,yy,272,41);
            U b=choice==j?PAPER:CELL;
            box(44,yy,272,41,b);
            put(A_OPT+(focus==3?0:focus==4?3:7)+j,59,yy+21,j==choice?INK:TEXT,b);
            if(j==choice){box(44,yy,6,41,ACCENT);arrow(293,yy+21,1,INK);}
        }
        if(update)return;
        put(A_HINT,51,y+n*44+21,SOFT,BG);
        put(A_HINT+1,540,y+n*44+21,TEXT,BG);put(A_HINT+2,-307,y+n*44+21,SOFT,BG);
    }
}
SEC(8) static void calibration(int partial){
    if(!partial)head(3,3);
    Tune t={.word=S->set.word};
    for(int i=0;i<5;i++){
        int on=S->focus==i;
        if(partial&&!on&&i!=(S->token>>1))continue;
        U b=on?PAPER:CELL,c=on?INK:TEXT;
        if(i>=3){
            int x=14+169*(i-3);
            if(partial)damage(x,256,163,42);
            box(x,256,163,42,b);if(on)box(x,256,6,42,ACCENT);
            put(A_CAL+i,x+441,276,c,b);
            continue;
        }
        int y=77+i*58;
        // While adjusting, the label, border and background do not move.
        // Only erase the old number and the 15-pixel knob track.
        if(partial && S->edit && (S->token&1) && (S->token>>1)==i){
            box(206,y+1,136,29,b);
            box(25,y+32,309,15,b);
            damage(206,y+1,136,29);
            damage(25,y+32,309,15);
        }else{
        if(partial)damage(14,y,332,53);
        box(14,y,332,53,b);
        if(on)box(14,y,6,53,S->edit?INK:ACCENT);
        put(A_CAL+i,27,y+16,c,b);
        }
        int v=((I8*)&t)[i],lim=i==0?5:i==1?10:6;
        int id=i==1?21+v:(i==2?32:0)+(v<0?lim-v:v);
        put(A_VAL+id,-332,y+16,c,b);
        for(int j=-lim;j<=lim;j++){
            int x=28+(151*(j+lim)+lim/2)/lim,h=j?3:6;
            box(x,y+39-h,1,2*h+1,LINE);
        }
        int p=28+(151*(v+lim)+lim/2)/lim;
        U a=on?DARK:ACCENT;
        box(p<179?p:179,y+38,(p<179?179-p:p-179)+1,3,a);
        box(p-3,y+32,7,15,a);
    }
    if(partial){
        if(S->edit==(S->token&1)&&S->sub==1+S->message)return;
        box(14,307,332,41,BG);
        damage(14,307,332,41);
    }
    int msg=S->disabled?17:S->message==2?11:S->message==1?10:0;
    if(msg)hints(327,msg,9,2);
    else if(S->edit)hints(327,6,7,8);
    else hints(327,0,9,2);
}
/* A single page of cropped avatars. Cache only successful decodes and
   explicit fallbacks. stbi is already linked into the player. */
SEC(9) int thumbnail(U n,H *out){
    char *file=(char*)POS(n)+0x13c;
    if(file[0]=='A'&&file[1]==':')file+=2;
    if(*file!='/')return 0;
    int w,h,ch;
    if(!CALL(0x2ac28,(U)file,&w,&h,&ch)||w<1||h<1||w>1536||h>1536||w*h>1048576)return 0;
    B *raw=(B*)CALL(0x29b74,(U)file,&w,&h,&ch,4);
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
    CALL(0x257e4,(U)raw);
    return 1;
}
SEC(9) static void avatar(int n,int y){
    int i=n%3;
    H *bank=S->thumbs;
    U *ids=S->ids;
    // Preserve the previous page on reversal. Allocate the second bank
    // only for a second page, with the original three-slot fallback.
    if(((n/3)&1)&&!ECO&&bank){
        if(!S->other_thumbs)S->other_thumbs=(H*)CALL(0x12e94,TH*6);
        if(S->other_thumbs){bank=S->other_thumbs;ids=S->other_ids;}
    }
    H *out=bank?bank+i*TH:0;
    if(bank&&ids[i]/2!=n+1){
        /* Touch destination pages before an optional virtual MTP transfer. */
        CALL(0x12b34,(U)out,0,TH*2);
        ids[i]=(n+1)*2+thumbnail(n,out);
    }
    if(!bank||!(ids[i]&1)){
        box(21,y,68,74,SHADE);
        put(A_FALL,26,y+36,SOFT,SHADE);
        return;
    }
    for(int j=0;j<74;j++)
        CALL(0x12e88,(U)ATX(21,y+j),out+78*j,(78-((j+2)/7))*2);
}
SEC(11) static void card(int n,int y,int on){
    U b=on?PAPER:CELL,c=on?INK:TEXT,accent=on?DARK:LABEL,muted=on?SOFTINK:SOFT;
    char *p=(char*)POS(n),num[8];number(num,n+1,3);
    box(21,y,322,74,b);
    avatar(n,y);
    line(p+4,105,y+16,270,c,b,1);
    int x=105;
    if(AT(p+0x2d0)==1 && *(p+0x368)){
        x=line(p+0x368,x,y+39,246,accent,b,0);
        char *code=p+0x37c;
        if(*code){
            if(code[0]=='A'&&code[1]=='R'&&code[9]==' '&&code[10]=='-')code+=12;
            line(code,x+34,y+39,330,accent,b,0);
            line("/",x+14,y+39,330,accent,b,0);
        }
    }else{
        line("OPERATOR",x,y+39,190,accent,b,0);
        line(num,x+84,y+39,330,accent,b,0);
    }
    if(p[60]&&!(p[60]=='('&&p[61]=='1'&&p[62]=='.'&&p[63]=='4'))
        line(p+60,105,y+59,327,muted,b,0);
    else put(A_DESC+(p[0x1c0]?1:0)+((p[0x368]||p[0x2dc])?2:0),105,y+59,muted,b);
    if(CURRENT==n){
        box(277,y+17,2,5,accent);box(281,y+12,2,10,accent);box(285,y+15,2,7,accent);
        put(A_PLAY,293,y+16,accent,b);
    }else line(num,304,y+16,342,muted,b,0);
}
SEC(11) static void roster(int focus,int page,int partial){
    int count=cap(TOTAL,0,128);
    if(!partial){head(1,4);counter(page+1,(count+2)/3);}
    for(int j=0;j<3;j++){
        int n=page*3+j,y=76+80*j;
        if(partial){
            if(n>=count||(n!=focus&&n!=(S->token>>1)))continue;
            damage(21,y,322,74);
        }
        if(n>=count){
            box(21,y,322,74,SURFACE);
            for(int k=0;k<5;k++)for(int h=0;h<7;h++)box(30+k*6-h*2/3,y+8+h,2,1,EDGE);
        }else card(n,y,n==focus);
    }
    if(partial){
        // Leaving HOME expands the marker to 63 px while still at y=335.
        // Restore the same tail pixels the full panel reset on a new key.
        box(11,356,5,11,BG);
        damage(10,72,11,295);
        if(focus!=count&&(S->token>>1)!=count)return;
        damage(21,318,322,35);
    }
    U b=focus==count?PAPER:CELL,c=focus==count?INK:TEXT;
    box(21,318,322,35,b);if(focus==count)box(21,318,5,35,ACCENT);
    put(A_HOME,34,335,c,b);
    line("HOME",272,335,314,focus==count?DARK:SOFT,b,0);
    arrow(321,335,-1,c);
    hints(374,0,1,2);
}
SEC(12) static void damage(int x,int y,int w,int h){
    int area[4]={x,y,x+w-1,y+h-1};
    CALL(0x37ec0,S->view[S->last],area);
}
/* Only rows 0..389 of the 640-row canvas are on screen in the roster.
   Stage the destination below them and shift the visible strip incrementally.
   A reversal starts from the current visible pixels. */
#define STRIP (W*241)
_Static_assert(390+241+1<=HGT,"roster scratch rows");
SEC(16) static void begin_turn(int flip,int page){
    S->direction=0;
    if(ECO||!flip)return;
    S->slide=ATX(0,390);
    S->direction=page>S->sub?1:-1;
    for(int k=0;k<3;k++)S->row_offset[k]=0;
    CALL(0x12e88,(U)S->slide,ATX(0,73),STRIP*2);
}
/* The stationary gutter carries the live focus. Each card shifts only
   its own 322x74 area. Stagger from the edge nearest the new focus. */
SEC(16) static void turn(U dt,int changed){
    int rev=S->direction<0;
    for(int k=0;k<3;k++){
        int delay=(rev?2-k:k)*16;
        // Give large images a gentler launch than a 6-pixel cursor.
        int p0=cap((int)dt-delay,0,208)*ONE/208;
        int q=((((p0*p0+2048)>>12)*(3*ONE-2*p0))+2048)>>12;
        int off=(322*q+2048)>>12,prev=S->row_offset[k],step=off-prev;
        if(!changed&&step<=0)continue;
        int row=76+80*k;
        H *p=ATX(21,row),*next=S->slide+(row-73)*W+21;
        if(changed){
            // One unused row of the RGB565 canvas serves as swap space.
            H *tmp=ATX(0,631);
            for(int i=0;i<74*W;i+=W){
                CALL(0x12e88,(U)tmp,p+i,644);
                CALL(0x12e88,(U)(p+i),next+i,644);
                CALL(0x12e88,(U)(next+i),tmp,644);
            }
        }
        if(step<=0)continue;
        S->row_offset[k]=off;
        for(int j=0;j<74;j++,p+=W,next+=W){
            if(off==322)CALL(0x12e88,(U)p,next,644);
            else{
                CALL(0x12bf4,(U)(rev?p+step:p),rev?p:p+step,2*(322-step));
                CALL(0x12e88,(U)(rev?p:p+322-step),next+(rev?322-off:prev),2*step);
            }
        }
        damage(21,row,322,74);
    }
}
SEC(12) static void rail(U n,int changed,int first){
    int home=n==TOTAL,size=home?15:31;
    U now=clockms();
    if(changed){
        S->oldy=S->y;
        S->target=home?335:113+(n%3)*80;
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
    size=cap(size,0,354-y);
    box(10,72,11,284,BG);
    box(12,76,1,277,EDGE);
    box(10,y-size,5,size*2+1,ACCENT);
    for(int k=0;k<6;k++)box(15+k,y-5+k,1,11-2*k,ACCENT);
    S->y=y;
    if(!changed)damage(10,72,11,284);
    if(!home&&!S->direction){
        int a=148+80*(n%3);
        box(21,a,1+(321*phase>>12),2,ACCENT);
        if(!changed)damage(21,a,322,2);
    }
}
SEC(12) static void device(int f){
    head(2,2);
    put(A_SEAL,192,154,SHADE,BG);
    put(A_EPASS,18,110,TEXT,BG);put(A_CPU+(S->ram==64?1:S->ram==32?0:2),20,149,LABEL,BG);
    line("RHODES ISLAND   /   EPASS",20,188,219,SOFT,BG,0);
    for(int i=0;i<6;i++){
        int y=246+i*45;
        box(18,y-22,324,1,EDGE);put(A_DIAG+i,21,y,SOFT,BG);
        if(i<3)put(A_DEV+i,-340,y,TEXT,BG);
        if(i==3){
            char msg[9];
            for(int j=0;j<8;j++)msg[j]="0123456789ABCDEF"[(S->crc>>(28-4*j))&15];
            msg[8]=0;line(msg,284,y,344,TEXT,BG,0);
        }
        if(i>=4)put(A_STATUS+(i==4?!!AT(0x24b590):2+ECO),-340,y,TEXT,BG);
    }
    put(A_WARN,18,520,SOFT,BG);
    for(int i=0;i<2;i++){
        int x=14+i*169;
        U b=i==f?(i?PAPER:ALERT):CELL;
        box(x,547,163,45,b);if(i==f)box(x,547,6,45,i?ACCENT:INK);put(A_DIAG+6+i,441+x,568,i==f?INK:TEXT,b);
    }
    hints(619,0,1,2);
}
SEC(13) static void files(U tab,U sel,U edit){
    U count=CALL(0x89f7c,tab);
    U begin=sel<count?sel/9*9:0;
    head(5,4);
    counter(sel<count?sel+1:0,count);
    line((char*)CALL(0x60a08,AT(0x24b5cc)),18,91,342,LABEL,BG,0);
    for(int j=0;j<9&&begin+j<count;j++){
        int y=113+51*j,i=begin+j;
        U b=i==sel?PAPER:CELL;
        box(15,y,330,47,b);if(i==sel)box(15,y,6,47,ACCENT);
        char *p=(char*)CALL(0x89e84,tab,i,0);
        if(!p)continue;
        int sym=(B)*p==0xef&&p[1]&&p[2];
        line(!i?"UP":sym&&(B)p[2]==0xbb?"DIR":"FILE",27,y+22,70,i==sel?DARK:LABEL,b,0);
        if(i)line(p+(sym?3:0),76,y+22,338,i==sel?INK:TEXT,b,0);
        else put(A_DIAG+8,76,y+22,i==sel?INK:TEXT,b);
    }
    if(edit)hints(619,12,13,14);else hints(619,15,16,2);
}
SEC(13) static void warning(void){
    box(0,0,6,104,ALERT);
    // The independent LVGL meter occupies x=257..344 on every warning.
    int right=METER_X-12;
    int title_end=right-mask(A_HINT+2).w-12;
    line((char*)((U(*)(void))0x1d490)(),18,22,title_end,ALERT,BG,1);
    put(A_HINT+2,-right,22,SOFT,BG);
    const B *p=(B*)((U(*)(void))0x1d53c)();
    for(int j=0;j<2&&*p;j++){
        line((char*)p,18,55+21*j,342,TEXT,BG,0);
        int w=0;
        while(*p&&*p!='\n'){
            int bytes=*p<128?1:*p<224?2:*p<240?3:4;
            w+=bytes==1?mask(A_ASCII+cap(*p,32,126)-32).w:16;
            if(w>324)break;
            while(bytes--&&*p)p++;
        }
        if(*p=='\n')p++;
    }
}
SEC(13) static void empty(void){
    head(4,4);
    put(A_SEAL,108,216,EDGE,BG);put(A_STATUS+4,540,354,TEXT,BG);
    put(A_WARN+1,540,402,SOFT,BG);
    box(16,601,328,1,EDGE);put(A_HINT+2,-343,619,SOFT,BG);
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
        put(A_ITEM+i,20,y,SOFT,b);put(A_DETAIL+i+(i<2?(S->ram==64?5:S->ram==32?0:7):(i==3&&AT(0x24b590))),-340,y,TEXT,b);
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
    U view=S->view[3];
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
        int old[4]={59,a,300,a};
        CALL(0x37ec0,view,old);
    }
    if(progress<100){
        box(59,y,242,1,ACCENT);
        int area[4]={59,y,300,y};
        CALL(0x37ec0,view,area);
    }
    S->y=y;
    box(19,593,322,4,EDGE);box(19,593,322*progress/100,4,ACCENT);
    char s[8];char *last=number(s,progress,1);*last++='%';*last=0;
    box(308,604,40,24,bg0);
    line(s,340-(last-s)*7,616,346,LABEL,bg0,0);
    int footer[4]={19,593,347,628};
    CALL(0x37ec0,view,footer);
}
SEC(14) int init_panel(void){
    if(!S->font)return 0;
    if(S->fb)return 1;
    select_colors();
    H *p=(H*)CALL(0x12e94,W*HGT*2);
    if(!p)return 0;
    S->fb=p;
    S->thumbs=(H*)CALL(0x12e94,TH*6);
    S->last=~0U;
    U *d=S->desc;
    d[0]=0x1219;d[1]=W+(HGT<<16);d[2]=W*2;
    d[3]=W*HGT*2;d[4]=(U)p;
    return 1;
}
SEC(14) U panel_image(U scene){
    if(S->view[scene])return S->view[scene];
    // The top layer exists as soon as LVGL creates the display. Keep
    // authorization visible across the subsequent screen creation calls.
    U o=scene==3?((U(*)(void))0x46540)():O(scene);
    if(!o)return 0;
    U image=CALL(0x7501c,o);
    if(!image)return 0;
    CALL(0x33374,image,16|2);
    CALL(0x75e90,image,S->desc);
    CALL(0x36ca4,image,1);
    CALL(0x368a0,image,0,0);
    S->view[scene]=image;
    return image;
}
SEC(15) static int slot(U f,U first,U last,int other){
    for(U i=first;i<=last;i++)if(f==O(i))return i-first;
    return other;
}
// This image is an opaque RGB565 canvas. Start the normal LVGL refresh at
// it when it covers the dirty area. LVGL still draws later siblings and the
// two overlay layers, synchronizes its buffers, and calls the DRM driver.
SEC(14) U panel_cover(U area,U screen){
    U scene=SCENE;
    if((scene==0||scene==1||scene==6)&&S->fb&&S->last==scene&&screen==O(scene)){
        U image=S->view[scene];
        if(image&&!CALL(0x330a4,image,1)&&CALL(0x57b68,area,image+0x14,0))
            return image;
    }
    return CALL(0x41f04,area,screen);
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
    }else if(scene==6&&pos<3&&((AT(CFG+28)^S->mode)&(1u<<pos))){
        kind=SWITCH;
        to=((AT(CFG+28)>>pos)&1)*256;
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
        damage(68,311,222,13);
    }else{
        int y=row_y(pos);
        toggle(y,1,S->to?DARK:OFF,S->current);
        damage(296,y+15,35,16);
    }
}
/* Follow the focused row in the clear gutter. Like the roster, commit
   the selection on key-down and retarget from the last visible cursor. */
SEC(0) static void guide(U scene,U pos,int phase,int update){
    int row=scene?row_y(pos):76+66*(pos%5);
    int h=scene?44:60,cy=row+h/2,ext=h/2-3;
    int y=S->origin+(((cy-S->origin)*phase+2048)>>12);
    int len=1+((329*phase)>>12);
    S->cursor=y;
    box(3,70,11,scene?530:340,BG);
    box(6,74,1,scene?522:324,EDGE);
    box(4,y-ext,5,2*ext+1,ACCENT);
    for(int k=0;k<5;k++)box(9+k,y-4+k,1,9-2*k,ACCENT);
    box(15,row+h-2,len,2,ACCENT);
    if(update){
        damage(3,70,11,scene?530:340);
        damage(15,row+h-2,330,2);
    }
}
/* Slide the already rasterized cards into their gutters, staggering from
   the leading edge. The canvas is shared with video UI; no second image. */
SEC(9) static void nudge(int x,int y,int w,int h,int delta,int update){
    H *p=ATX(x,y);
    for(int j=0;j<h;j++,p+=W)CALL(0x12bf4,(U)(p+delta),p,w*2);
    if(delta>0)box(x,y,delta,h,BG);
    else box(x+w+delta,y,-delta,h,BG);
    if(update)damage(2,y,356,h);
}
SEC(11) static void bring(U scene,U pos,int first){
    U dt=first?0:clockms()-S->start;
    int n=scene?11:cap((int)S->app_count-pos/5*5,0,5);
    int delay=scene?8:16;
    for(int j=0;j<n;j++){
        int t=delay*(S->reverse?n-1-j:j);
        int step=ease(dt<t?0:dt-t,176);
        int dx=((ONE-step)*12+2048)>>12;
        if(S->reverse)dx=-dx;
        int old=first?0:S->shift[j];
        if(dx!=old){
            S->shift[j]=dx;
            nudge((scene?14:15)+old,scene?row_y(j):76+j*66,scene?332:330,scene?44:60,dx-old,!first);
        }
    }
    if(dt>=176+(n-1)*delay){
        S->active=0;
        guide(scene,pos,ONE,1);
    }
}

SEC(15) void render(U force){
    U scene=SCENE;
    if(scene>=8||scene==3||!O(scene)||!init_panel())return;
    U page=0,edit=0,pos=0,arg=0;
    U obj=(scene==0||scene==2||scene==6)?CALL(0x31e04,GRP):0;
    if(scene==4&&AT(0x24b708))return;
    if(scene==0||scene==5||scene==6)edit=CALL(0x32140,GRP);
    switch(scene){
        case 0:
            page=S->app_page;
            pos=page?S->app_ix:S->app_focus?8:slot(obj,8,15,0);
            arg=page?S->app_error:CFGI(0);
            break;
        case 1:pos=AT(G+64);page=AT(G+72);arg=CURRENT;break;
        case 2:pos=slot(obj,31,32,1);break;
        case 5:
            if(!AT(0x24b5cc))return;
            page=CALL(0x60a7c,AT(0x24b5cc));
            if(!page)return;
            pos=AT(page+0x44);arg=CALL(0x89f7c,page);break;
        case 6:
            pos=slot(obj,43,48,obj==S->keybutton?6:obj==O(49)?10:obj==S->color_key?8:obj==S->light_key&&obj?9:7);
            if(pos==8||pos==9){edit=S->picker!=0;arg=S->theme+S->picker*4;}
            if(pos>=3&&pos<=5)arg=CALL(0x73ac4,obj);
            if(S->page){pos=S->focus;edit=S->edit;arg=S->set.word;page=1+S->message;}
            break;
        case 7:arg=AT(0x24b680);break;
    }
    U token=pos*2+edit;
    int changed=force||scene!=S->last||token!=S->token||arg!=S->option||page!=S->sub||AT(CFG+28)!=S->mode;
    if(!changed){
        if(S->active==ENTER)bring(scene,pos,0);
        else if(scene==1&&S->active)rail(pos,0,0);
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
            S->mode==AT(CFG+28)&&((scene==0&&(!page||(!arg&&!S->option&&(S->token>>1)/5==pos/5)))||
            (scene==1&&!S->direction&&S->option==arg&&S->last_count==TOTAL)||
            (scene==6&&(page||!edit)));
        if(!force&&scene==6&&S->last==6&&page&&S->sub&&
           (pos!=3||arg==S->option)&&S->mode==AT(CFG+28))partial=1;
        /* While a dropdown is open only the old and new choices change.
         * The dot matrix behind the dialog remains static. */
        if(!force&&scene==6&&edit&&!page&&pos>=3&&pos<=5&&S->last==6&&
           !S->sub&&S->token==token&&S->mode==AT(CFG+28))partial=2;
        int list=(!scene&&page&&S->app_count)||(scene==6&&!page&&!edit);
        int entry=list&&!ECO&&(scene!=S->last||(!scene&&(S->sub!=page||pos/5!=(S->token>>1)/5)));
        if(S->active==ENTER||(scene==6&&!page&&pos==9&&S->option!=arg))partial=0;
        sync_meter();
        U image=panel_image(scene);
        if(!image)return;
        if(scene==6&&edit&&pos>=3&&pos<=5&&!S->page){
            U list=CALL(0x73944,obj);
            if(list&&partial!=2)CALL(0x3e2d0,list,0,0);
        }
        if(scene==1)begin_turn(!force&&S->last==1&&S->sub!=page,page);
        else {
            if(scene==6&&!page&&!edit&&pos<3&&!force&&S->last==6&&!S->sub&&
               token==S->token&&(S->mode^AT(CFG+28))==(1u<<pos))partial=1;
            start_motion(scene,pos,edit,arg,partial);
        }
        if(!partial)box(0,0,360,scene==0?450:scene==1?390:scene==7?104:scene==6&&page?348:640,BG);
        switch(scene){
            case 0:if(page)app_list(partial);else menu(pos,edit,partial);break;
            case 1:roster(pos,page,partial);S->last_count=TOTAL;break;
            case 2:device(pos);break;
            case 4:empty();break;
            case 5:files(page,pos,edit);break;
            case 6:if(page)calibration(partial);else settings(pos,edit,arg,partial);break;
            case 7:warning();break;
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
        if(!partial)CALL(0x38014,image);
    }
    if(scene==1)rail(pos,1,force||S->last!=1||page!=S->sub);
    if((!force||S->active==ENTER)&&(scene==6||scene==1||scene==0)){
        S->dirty=1;
        S->first_slide=scene==1?S->direction!=0:S->active!=0;
    }
    S->last=scene;S->token=token;S->option=arg;S->sub=page;S->mode=AT(CFG+28);
}
