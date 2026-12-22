#include "core.h"
void render(U force);
int init_panel(void);
U panel_image(U scene);
void authorization(U count);
void scan_boot(int progress);
static inline void refresh(void){CALL(0x43914,0);}
SEC(4) U capture_crc(U path){
    return S->crc=CALL(0x1e14c,path);
}
/* Show the real scanned count before creating menus or loading icons.
   The display and its flush callback have been bound by this point. */
SEC(16) void first_panel(void){
    ((void(*)(void))0x2d590)(); // pause LVGL diagnostics before the first flush
    if(init_panel()){
        authorization(AT(P+0x3a008));
        if(panel_image(3)){
            scan_boot(50);
            refresh();
            coord(0);
            S->auth_start=clockms();
        }
    }
    ((void(*)(void))0x1c900)(); // ui_init
}
SEC(16) static void finish_panel(void){
    U image=S->view[3];
    if(!image)return;
    int last=50;
    for(int tries=0;;tries++){
        U elapsed=clockms()-S->auth_start;
        int next=elapsed>=1000||tries>=50?100:50+elapsed/20;
        if(next!=last){
            scan_boot(next);
            refresh();
            last=next;
        }
        if(next==100)break;
        CALL(0x12ed0,20000);
    }
    CALL(0x12ed0,180000);
    coord(640);
    CALL(0x3f0f4,image);
    S->view[3]=0;
}
/* Move the original first switch and its periodic timer together. Later
   key-driven switches still call the original switch_operator directly. */
SEC(16) void welcome(void){
    finish_panel();
    CALL(0x13b74,P,0);
    CALL(0x2d184,P+0x3a020,0,0,0,1000000,0,~0U,~0U,0x13d34,P);
    ((void(*)(void))0x1d21c)(); // ui_battery_init
    if(AT(0x24b5d4)){
        CALL(0x1cff4,AT(0x24b5dc));
        AT(0x24b5d8)=0; // only timed samples count towards low-battery shutoff
    }
}
SEC(4) U add_cal(U screen){
    if(!S->keybutton){
        U b=S->keybutton=CALL(0x6a888,screen);
        loc(b,23,453,316,49);
        U t=CALL(0x78024,b);
        settext(t,"屏幕校准");
        CALL(0x36cac,t,9,0,0);
    }
    CALL(0x31af4,GRP,S->keybutton);
    U sw=CALL(0x3438c,screen);
    // Keep the original 9-item LVGL fallback if the panel failed to load.
    if(!sw||!init_panel())return sw;
    if(!S->color_key){
        U b=CALL(0x6a888,screen);
        if(!b)return sw;
        S->color_key=b;
        loc(b,14,462,332,44);
    }
    CALL(0x31af4,GRP,sw);
    if(!S->light_key){
        U b=CALL(0x6a888,screen);
        if(!b)return S->color_key;
        S->light_key=b;
        loc(b,14,508,332,44);
    }
    CALL(0x31af4,GRP,S->color_key);
    return S->light_key;
}
SEC(4) static void save(Tune t){
    U f=CALL(0x12fcc,(U)CONFIG,"wb");
    int ok=0;
    if(f){
        ok=CALL(0x12e64,(U)&t,4,1,f)==1;
        if(CALL(0x12ee8,f)!=0)ok=0;
    }
    S->message=ok?1:2;
    if(ok)S->saved.word=t.word;
    S->set.word=S->saved.word;
    S->edit=0;
}
SEC(4) static void action(U key){
    U i=S->focus;
    S->message=0;
    if(key==27){
        if(!S->edit)S->page=0;
        S->edit=0;
        S->set.word=S->saved.word;
    }else if(key==10){
        if(i==4)S->page=0;
        else if(i==3)save((Tune){.magic=0x56});
        else if(S->edit)save((Tune){.word=S->set.word});
        else S->edit=1;
    }else if(key==19||key==20){
        int delta=key==19?1:-1;
        if(!S->edit)S->focus=(i+(delta==1?1:4))%5;
        else if(i<3){
            Tune t={.word=S->set.word};
            int lim=i==0?5:i==1?10:6;
            I8 *a=(I8*)&t;
            a[i]=cap(a[i]+delta,-lim,lim);
            S->set.word=t.word;
        }
    }
}
SEC(12) static U read_items(const char *name,void *to,U size,U count){
    U file=CALL(0x12fcc,(U)name,"rb");
    if(!file)return 0;
    U n=CALL(0x12ccc,(U)to,size,count,file);
    CALL(0x12ee8,file);
    return n;
}
SEC(12) static void load_apps(U page,U ix){
    if(!S->apps)S->apps=(AppEntry*)CALL(0x12e94,sizeof(AppEntry)*APP_MAX);
    if(!S->app_icons){
        U size=ICON_COUNT*ICON_W*ICON_W*2;
        H *buf=(H*)CALL(0x12e94,size);
        if(buf&&read_items("/opt/eco/icons",buf,size,1))S->app_icons=buf;
        else if(buf)CALL(0x129b4,(U)buf);
    }
    char path[]="/tmp/eco.00";
    if(page==2){
        path[9]+=S->app_parent/10;
        path[10]+=S->app_parent%10;
    }else path[9]='x';
    U n=S->apps?read_items(path,S->apps,sizeof(AppEntry),APP_MAX):0;
    for(U i=0;i<n;i++){
        S->apps[i].title[95]=0;
        S->apps[i].note[79]=0;
    }
    S->app_ix=ix<n?ix:0;S->app_count=n;
    S->app_error=0;S->app_page=page;
}
SEC(3) static void app_action(U key){
    U ix=S->app_ix,n=S->app_count;
    if(key==27||S->app_error){
        if(S->app_page==2)load_apps(1,S->app_parent);
        else S->app_page=0;
    }else if(n){
        if(key==19)S->app_ix=ix+1<n?ix+1:0;
        if(key==20)S->app_ix=ix?ix-1:n-1;
        if(key!=10)return;
        if(S->app_page==1){
            S->app_parent=ix;
            if(S->apps[ix].folder){load_apps(2,0);return;}
        }
        U pick[2]={S->app_parent,S->app_page==2?ix:~0U};
        U file=CALL(0x12fcc,(U)"/tmp/eco.pick","wb"),ok=0;
        if(file){
            ok=CALL(0x12e64,(U)pick,sizeof(pick),1,file)==1;
            if(CALL(0x12ee8,file))ok=0;
        }
        if(ok){AT(0x24b58c)=5;AT(0x24b4ac)=0;}
        else {S->app_error=1;S->app_count=0;}
    }
}
SEC(10) static U app_route(U key){
    if(S->app_page){app_action(key);return 1;}
    if(CALL(0x32140,GRP))return 0;
    U obj=CALL(0x31e04,GRP);
    if(S->app_focus){
        if(key==10){load_apps(1,0);return 1;}
        if(key!=19&&key!=20&&key!=27)return 0;
        S->app_focus=0;
        return key!=27&&obj==(key==19?O(13):O(12));
    }
    if((key==19&&obj==O(12))||(key==20&&obj==O(13))){
        S->app_focus=1;
        return 1;
    }
    return 0;
}
SEC(2) void load_theme(void){
    U data=0;
    int ok=read_items(THEME_FILE,&data,4,1)==1;
    data-=THEME_TAG;
    S->theme=S->stored_theme=ok && !(data&0xfcffffffu) ? data>>24 : 0;
    S->picker=0;
    select_colors();
}
// Never write during preview or to the native settings and calibration files.
SEC(14) static void pick_theme(U key,int light){
    if(!S->picker){
        if(key!=10)return;
        if(!light){S->picker=1;return;}
        S->theme^=2;
    }
    if(key==27){
        S->theme=S->stored_theme;
        S->picker=0;
    }else if(key==19||key==20){
        if(light)return;
        S->theme^=1;
        S->picker=1;
    }else if(key==10){
        if(S->theme!=S->stored_theme){
            U data=THEME_TAG+(S->theme<<24);
            U f=CALL(0x12fcc,(U)THEME_FILE,"wb");
            int ok=f&&CALL(0x12e64,(U)&data,4,1,f)==1;
            // Closing stdio alone leaves a dirty UBIFS page. Commit this
            // file alone before acknowledging a changed selection.
            if(ok && (CALL(0x12fc0,f)||CALL(0x12930,CALL(0x12cf0,f))))ok=0;
            if(f&&CALL(0x12ee8,f)!=0)ok=0;
            if(!ok){S->picker=2;return;}
            S->stored_theme=S->theme;
        }
        S->picker=0;
    }
}
SEC(4) void route(U key,U event,U unused,U cb){
    if(SCENE==6&&S->color_key&&!S->page&&key!=3&&(S->picker||key==10)){
        U obj=CALL(0x31e04,GRP);
        if(obj&&(obj==S->color_key||obj==S->light_key)){
            AT(event+0x30)=0;AT(event+0x3c)=0;
            pick_theme(key,obj==S->light_key);
            select_colors();
            return;
        }
    }
    if(SCENE==0&&S->fb&&key!=3&&app_route(key)){
        AT(event+0x30)=0;AT(event+0x3c)=0;
        return;
    }
    if(SCENE==6 && S->keybutton && key!=3 && S->fb &&
        (S->page || (key==10&&CALL(0x31e04,GRP)==S->keybutton))){
        AT(event+0x30)=0;AT(event+0x3c)=0;
        U old=S->page;
        if(old)action(key);
        else {S->page=1;S->focus=0;S->edit=0;S->message=0;}
        if(old!=S->page){
            render(1);refresh();coord(S->page?292:0);
        }
        return;
    }
    CALL(cb,key);
}
SEC(4) void theme_tick(void){
    S->active=S->first_slide=0;
    if(SCENE!=0)S->app_focus=S->app_page=0;
    if(SCENE!=6&&S->picker){S->theme=S->stored_theme;S->picker=0;select_colors();}
    if(SCENE!=6 && S->page){
        S->page=S->edit=0;
        S->set.word=S->saved.word;
    }
    ((void(*)(void))0x1c914)();
    render(1);
}
SEC(4) void frame_sleep(U delay){
    if(SCENE!=3){
        U moving=S->active;
        render(0);
        // Rendered after the LVGL timer pass. Submit now, including the
        // terminal frame, rather than waiting another entire timer cycle.
        if(S->dirty||moving||S->active){
            refresh();
            S->dirty=0;
        }
        if(S->active){
            U end=clockms();
            if(S->first_slide){
                S->start=S->next_frame=end;
                S->first_slide=0;
            }
            S->next_frame+=16;
            int left=(int)(S->next_frame-end);
            if(left<=0 || left>17){ S->next_frame=end;delay=500; }
            else delay=left*1000;
        }
    }
    CALL(0x12ed0,delay);
}
