/* Gunmu gallery. One shared RGB565 page with a native image/GIF surface.
 * Do not redraw the atlas on GIF frames or touch storage on idle ticks. */
#include "ui_screens/screens/screen_displayimg.h"
#include "ui_screens/screens/screen_common.h"
#include "ui_screens/screen_manager.h"
#include "ui_screens/ui_backend.h"
#include "core.h"

static struct {
    lv_obj_t *root, *chrome, *image;
    lv_image_dsc_t frame;
    char path[260];
    unsigned revision;
    bool full, loaded;
} page;
static bool from_menu;

void gm_gallery_from_menu(void)
{
    from_menu=true;
    screen_show(SCREEN_DISPLAYIMG);
    if(screens_current()!=SCREEN_DISPLAYIMG)from_menu=false;
}

static void release_image(void)
{
    if(page.image){
        lv_obj_delete(page.image);
        page.image=NULL;
    }
    if(page.path[0]){
        /* An overwrite by WebUSB can keep the very same path. */
        lv_image_cache_drop(page.path);
        lv_image_header_cache_drop(page.path);
        page.path[0]=0;
    }
    page.loaded=false;
}

static void arrange(void)
{
    if(page.full)lv_obj_add_flag(page.chrome,LV_OBJ_FLAG_HIDDEN);
    else lv_obj_remove_flag(page.chrome,LV_OBJ_FLAG_HIDDEN);
    if(!page.loaded)return;
    lv_obj_set_size(page.image,page.full?360:328,page.full?640:520);
    lv_obj_set_pos(page.image,page.full?0:16,page.full?0:74);
    lv_image_set_inner_align(page.image,LV_IMAGE_ALIGN_CONTAIN);
}

static void update(void)
{
    release_image();
    page.revision=ui_backend_dispimg_revision();
    lv_strlcpy(page.path,ui_backend_dispimg_path(),sizeof(page.path));
    if(page.path[0]){
        if(ui_backend_dispimg_is_gif()){
            page.image=lv_gif_create(page.root);
            if(page.image){
                lv_gif_set_color_format(page.image,LV_COLOR_FORMAT_ARGB8888);
                lv_gif_set_src(page.image,page.path);
                page.loaded=lv_gif_is_loaded(page.image);
            }
        }else{
            lv_image_header_t header;
            if(lv_image_decoder_get_info(page.path,&header)==LV_RESULT_OK && header.w && header.h){
                page.image=lv_image_create(page.root);
                if(page.image){
                    lv_image_set_src(page.image,page.path);
                    page.loaded=true;
                }
            }
        }
    }
    if(!page.loaded){
        page.full=false;
        if(page.image){lv_obj_delete(page.image);page.image=NULL;}
    }
    const uint16_t *pixels=gm_gallery_frame(page.path[0]!=0,page.loaded,ui_backend_dispimg_size());
    if(pixels){
        page.frame=(lv_image_dsc_t){
            .header={.magic=LV_IMAGE_HEADER_MAGIC,.cf=LV_COLOR_FORMAT_RGB565,
                     .w=360,.h=640,.stride=720},
            .data_size=360*640*2,.data=(const uint8_t*)pixels
        };
        lv_image_set_src(page.chrome,&page.frame);
        lv_obj_invalidate(page.chrome);
    }
    arrange();
}

static void gallery_event(lv_event_t *event)
{
    if(lv_event_get_target(event)!=page.root)return;
    if(lv_event_get_code(event)==LV_EVENT_SCREEN_LOAD_START){
        lv_group_remove_all_objs(screens_group());
        page.full=false;
        update();
    }else if(lv_event_get_code(event)==LV_EVENT_SCREEN_UNLOADED){
        release_image();
        from_menu=false;
        extern void gm_gallery_clear_override(void);
        gm_gallery_clear_override();
    }
}

lv_obj_t *screen_displayimg_create(void)
{
    if(page.image)release_image();
    memset(&page,0,sizeof(page));
    page.root=ui_screen_root_bare();
    lv_obj_set_style_bg_color(page.root,lv_color_black(),0);
    lv_obj_set_style_bg_opa(page.root,LV_OPA_COVER,0);
    page.chrome=lv_image_create(page.root);
    lv_obj_set_pos(page.chrome,0,0);
    lv_obj_add_event_cb(page.root,gallery_event,LV_EVENT_SCREEN_LOAD_START,NULL);
    lv_obj_add_event_cb(page.root,gallery_event,LV_EVENT_SCREEN_UNLOADED,NULL);
    return page.root;
}

void screen_displayimg_tick(void)
{
    if(page.revision!=ui_backend_dispimg_revision())update();
}

bool screen_displayimg_key(uint32_t key)
{
    if(key==LV_KEY_LEFT||key==LV_KEY_RIGHT){
        ui_backend_displayimg_key(key);
        screen_displayimg_tick();
    }else if(key==LV_KEY_ENTER){
        if(page.loaded){page.full=!page.full;arrange();}
    }else if(key==LV_KEY_ESC){
        if(page.full){page.full=false;arrange();}
        else screen_show(from_menu?SCREEN_MAINMENU:SCREEN_SPINNER);
    }else return false;
    return true;
}
