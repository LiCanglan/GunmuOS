#include "core.h"
#include "sizes.h"
#define MAGIC 0x56
static void print(const char *s){ if(S->terminal) CALL(0x1302c,(U)s,S->terminal); }
SEC(0) void banner(const char *original,U tty){
    S->terminal=tty;
    print("\033[36;1m\n // P R T S        RHODES ISLAND  /  6.1\n"
          " ------------------------------------------\n\033[0m");
    CALL(0x1302c,(U)original,tty);
    print("\033[36m [01]  TYPEFACE  /  MOUNTING ...\033[0m\n");
}
/* Read only one deflate member out of the original fixed-size ELF slots.
   The last slot can contain only a prefix of a member. No global staging
   buffer survives a successful load. */
SEC(13) static int inflate_page(B *dst,U len,U id){
    U skip=offsets[id],size=offsets[id+1]-skip;
    B *data=(B*)CALL(0x12e94,size);
    if(!data)return 0;
    U n=0;
    for(U p=FONT_BASE;p<END_FONT&&n<size;p+=4096){
        U count=AT(p);
        if(!count||count>4092)break;
        if(skip>=count){skip-=count;continue;}
        U part=count-skip;
        if(part>size-n)part=size-n;
        CALL(0x12e88,(U)(data+n),p+4+skip,part);
        n+=part;skip=0;
    }
    int ok=n==size && CALL(0x2aa08,(U)dst,len,data,size)==len;
    CALL(0x129b4,(U)data);
    return ok;
}
SEC(0) int init_font(void){
    B *dst=(B*)CALL(0x12e94,GLYPH_SIZE);
    if(!dst)return 0;
    if(!inflate_page(dst+MAP_OFFSET,GLYPH_SIZE-MAP_OFFSET,0) ||
        CALL(0x12918,(U)S->glyph_lock,0)){
        CALL(0x129b4,(U)dst);
        return 0;
    }
    S->pending=(1u<<PAGE_COUNT)-1;
    S->font=dst;
    return 1;
}
SEC(13) B *glyph_bitmap(U i){
    if(i>=MAP_OFFSET/32 || !S->font)return 0;
    U off=i*32;
    U page=off/PAGE_STRIDE,bit=1u<<page;
    if(S->pending&bit){
        U from=page*PAGE_STRIDE;
        U length=MAP_OFFSET-from;
        if(length>PAGE_STRIDE)length=PAGE_STRIDE;
        CALL(0x1290c,(U)S->glyph_lock);
        if((S->pending&bit)&&inflate_page(S->font+from,length,page+1))
            S->pending&=~bit;
        CALL(0x13068,(U)S->glyph_lock);
        if(S->pending&bit)return 0;
    }
    return S->font+off;
}
/* MemTotal is managed DDR (including CMA), not free pages or NAND.
 * Kernel-reserved pages leave ~24 / 56 MiB on the two original boards.
 * Keep unknown sizes conservative and never infer them from current load. */
SEC(10) U ram_profile(void){
    char line[64];
    U f=CALL(0x12fcc,(U)"/proc/meminfo","rb");
    if(!f)return 0;
    U n=CALL(0x12ccc,(U)line,1,sizeof(line),f);
    CALL(0x12ee8,f);
    if(n<14)return 0;
    U i=0;
    for(;i<9;i++)if(line[i]!="MemTotal:"[i])return 0;
    while(i<n && (line[i]==' ' || line[i]=='\t'))i++;
    U kb=0;
    while(i<n && (U)(line[i]-'0')<10){
        kb=kb*10+(line[i++]-'0');
        if(kb>65536)return 0;
    }
    while(i<n && (line[i]==' ' || line[i]=='\t'))i++;
    if(i+2>=n || line[i]!='k' || line[i+1]!='B' || line[i+2]!='\n')return 0;
    if(kb>=16384 && kb<=32768)return 32;
    if(kb>=40960 && kb<=65536)return 64;
    return 0;
}
SEC(10) U usb_mode(U mode){
    static const char *const cmd[]={
        "sh /opt/eco/usb mtp &", "sh /opt/eco/usb serial &",
        "sh /opt/eco/usb rndis &", "sh /opt/eco/usb none &",
        "sh /opt/eco/usb web &"};
    return CALL(0x12c3c,(U)cmd[mode<5?mode:3]);
}
SEC(0) void startup(U delay){
    U ram=ram_profile();
    S->ram=ram;
    print(ram==64?" [OK]  F1C200S  /  64 MiB DDR\n":ram==32?" [OK]  F1C100S  /  32 MiB DDR\n":" [--]  DDR  /  LOW MEMORY PROFILE\n");
    int ok=init_font();
    /* Warm all CJK blocks on the 64 MiB unit. Failed pages remain lazy. */
    if(ok && ram==64)
        for(U i=0;i<MAP_OFFSET;i+=PAGE_STRIDE)
            if(!glyph_bitmap(i/32))break;
    print(ok?"\033[36m [OK]  GLYPHS    /  CJK + EXT.A\033[0m\n":" [!!]  FONT LOAD FAILED\n");
    Tune t={.magic=MAGIC};
    U f=CALL(0x12fcc,(U)CONFIG,"rb");
    if(f){
        Tune tmp;
        if(CALL(0x12ccc,(U)&tmp,4,1,f)==1 && tmp.magic==MAGIC &&
            (unsigned)(tmp.sharp+5)<=10 && (unsigned)(tmp.level+10)<=20 &&
            (unsigned)(tmp.temp+6)<=12)t=tmp;
        CALL(0x12ee8,f);
    }
    S->set.word=t.word;
    S->saved.word=t.word;
    load_theme();
    print("\033[36m [02]  DISPLAY   /  PROFILE READY\n");
    print(" [03]  STORAGE   /  ");
    print(AT(0x24b590)?"FLASH + SD\n":"FLASH\n");
    print(" ------------------------------------------\n"
          "\033[37;1m AUTHORIZATION     /    OPERATOR\n\033[0m");
}
/* Keep the original 14 px font and the original metrics for built-in 24 px
 * labels. New names and missing glyphs use 16x16 Unicode bitmaps. */
int index_of(U cp){
    if(cp>=0x3400 && cp<0x4dc0)return cp-0x3400;
    if(cp>=0x4e00 && cp<0xa000)return cp-0x4e00+6592;
    if(cp>=0x20 && cp<0x100)return cp-0x20+27584;
    if(cp>=0x3000&&cp<0x3100)return cp-0x3000+27808;
    if(cp>=0xff00&&cp<0xfff0)return cp-0xff00+28064;
    if(cp>=0x2000&&cp<0x2300)return cp-0x2000+28304;
    return -1;
}
SEC(1) U glyph_info(U font,U* desc,U cp,U next){
    int heavy=font==HEAVY;
    U found=CALL(0x4dc98,font,desc,cp,next);
    if(!heavy && found)return 1;
    if(!S->font){
        if(!heavy)return 0;
        if(CALL(0x4dc98,REG,desc,cp,next)){desc[7]|=0x20000000;return 1;}
        return 0;
    }
    if(heavy && found && desc[7]<3694){
        U offset=((U*)(S->font+MAP_OFFSET))[desc[7]];
        if(offset){desc[7]=0x40000000|offset; return 1;}
    }
    int k=index_of(cp);
    if(k<0){
        if(!heavy || !CALL(0x4dc98,REG,desc,cp,next))return 0;
        desc[7]|=0x20000000;return 1;
    }
    H *m=(H*)desc;
    m[2]=m[3]=(cp<256 ? 8:16);
    m[4]=16;
    m[5]=0;m[6]=heavy?-2:-4;m[7]=0;
    if(heavy){m[2]=m[3]=cp<256?12:24;m[4]=24;m[6]=-5;}
    desc[4]=1;desc[5]&=~1U;
    desc[7]=0x80000000|k;
    return 1;
}
SEC(1) U glyph_image(U* d,U buf){
    U id=d[7],format=id>>29;
    if(!format)return CALL(0x4d888,(U)d,buf);
    if(format==1){
        U before=d[0];d[0]=REG;d[7]=id&0x1fffffff;
        U ret=CALL(0x4d888,(U)d,buf);
        d[0]=before;d[7]=id;return ret;
    }
    if(!S->font)return 0;
    const B* src=format==2?S->font+(id&0x1fffffff):glyph_bitmap(id&0x1fffffff);
    if(!src)return 0;
    if(d[5]&2)return format==2?(U)src:0;
    H *m=(H*)d;
    int w=m[3],h=m[4];
    if(!buf||!w||!h)return 0;
    B *dst=(B*)AT(buf+16);
    U stride=CALL(0x47554,w,14);
    if(format!=2 && h==24){
        /* Three destination samples per two source pixels. Interpolate the
         * middle coverage in each dimension, without floating point. */
        for(int y=0;y<16;y+=2){
            B *a=dst,*b=dst+stride,*c=dst+2*stride;
            for(int x=0;x<w;x+=3){
                int k=(x*171)>>8;
                for(int r=0;r<2;r++){
                    B *target=r?c:a;
                    int pair=(src[2*(y+r)+(k>>3)]>>(6-(k&7)))&3;
                    target[x]=pair&2?255:0;
                    target[x+2]=pair&1?255:0;
                    target[x+1]=(target[x]+target[x+2]+1)>>1;
                }
                for(int u=x;u<x+3;u++)b[u]=(a[u]+c[u]+1)>>1;
            }
            dst+=3*stride;
        }
        return buf;
    }
    int j=0;
    for(int y=0;y<h;y++,dst+=stride){
        if(format==2){
            for(int x=0;x<w;x++,j++){
                unsigned b=src[j>>1];
                dst[x]=((j&1)?(b&15):(b>>4))*17;
            }
        }else{
            int row=h==24?(y*171>>8):y;
            unsigned bits=src[2*row]*256+src[2*row+1];
            for(int x=0;x<w;x++){
                unsigned u=h==24?(x*171>>8):x;
                dst[x]=(bits & (0x8000>>u))?255:0;
            }
        }
    }
    return buf;
}
