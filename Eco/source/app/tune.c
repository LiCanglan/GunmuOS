#include "core.h"
/* Decoder-thread state. The UI publishes a single aligned configuration word.
 * Do not change a Cedar reference picture, even if only chroma is changed. */
SEC(2) unsigned long long play_clock(void){
    for(int j=0;j<4;j++)S->ring[j].owner=0;
    return ((unsigned long long(*)(void))0x136ac)();
}
SEC(2) U release_frame(U item){
    for(int i=0;i<4;i++)if(S->ring[i].owner==item)S->ring[i].owner=0;
    return item;
}
SEC(2) void grad(U settings){
    Tune t={.word=settings};
    Tune old={.word=S->grade};
    if(!old.word||old.level!=t.level){
        int gain=256+((int)t.level*102+5)/10;
        for(int k=0;k<768;k++)S->ytab[k]=cap(126+(((k-256-126)*gain+128)>>8),0,255);
    }
    if(!old.word||old.sharp!=t.sharp)
        for(int k=0;k<1024;k++)S->edge[k]=(short)(((k-512)*t.sharp*13+128)>>8);
    if(!old.word||old.temp!=t.temp)for(int k=0;k<256;k++){
        S->uv[k]=cap(k-3*t.temp,0,255);
        S->uv[256+k]=cap(k+2*t.temp,0,255);
    }
    S->grade=settings;
}
SEC(3) void plane_y(B* __restrict to,const B* __restrict src,U sharp){
    const B *lut=S->ytab+256;
    const short *gain=S->edge+512;
    for(int row=0;row<640;row++,to+=384,src+=384){
        if(sharp){
            int a=src[0],b=src[1];
            to[0]=lut[a];
            // Three consecutive centres rotate the same three registers.
            // The last centre is handled before the row padding.
            int i=1;
            for(;i<357;i+=3){
                int c=src[i+1];
                to[i]=lut[b+gain[b+b-a-c]];
                a=src[i+2];
                to[i+1]=lut[c+gain[c+c-b-a]];
                b=src[i+3];
                to[i+2]=lut[a+gain[a+a-c-b]];
            }
            int c=src[359];
            to[358]=lut[b+gain[b+b-a-c]];
            b=c;
            to[359]=lut[b];
        }else{
            for(int i=0;i<360;i+=8){
                to[i]=lut[src[i]];to[i+1]=lut[src[i+1]];
                to[i+2]=lut[src[i+2]];to[i+3]=lut[src[i+3]];
                to[i+4]=lut[src[i+4]];to[i+5]=lut[src[i+5]];
                to[i+6]=lut[src[i+6]];to[i+7]=lut[src[i+7]];
            }
        }
        for(int k=360;k<384;k+=4)*(U*)(to+k)=0x10101010;
    }
}
SEC(3) void plane_uv(B* __restrict to,const B* __restrict src){
    const B *lut=S->uv;
    for(int k=0;k<384*320;k+=8){
        to[k]=lut[src[k]];to[k+1]=lut[256+src[k+1]];
        to[k+2]=lut[src[k+2]];to[k+3]=lut[256+src[k+3]];
        to[k+4]=lut[src[k+4]];to[k+5]=lut[256+src[k+5]];
        to[k+6]=lut[src[k+6]];to[k+7]=lut[256+src[k+7]];
    }
}
SEC(3) U present(U drm,U layer,U *item){
    Tune t={.word=S->set.word};
    if((t.word&0xffffff) && !layer && item[2] && item[3] && !S->disabled){
        for(int k=0;k<4;k++){
            Frame *slot=S->ring+k;
            if(slot->owner)continue;
            if(!slot->drm[5]){
                int status=try_surface(drm,0,slot->drm);
                if(status<0||!slot->drm[5]||slot->drm[5]==0xffffffff){
                    S->disabled=1;break;
                }
            }
            if(S->grade!=t.word)grad(t.word);
            B* dst=(B*)slot->drm[5];
            if(t.level||t.sharp){
                plane_y(dst,(const B*)item[2],t.sharp!=0);
                item[2]=(U)dst;
            }
            if(t.temp){
                plane_uv(dst+384*640,(const B*)item[3]);
                item[3]=(U)dst+384*640;
            }
            slot->owner=(U)item;
            break;
        }
    }
    if(!layer && S->video_ready==1)prime_video(item);
    return CALL(0x15904,drm,layer,item);
}