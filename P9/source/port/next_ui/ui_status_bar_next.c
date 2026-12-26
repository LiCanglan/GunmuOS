/* LITTORAL OS keeps its slashed gauge in the drawer. Legacy utility pages
 * retain the clock. The DEBE battery bitmap is for the CLI diagnostic only. */
#include "ui_status_bar_next.h"

#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "bsp_lradc.h"
#include "config.h"
#include "epass_apps/epass_apps_rtos.h"
#include "soft_clock.h"
#include "ui/font_registry.h"
#include "ui_metrics.h"
#include "ui_screens/handoff.h"
#include "ui_screens/screen_manager.h"
#include "ui_screens/ui_services.h"

static lv_timer_t *s_timer;
static lv_obj_t *s_clk_lbl;
static bool s_bar_visible = true;
static unsigned low_count;

static bool show_clock(void)
{
    extern bool gm_active(void);
    screen_id_t cur=screens_current();
    return s_bar_visible && cur!=SCREEN_SPINNER && cur!=SCREEN_DISPLAYIMG &&
           !gm_active() && !epass_apps_is_running();
}

static void clock_visibility(bool show)
{
    if (show) lv_obj_remove_flag(s_clk_lbl,LV_OBJ_FLAG_HIDDEN);
    else lv_obj_add_flag(s_clk_lbl,LV_OBJ_FLAG_HIDDEN);
}

void ui_status_bar_next_set_visible(bool visible)
{
    s_bar_visible=visible;
    if (s_clk_lbl) clock_visibility(show_clock());
}

static void refresh_clock(void)
{
    if (!s_clk_lbl) return;
    bool show=show_clock();
    clock_visibility(show);
    if (!show) return;
    char hm[16];
    soft_clock_format_hm(hm,sizeof(hm));
    if (strcmp(lv_label_get_text(s_clk_lbl),hm)) {
        lv_label_set_text(s_clk_lbl,hm);
        hf_center_label(s_clk_lbl,UI_BATTERY_PADDING,UI_BATTERY_PADDING+UI_BATTERY_SIZE/2);
    }
}

static void status_bar_timer_cb(lv_timer_t *t)
{
    (void)t;
    extern bool gm_active(void);
    if (gm_active()) return;
    refresh_clock();
    /* Screen switches don't count as new low-voltage samples. */
    bsp_battery_info_t b;
    if (bsp_battery_read(&b) && b.present && b.capacity_reliable && !b.charging && b.percent<=5) {
        if (low_count<6 && ++low_count==5) ui_warning(UI_WARNING_LOW_BATTERY);
    } else low_count=0;
}

void ui_status_bar_next_init(void)
{
    lv_obj_t *top=lv_layer_top();
    lv_obj_set_style_bg_opa(top, LV_OPA_TRANSP, 0);
    if (!s_clk_lbl) {
        s_clk_lbl=lv_label_create(top);
        lv_obj_set_style_text_font(s_clk_lbl,font_get(FONT_BODY, UI_FONT_BODY),0);
        lv_obj_set_style_text_color(s_clk_lbl,lv_color_white(),0);
        hf_label_outline(s_clk_lbl);
    }
    if (!s_timer) s_timer=lv_timer_create(status_bar_timer_cb,1000,NULL);
    refresh_clock();
}

void ui_status_bar_next_destroy(void)
{
    if (s_timer) {
        lv_timer_delete(s_timer);
        s_timer = NULL;
    }
    if (s_clk_lbl) {
        lv_obj_delete(s_clk_lbl);
        s_clk_lbl = NULL;
    }
}

void ui_status_bar_next_refresh(void)
{
    refresh_clock();
}

void ui_battery_init(void)    { ui_status_bar_next_init(); }
void ui_battery_destroy(void) { ui_status_bar_next_destroy(); }
