// One producer owns the C3 HTTPS stream. The demuxer is the only consumer.
// The writer cannot reuse the reader's slot until the consumer advances rd.
#define WINDOW 8u
#define PIECE 16384u
extern int gm_https(const char*,const char*,const char*,char*,U,char*,U,U,U*);
extern void gm_end_https(void);
static volatile U stream3,alive3,bad3,rd3,wr3,gen3,next3;
static U start3[WINDOW],size3[WINDOW];
static void producer3(void *ignored){
    (void)ignored;
    while(!cancel&&!gm_https_cancel){
        taskENTER_CRITICAL();
        U g=gen3,at=next3,w=wr3,slot=w%WINDOW;
        int idle=w-rd3>=WINDOW||(length&&at>=length);
        taskEXIT_CRITICAL();
        if(idle){vTaskDelay(pdMS_TO_TICKS(8)+1);continue;}
        U total=0;int n=-1;
        int attempts=(!w&&!at)?3:2;
        for(int i=0;i<attempts&&!cancel&&!gm_https_cancel&&g==gen3;i++){
            if(i){
                // Discard a failed TLS session and let the UART drain before redial.
                // gm_https_impl already reset_http() on transport errors.
                printf("[C3] range retry %d/%d at %u\n",i+1,attempts,at);
                for(int tick=0;tick<(i==1?6:18)&&!cancel&&!gm_https_cancel&&g==gen3;tick++)
                    vTaskDelay(pdMS_TO_TICKS(25)+1);
                if(cancel||gm_https_cancel||g!=gen3)break;
            }
            total=0;
            n=gm_https(url,"",NULL,NULL,0,(char*)cache+PIECE*slot,PIECE,at,&total);
            if(n>0)break;
        }
        taskENTER_CRITICAL();
        if(g==gen3&&!cancel){
            if(n<=0||n>(int)PIECE||at>=total||(U)n>total-at||(length&&length!=total))bad3=1;
            else{
                length=total;start3[slot]=at;size3[slot]=(U)n;
                next3=at+(U)n;wr3=w+1;
            }
        }
        taskEXIT_CRITICAL();
        if(bad3){if(!cancel&&!gm_https_cancel)printf("[C3] range failed at %u, n=%d total=%u\n",at,n,total);break;}
    }
    alive3=0;
    vTaskDelete(NULL);
}
static int begin3(void){
    rd3=wr3=next3=bad3=gen3=0;
    stream3=alive3=1;
    if(xTaskCreate(producer3,"c3video",12288,NULL,3,NULL)!=pdPASS){alive3=0;printf("[C3] no worker memory\n");return -1;}
    while(alive3&&!wr3&&!cancel&&!gm_https_cancel)vTaskDelay(1);
    return wr3&&!cancel&&!gm_https_cancel?0:-1;
}
static int read3(uint8_t*out,U n,U at){
    while(n){
        if(cancel||gm_https_cancel||bad3||!alive3)return -1;
        taskENTER_CRITICAL();
        U r=rd3,w=wr3;
        while(r!=w&&at>=start3[r%WINDOW]+size3[r%WINDOW])r++;
        rd3=r;
        U slot=r%WINDOW;
        if((r!=w&&at<start3[slot])||(r==w&&at!=next3)){
            rd3=w;next3=at;gen3++;r=w;
        }
        taskEXIT_CRITICAL();
        if(r==w){vTaskDelay(1);continue;}
        U offset=at-start3[slot],take=size3[slot]-offset;
        if(take>n)take=n;
        memcpy(out,cache+slot*PIECE+offset,take);
        out+=take;n-=take;at+=take;
    }
    return 0;
}
static void stop3(void){
    if(!stream3)return;
    cancel=gm_https_cancel=1;
    while(alive3)vTaskDelay(1);
    gm_end_https();
    stream3=0;
}
