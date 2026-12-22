#include "core.h"

/* Native LVGL 9 image, one allocation-free ARGB8888 strip. The first
 * sample is requested on startup. Later samples use the five-second timer. */
enum { W=88,HGT=15, ON=0xff74ff52, OFF=0xff41535e, WHITE=0xffedf5f7 };
static const B start[HGT]={6,5,5,4,3,3,2,1,0,4,4,3,3,2,2};
static const B width[HGT]={5,5,4,5,5,4,9,9,9,4,3,3,2,2,1};
SEC(2) static void paint(int n,int charging){
    U *buf=S->pixels;
    U light=S->theme&2;
    S->meter_theme=S->theme;
    U off=light?0xffadbdc6:OFF;
    for(int i=0;i<10;i++){
        U c=i<n?ON:off;
        for(int y=0;y<11;y++){
            U *row=buf+(2+y)*W+7*i+((10-y)>>1);
            row[0]=row[1]=row[2]=row[3]=c;
            if(y&1)row[0]=row[4]=c-0x7f000000;
            // Keep the fluorescent centre readable against a light surface.
            if(light&&i<n)row[0]=row[3+(y&1)]=0xff13ac59;
        }
    }
    U bolt=charging?(light?0xff00b552:ON):(n<0?off:WHITE);
    if(light&&!charging&&n>=0)bolt=(S->theme&1)?0xff007596:0xffffea28;
    for(int y=0;y<HGT;y++){
        U *row=buf+y*W+77+start[y];
        for(int x=0;x<width[y];x++)row[x]=bolt;
        if(bolt==0xffffea28&&width[y]>1)row[0]=0xff555a4d;
    }
    S->bars=n;
    S->charging=charging;
}
/* Also repaint on a theme preview or cancellation with unchanged ADC. */
SEC(2) void sync_meter(void){
    U obj=AT(0x24b5d4);
    if(obj&&S->meter_theme!=S->theme){
        paint(S->bars,S->charging);
        CALL(0x38014,obj);
    }
}
SEC(10) U meter_create(U parent){
    U image=CALL(0x7501c,parent);
    if(!image)return 0;
    /* lv_image_dsc_t. Fixed transparent pixels are zero in the BSS. */
    U *d=S->meter;
    d[0]=0x1019; d[1]=W+(HGT<<16); d[2]=4*W;
    d[3]=sizeof(S->pixels); d[4]=(U)S->pixels;
    paint(-1,0);
    CALL(0x75e90,image,d);
    CALL(0x368a0,image,METER_X,13);
    return image;
}
/* sysfs returns a decimal 12-bit sample followed by a newline.
 * Never parse an empty, partial or failed transfer. A negative result
 * bypasses BOTH the drawing and the low-voltage counter. */
SEC(10) int read_adc(int fd){
    B buf[8];
    int n=(int)CALL(0x12bb8,fd,buf,sizeof(buf));
    CALL(0x12ba0,fd);
    if(n<2||n>5||buf[n-1]!='\n')return -1;
    int value=0;
    for(int i=0;i<n-1;i++){
        U digit=buf[i]-'0';
        if(digit>9)return -1;
        value=value*10+digit;
    }
    return value<=4095?value:-1;
}
SEC(10) void meter_update(U obj,int raw){
    if(!obj)return;
    /* 2100 starts the original first nonempty band, 2400 is full,
     * and readings above 2500 denote external charging, not capacity.
     * Keep the most recent level until a genuine capacity sample arrives. */
    int charging=raw>2500;
    int n=charging?S->bars:(raw<2100?0:raw>=2400?10:1+((raw-2100)*3)/100);
    /* The simulator can supply capacity and charge independently. */
    if((U)raw>>16==0x4d54){
        charging=(raw>>8)&1;
        n=cap((raw&255)-1,-1,10);
    }
    if(n==S->bars && charging==S->charging)return;
    paint(n,charging);
    CALL(0x38014,obj);
}
