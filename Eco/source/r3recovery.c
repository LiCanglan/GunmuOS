/* Recovery for a failed DRM start. No GEM, ION, libc, timer or network. */
/* Linux ARM EABI fbdev ioctl prefixes with spare tail space. */
#define FBIOGET_VSCREENINFO 0x4600
#define FBIOGET_FSCREENINFO 0x4602
struct fb_var_screeninfo { unsigned xres,yres,xv,yv,xoffset,yoffset,bits_per_pixel,rest[64]; };
struct fb_fix_screeninfo { char id[16]; unsigned start,smem_len,type,type_aux,visual; unsigned short xs,ys,ysw,pad; unsigned line_length,rest[32]; };
#include "r2font.h"
typedef unsigned U;
static int call(int n,int a,int b,int c) {
 register int r0 asm("r0")=a;
 register int r1 asm("r1")=b;
 register int r2 asm("r2")=c;
 register int r7 asm("r7")=n;
 asm volatile("svc #0":"+r"(r0):"r"(r1),"r"(r2),"r"(r7):"memory","cc");
 return r0;
}
static int openfile(char *p,int flags){return call(5,(int)p,flags,0);}
static int show(int fd,int clear){
 struct fb_var_screeninfo v;
 struct fb_fix_screeninfo f;
 U line[384];
 if(fd<0||call(54,fd,FBIOGET_VSCREENINFO,(int)&v)||call(54,fd,FBIOGET_FSCREENINFO,(int)&f))return -1;
 int bpp=v.bits_per_pixel==16?2:4;
 if((v.bits_per_pixel!=32&&v.bits_per_pixel!=16)||v.xres<360||v.xres>384||v.yres!=640||v.xoffset||v.yoffset||f.line_length!=v.xres*bpp||f.smem_len<640*f.line_length)return -1;
 if(call(19,fd,0,0)!=0)return -1;
 for(U j=0;j<640;j++){
    for(U i=0;i<v.xres;i++){
        U x=v.xres-1-i,y=639-j;
        U c=0xff000000;
        if(!clear){
            c=0xff0c141b;
            if(x>=v.xres/2-112 && x<v.xres/2+112){
                U a=x-(v.xres/2-112);
                if(y==270||y==271)c=0xffffcb32;
                if(y>=282&&y<362){
                    U k=(y-282)*224+a;
                    if(bits[k/8]&(128>>(k&7)))c=y<322?0xfff5fbff:0xffffcb32;
                }
            }
        }
        if(bpp==4)line[i]=c;
        else ((unsigned short *)line)[i]=((c>>8)&0xf800)|((c>>5)&0x7e0)|((c>>3)&31);
    }
    if(call(4,fd,(int)line,f.line_length)!=(int)f.line_length)return -1;
 }
 return 0;
}
struct slot {int fd; short events,revents;};
struct event {U sec,usec;unsigned short type,code;int value;};
static int run(void){
 static char dev[]="/dev/input/event0";
 struct slot p[10];
 int n=0,armed=-1;
 int fb=openfile("/dev/fb0",2);
 if(show(fb,0))return 2;
 for(int i=0;i<10;i++){
    dev[sizeof(dev)-2]='0'+i;
    int fd=openfile(dev,0x800);
    if(fd>=0)p[n++]=(struct slot){fd,1,0};
 }
 while(n){
    int r=call(168,(int)p,n,-1);
    if(r==-4)continue;
    if(r<1)return 3;
    for(int i=0;i<n;i++){
        if(p[i].revents&0x38)return 4;
        if(!(p[i].revents&1))continue;
        struct event e;
        while(call(3,p[i].fd,(int)&e,sizeof e)==sizeof e){
            if(e.type!=1||e.code!=4)continue;
            if(e.value==1)armed=i;
            if(!e.value && armed==i){
                show(fb,1);
                return 0;
            }
        }
    }
 }
 return 5;
}
void _start(void){
 int rc=run();
 call(248,rc,0,0);
 __builtin_unreachable();
}