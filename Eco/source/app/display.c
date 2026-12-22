#include "core.h"

/* The pinned ARM binary uses 7 words per surface:
 * width,height,switch state,GEM handle,map length,map,FB id.
 * The stock allocator never copied the handle and length out of CREATE_DUMB.
 * Keep the live video handoff word at [2] untouched while in use. */
#define D 0x25e700
#define V 0x250448
#define UI 0x25eca4
#define OVER 0x253db8
#define BADMAP (~0U)

/* A half-built display already has threads. Do not fall into main's normal
 * teardown of uninitialized queues. Exit this player only. The kernel drops
 * its remaining descriptors, mappings and threads before wait() returns. */
__attribute__((noreturn,naked)) void retry_player(void){
    __asm__ volatile("mov r0,#75\nmov r7,#248\nsvc #0\nudf #0");
}
SEC(6) void drop_surface(U d,U *b){
    U fd=AT(d);
    if(b[6])CALL(0x12dd4,fd,b[6]);
    if(b[5]&&b[5]!=BADMAP&&b[4])CALL(0x12eb8,b[5],b[4]);
    if(b[3])CALL(0x12d80,fd,0xc00464b4,b+3);
    CALL(0x12b34,(U)b,0,28);
}
SEC(6) int try_surface(U d,U layer,U *b){
    int rc=CALL(0x15e08,d,layer,b);
    if(rc==0 && b[5] && b[5]!=BADMAP && b[6] && b[3] &&
        b[4]>=(layer==0?0x5a000:layer==1?0xe1000:0x70800))return 0;
    drop_surface(d,b);
    return -1;
}
SEC(6) int required_surface(U d,U layer,U *b){
    for(int i=0;i<4;i++){
        if(i)CALL(0x12ed0,50000U<<(i-1));
        if(!try_surface(d,layer,b))return 0;
    }
    retry_player();
}
SEC(6) void start_display(U d){
    if(CALL(0x15a5c,d))retry_player();
}
SEC(6) void start_layer(U d,U layer,U w,U h,U fmt){
    if(CALL(0x15c60,d,layer,w,h,fmt))retry_player();
}
SEC(6) int set_plane(U d,U layer,U x,U y,U *b){
    for(int i=0;i<3;i++){
        if(i)CALL(0x12ed0,20000);
        if((int)CALL(0x161c4,d,layer,x,y,b)>=0)return 0;
    }
    retry_player();
}
/* Stop each producer while the display worker still returns buffers.
 * Once the final frame has retired, join the consumer before releasing
 * queues, mappings, objects or the DRM file. */
SEC(0) void close_display(U d){
    AT(d+0x54c)=0;
    CALL(0x12a38,AT(d+0x548),0);
    CALL(0x158a0,d);
    drop_surface(d,(U*)(UI+0x10));
    drop_surface(d,(U*)(UI+0x2c));
    drop_surface(d,(U*)(OVER+8));
    drop_surface(d,(U*)(OVER+0x24));
    for(int k=0;k<4;k++)drop_surface(d,S->ring[k].drm);
    drop_surface(d,(U*)V);
    for(int i=0;i<4;i++)CALL(0x15d20,d,i);
    CALL(0x12dc8,AT(d+4));
    CALL(0x12c00,AT(d+12));
    CALL(0x129c0,AT(d+8));
    CALL(0x12ba0,AT(d));
}
SEC(0) void stop_ui(U ui){
    AT(ui+0x118)=0;
    CALL(0x12a38,AT(ui+0x114),0);
    CALL(0x16524,ui+0x88);
    ((void(*)(void))0x1d46c)();
    ((void(*)(void))0x1d334)();
}
/* Install the video plane once per player process, after the decoder
 * has negotiated the sample and reset the display cache, before the
 * first thread can queue a picture. Never remount a blank on a clip cut. */
SEC(0) U before_decode(U lock){
    if(!S->video_ready){
        ((void(*)(void))0x13638)();
        S->video_ready=1;
    }
    return CALL(0x12d08,lock);
}
SEC(0) void prime_video(U *item){
    if(S->video_ready!=1||!item[2]||!item[3])return;
    U p=AT(V+20);
    if(!p||p==BADMAP)return;
    /* The boot surface remains the KMS plane's backing store. Give it
       real content as well, so reapplying a modeset cannot restore black. */
    CALL(0x12e88,p,item[2],0x3c000);
    CALL(0x12e88,p+0x3c000,item[3],0x1e000);
    S->video_ready=2;
}
/* Only the decoder knows whether its stream buffer was allocated.
 * A failed InitializeVideoDecoder must return to the stock unwind path
 * before a new parser, ION adapter and decoder are created. */
SEC(0) int init_decoder(U decoder,U stream,U config){
    if(S->retry_size)AT(config+0x3c)=S->retry_size;
    int rc=CALL(0x12b58,decoder,stream,config);
    S->init_failed=rc!=0;
    return rc;
}
SEC(0) int play_checked(U mp,U path){
    if(!S->first_wait)S->first_wait=1;
    U size=0;
    int status;
    for(U attempt=0;;attempt++){
        S->init_failed=0;
        S->retry_size=size;
        status=CALL(0x17184,mp,path);
        S->retry_size=0;
        if(!status || !mp || !path || AT(mp+0x3940) || !AT(0x24b4ac))break;
        if(S->ram==32 && S->init_failed){
            if(attempt>=2 || AT(mp) || AT(mp+4) || AT(mp+0x36f0))break;
            size=attempt?0x40000:0x80000;
        }else if(attempt)break;
        CALL(0x12ed0,attempt?220000:120000);
        if(!AT(0x24b4ac) || AT(mp+0x3940))break;
    }
    return status;
}

/* Runs under the stock tick's settings lock in the no-request branch.
 * Let transitions finish. Request one fresh start only if no usable frame
 * has ever arrived. Do not affect manual selection, a paused menu or
 * ordinary loop cuts. There is no new timer and no repeated retry loop. */
SEC(16) void first_frame_tick(void){
    if(AT(CFG+24)==4 && !AT(P+4) && AT(0x24b4ac) &&
       !CALL(0x12d38,(U)"/tmp/eco.refresh",0)){
        CALL(0x1d5e8,0);return;
    }
    U wait=S->first_wait;
    if(!wait || wait>=5 || S->video_ready==2 || !AT(0x24b4ac) || AT(P+4))return;
    U index=AT(P+0x3a00c);
    if(index>=AT(P+0x3a008) || index>=128 || !((U(*)(void))0x1cdf4)())return;
    S->first_wait=wait+1;
    if(wait==4 && S->video_ready!=2 && !AT(P+4) && AT(0x24b4ac))
        CALL(0x13b74,P,index);
}
