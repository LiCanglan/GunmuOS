/* A 10 x 16 impression of the most recent tiled Cedrus image.
 * Single decoder task on ARM926. Publish after the last store, never
 * keep DMA pointers and never filter the scanout or the moving video. */
static U samples[2][16][10];
static volatile U published;
static inline U mb_offset(U x,U y,U stride){
    return (y&~31u)*stride+(x&~31u)*32+(y&31)*32+(x&31);
}
void gm_frost_sample(const B *lum,const B *uv,U w,U h){
    if(!lum||!uv||w<10||h<16||w>4096||h>4096)return;
    U seq=published+1,stride=(w+31)&~31u;
    for(U j=0;j<16;j++){
        U y=((2*j+1)*h)>>5;
        for(U i=0;i<10;i++){
            U x=((2*i+1)*w)/20;
            const B *ch=uv+mb_offset(x&~1u,y>>1,stride);
            int l=lum[mb_offset(x,y,stride)],u=ch[0]-128,v=ch[1]-128;
            int r=l+((359*v)>>8),g=l-((88*u+183*v)>>8),b=l+((454*u)>>8);
            samples[seq&1][j][i]=(cap(r,0,255)<<16)|(cap(g,0,255)<<8)|cap(b,0,255);
        }
    }
    __asm__ volatile("":::"memory");
    published=seq;
}
static inline U mix256(U a,U b,U t){
    U rb=((a&0xff00ff)*(256-t)+(b&0xff00ff)*t)>>8;
    U g=((a&0xff00)*(256-t)+(b&0xff00)*t)>>8;
    return (rb&0xff00ff)|(g&0xff00);
}
void gm_glass_open(void){
    U seq=ECO?0:published;
    __asm__ volatile("":::"memory");
    U (*src)[10]=samples[seq&1];
    if(seq){
        for(int j=0;j<16;j++)for(int i=0;i<10;i++){
            U rb=0,g=0;
            for(int y=-1;y<=1;y++)for(int x=-1;x<=1;x++){
                U a=src[cap(j+y,0,15)][cap(i+x,0,9)];
                U shift=(!x)+(!y);
                rb+=(a&0xff00ff)<<shift;g+=(a&0xff00)<<shift;
            }
            S->mist[j][i]=((rb>>4)&0xff00ff)|((g>>4)&0xff00);
        }
        __asm__ volatile("":::"memory");
        if(published==seq)return;
    }
    // No decoder yet or Eco. A neutral diffuse wash also works with audio only.
    for(int j=0;j<16;j++)for(int i=0;i<10;i++)
        S->mist[j][i]=mix256(0xe0ebf4,0x425669,12*j+7*i);
}
#define GLASS 0x1000000u
static inline int drawer_width(void){return g.scene==6&&S->page?GM_ADJUST:GM_DRAWER;}
/* Interpolate the frozen blur at 8 x 4 resolution. The 2 x 2 ordered
 * quantizer spreads sub-LSB variation across RGB565, even in dark mode.
 * Inactive facets are painted only on damage, never on an idle tick. */
static void frost(int x,int y,int w,int h){
    const int base=0;
    int light=S->theme&2;
    U color=tone(CELL),density=light?42:53;
    for(int j=0;j<h;j+=4){
        int gy=cap(y+j-18,0,599),k=gy/40;
        U t=(gy-40*k)*256/40;
        U row[10];
        for(int i=0;i<10;i++)
            row[i]=mix256(S->mist[k][i],S->mist[k+1][i],t);
        for(int i=0;i<w;i+=8){
            int gx=cap(base+x+i-14,0,323),l=gx/36;
            U fog=mix256(row[l],row[l+1],(gx-36*l)*256/36);
            U c=mix256(color,fog,density);
            int sheen=cap(10-((i+j)>>4),0,10);
            c=mix256(c,0xffffff,sheen);
            U lo=rgb(c),hi=rgb(c+0x040204);
            U a=lo|(hi<<16),b=rgb(c+0x060306)|(rgb(c+0x020102)<<16);
            H *p=ATX(x+i,y+j);
            int cols=cap(w-i,0,8),rows=cap(h-j,0,4);
            for(int v=0;v<rows;v++,p+=W){
                U pair=v&1?b:a;
                if(cols==8&&!((x+i)&1)){
                    U *d=(U*)p;d[0]=d[1]=d[2]=d[3]=pair;
                }else for(int u=0;u<cols;u++)p[u]=pair>>((u&1)*16);
            }
        }
    }
    box(x,y,w,1,blend(CELL,light?CELL:SOFT,light?0:1320));
    box(x,y+1,1,h-1,blend(CELL,light?CELL:SOFT,light?0:800));
    box(x,y+h-1,w,1,light?EDGE:SURFACE);
}
static U panel(int x,int y,int w,int h,int on){
    if(on){box(x,y,w,h,PAPER);return PAPER;}
    frost(x,y,w,h);return GLASS;
}
/* Blend the three-bit glyph masks into the varying backdrop only where
 * needed. Solid selections and all moving labels keep the ASM fast path. */
static void glass_mask(H *p,const B *src,int w,int h,U ink){
    U c=rgb(tone(ink)),packed=(c|(c<<16))&0x07e0f81f;
    for(int j=0;j<h;j++,p+=W,src+=(w+1)>>1){
        for(int i=0;i<w;i++){
            U k=(src[i>>1]>>((i&1)?5:2))&7;
            if(!k)continue;
            if(k==7){p[i]=c;continue;}
            U d=p[i],a=k+(k>=4);
            d=(d|(d<<16))&0x07e0f81f;
            d=((d*(8-a)+packed*a)>>3)&0x07e0f81f;
            p[i]=(H)(d|(d>>16));
        }
    }
}
