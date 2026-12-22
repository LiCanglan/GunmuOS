/* EPM B1: little endian RGB565 strips, independent raw or PackBits runs.
 * No writes to the visible framebuffer until a complete screen is ready. */
#include <stdint.h>
#include <string.h>
typedef struct { unsigned scale, row, serial; } Cursor;
static unsigned u16(const uint8_t *p){return p[0]+(p[1]<<8);}
static int unpack_strip(Cursor *c, uint16_t *dst,const uint8_t *p,unsigned n){
    if(n<10||n>32000)return -1;
    unsigned scale=p[0],packed=p[1],start=u16(p+2),rows=u16(p+4),seq=u16(p+6);
    if(!scale||scale>4||packed>1||!rows||!seq)return -1;
    unsigned w=360/scale,h=(640+scale-1)/scale;
    if(start+rows>h || rows*w>15840)return -1;
    if(start&&(c->scale!=scale||c->row!=start||c->serial!=seq))return -1;
    p+=8;n-=8;
    if(!packed&&n!=rows*w*2)return -1;
    unsigned run=0,same=0;
    uint16_t color=0;
    for(unsigned y=start;y<start+rows;y++){
        uint16_t *out=dst+y*scale*360;
        if(scale==1&&!packed){memcpy(out,p,720);p+=720;n-=720;continue;}
        for(unsigned x=0;x<w;x++){
            if(!run){
                if(packed){
                    if(!n)return -1;
                    same=*p&128;run=1+(*p++&127);n--;
                }else run=w;
                if(same){if(n<2)return -1;color=u16(p);p+=2;n-=2;}
            }
            if(!same){if(n<2)return -1;color=u16(p);p+=2;n-=2;}
            run--;
            for(unsigned j=0;j<scale;j++)out[x*scale+j]=color;
        }
        for(unsigned j=1;j<scale&&y*scale+j<640;j++)memcpy(out+j*360,out,720);
    }
    if(n||run)return -1;
    *c=(Cursor){scale,start+rows,seq};
    if(c->row==h){c->row=0;return 1;}
    return 0;
}
