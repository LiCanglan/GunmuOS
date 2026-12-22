#include "mpy_app_host.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

#include "FreeRTOS.h"
#include "semphr.h"
#include "task.h"

#include "bsp_lradc.h"
#include "bsp_timer.h"
#include "config.h"
#include "ff.h"
#include "icons.h"
#include "mpy_epass_hooks.h"
#include "port/micropython_embed.h"
#include "prts/prts.h"
#include "render/mediaplayer.h"
#include "ui_screens/ui_backend.h"
#include "ui_screens/ui_services.h"
#include "utils/cJSON.h"
#include "vfs_storage.h"

extern prts_t        g_prts;
extern mediaplayer_t g_mediaplayer;

typedef void (*mpy_stdout_sink_t)(void *ctx, const char *str, size_t len);
extern void mpy_set_stdout_sink(mpy_stdout_sink_t sink, void *ctx);

#define MPY_GC_HEAP_BYTES (256U * 1024U)

static mpy_app_entry_t   s_apps[MPY_MAX_APPS];
static int               s_app_count = 0;
static SemaphoreHandle_t s_vm_mtx = NULL;
static uint8_t          *s_gc_heap = NULL;
static bool              s_inited = false;

/* ---------- epass C module hook implementations ---------- */

static int hook_get_screen(void)
{
    return (int)ui_get_current_screen();
}

static void hook_set_screen(int scr_id)
{
    ui_schedule_screen_transition((curr_screen_t)scr_id);
}

static void hook_warning(const char *title, const char *desc, const char *icon, uint32_t color)
{
    ui_warning_custom((char *)(title ? title : ""),
                      (char *)(desc ? desc : ""),
                      (char *)(icon && icon[0] ? icon : UI_ICON_QUESTION),
                      color);
}

static void hook_force_dispimg(const char *path)
{
    ui_displayimg_force_dispimg(path);
}

static void hook_prts_status(int *state, int *count, int *index)
{
    if (state) *state = (int)g_prts.state;
    if (count) *count = g_prts.operator_count;
    if (index) *index = g_prts.operator_index;
}

static int hook_set_operator(int idx)
{
    if (idx < 0 || idx >= g_prts.operator_count) return -1;
    prts_request_set_operator(&g_prts, idx);
    return 0;
}

static int hook_get_operator_info(int idx, char *name, size_t name_sz,
                                  char *desc, size_t desc_sz, int *source)
{
    if (idx < 0 || idx >= g_prts.operator_count) return -1;
    const prts_operator_entry_t *op = g_prts.operators[idx];
    if (!op) return -1;
    if (name && name_sz) snprintf(name, name_sz, "%s", op->operator_name);
    if (desc && desc_sz) snprintf(desc, desc_sz, "%s", op->description);
    if (source) *source = (int)op->source;
    return 0;
}

static void hook_set_auto_switch_blocked(bool blocked)
{
    g_prts.is_auto_switch_blocked = blocked ? 1 : 0;
}

static int hook_get_brightness(void) { return (int)ui_backend_brightness_get(); }
static void hook_set_brightness(int level) { ui_backend_brightness_set(level); }

static void hook_get_video_path(char *out, size_t out_sz)
{
    if (out && out_sz) snprintf(out, out_sz, "%s", g_mediaplayer.video_path);
}

static int hook_play_video(const char *path)
{
    if (!path || !path[0]) return -1;
    return mediaplayer_play_video(&g_mediaplayer, path, false);
}

static uint32_t hook_uptime_ms(void)
{
    return (uint32_t)(bsp_timer_get_us64() / 1000ULL);
}

static void hook_sleep_ms(uint32_t ms)
{
    if (ms > 60000U) ms = 60000U;
    vTaskDelay(pdMS_TO_TICKS(ms));
}

static int hook_battery_raw(void)
{
    return bsp_gpadc_read_battery_raw();
}

static int hook_read_file(const char *path, char *buf, size_t max_len)
{
    FILE *fp = fopen(path, "rb");
    if (!fp) return -1;
    size_t n = fread(buf, 1, max_len, fp);
    fclose(fp);
    return (int)n;
}

static int hook_write_file(const char *path, const char *data, size_t len)
{
    FILE *fp = fopen(path, "wb");
    if (!fp) return -1;
    size_t n = fwrite(data, 1, len, fp);
    fclose(fp);
    return (n == len) ? 0 : -1;
}

static const mpy_epass_hooks_t s_rtos_hooks = {
    .get_screen              = hook_get_screen,
    .set_screen              = hook_set_screen,
    .warning                 = hook_warning,
    .force_dispimg           = hook_force_dispimg,
    .prts_status             = hook_prts_status,
    .set_operator            = hook_set_operator,
    .get_operator_info       = hook_get_operator_info,
    .set_auto_switch_blocked = hook_set_auto_switch_blocked,
    .get_brightness          = hook_get_brightness,
    .set_brightness          = hook_set_brightness,
    .get_video_path          = hook_get_video_path,
    .play_video              = hook_play_video,
    .uptime_ms               = hook_uptime_ms,
    .sleep_ms                = hook_sleep_ms,
    .battery_raw             = hook_battery_raw,
    .read_file               = hook_read_file,
    .write_file              = hook_write_file,
};

/* ---------- Output capture ---------- */

typedef struct {
    char  *buf;
    size_t cap;
    size_t len;
} mpy_cap_t;

static void cap_sink(void *ctx, const char *s, size_t len)
{
    mpy_cap_t *c = (mpy_cap_t *)ctx;
    if (!c || !c->buf) {
        printf("%.*s", (int)len, s);
        return;
    }
    if (c->len + 1U >= c->cap) return;
    size_t room = c->cap - 1U - c->len;
    size_t n = (len < room) ? len : room;
    memcpy(c->buf + c->len, s, n);
    c->len += n;
    c->buf[c->len] = '\0';
}

/* ---------- Core execution ---------- */

static int exec_source_locked(const char *src, const uint8_t *mpy_bytes, size_t mpy_len,
                              char *out_buf, size_t out_sz)
{
    if (!s_gc_heap) {
        s_gc_heap = (uint8_t *)malloc(MPY_GC_HEAP_BYTES);
        if (!s_gc_heap) return -1;
    }

    mpy_cap_t cap = { out_buf, out_sz, 0 };
    if (out_buf && out_sz) out_buf[0] = '\0';

    mpy_set_stdout_sink(out_buf ? cap_sink : NULL, out_buf ? &cap : NULL);

    int stack_dummy;
    mp_embed_init(s_gc_heap, MPY_GC_HEAP_BYTES, &stack_dummy);
    if (mpy_bytes && mpy_len > 0U) {
        mp_embed_exec_mpy(mpy_bytes, mpy_len);
    } else if (src) {
        mp_embed_exec_str(src);
    }
    mp_embed_deinit();

    mpy_set_stdout_sink(NULL, NULL);
    return 0;
}

int mpy_app_host_eval(const char *code, char *out_buf, size_t out_sz)
{
    if (!code) return -1;
    if (!s_inited) mpy_app_host_init();
    xSemaphoreTake(s_vm_mtx, portMAX_DELAY);
    int rc = exec_source_locked(code, NULL, 0, out_buf, out_sz);
    xSemaphoreGive(s_vm_mtx);
    return rc;
}

int mpy_app_host_run_file(const char *path, char *out_buf, size_t out_sz)
{
    if (!path) return -1;
    if (!s_inited) mpy_app_host_init();

    FILE *fp = fopen(path, "rb");
    if (!fp) {
        if (out_buf && out_sz) snprintf(out_buf, out_sz, "Cannot open %s\n", path);
        return -1;
    }
    fseek(fp, 0, SEEK_END);
    long sz = ftell(fp);
    fseek(fp, 0, SEEK_SET);
    if (sz <= 0 || sz > 256 * 1024) {
        fclose(fp);
        if (out_buf && out_sz) snprintf(out_buf, out_sz, "Invalid script size: %ld\n", sz);
        return -1;
    }
    uint8_t *buf = (uint8_t *)malloc((size_t)sz + 1U);
    if (!buf) {
        fclose(fp);
        return -1;
    }
    size_t nr = fread(buf, 1, (size_t)sz, fp);
    fclose(fp);
    if (nr != (size_t)sz) { free(buf); return -1; }
    buf[nr] = '\0';

    const char *dot = strrchr(path, '.');
    bool is_mpy = (dot && strcasecmp(dot, ".mpy") == 0);

    xSemaphoreTake(s_vm_mtx, portMAX_DELAY);
    int rc = is_mpy ? exec_source_locked(NULL, buf, nr, out_buf, out_sz)
                    : exec_source_locked((const char *)buf, NULL, 0, out_buf, out_sz);
    xSemaphoreGive(s_vm_mtx);
    free(buf);
    return rc;
}

/* ---------- Async launcher task for SCREEN_APPLIST ---------- */

/* A queued task owns its launch path, even when the browser deletes or
 * reorders files before the scheduler lets it run. Only one VM is used. */
static struct {
    char path[sizeof(s_apps[0].script_path)];
    const char *src;
    volatile bool busy;
} launch;

static void app_launch_task(void *arg)
{
    (void)arg;
    char out[512];
    if (launch.src) (void)mpy_app_host_eval(launch.src, out, sizeof(out));
    else (void)mpy_app_host_run_file(launch.path, out, sizeof(out));
    launch.busy = false;
    vTaskDelete(NULL);
}

int mpy_app_host_launch(int idx)
{
    const mpy_app_entry_t *e = mpy_app_host_get(idx);
    if (!e || e->action != APP_SCRIPT || (!e->builtin_src && !e->script_path[0])) return -1;
    if (launch.busy) return -1;
    memcpy(launch.path, e->script_path, sizeof(launch.path));
    launch.src = e->builtin_src;
    launch.busy = true;
    if (xTaskCreate(app_launch_task, "mpy_app", 8192, NULL, 4, NULL) == pdPASS) return 0;
    launch.busy = false;
    return -1;
}

/* ---------- Web Manager and MicroPython app discovery ---------- */
static bool script_name(const char *path)
{
    const char *dot = strrchr(path, '.');
    return dot && (!strcasecmp(dot, ".py") || !strcasecmp(dot, ".mpy"));
}

static bool relative_entry(const char *s)
{
    if (!s || !s[0] || strpbrk(s, "\\:")) return false;
    for (;;) {
        size_t n = strcspn(s, "/");
        if (!n || s[n-1] == '.' || s[n-1] == ' ') return false;
        if (!s[n]) return true;
        s += n+1;
    }
}

static const char *field(const cJSON *obj, const char *key)
{
    const cJSON *v = obj ? cJSON_GetObjectItem(obj, key) : NULL;
    return cJSON_IsString(v) && v->valuestring ? v->valuestring : "";
}

/* Only explicit application UUIDs can select local equivalents. Display
 * names and executable names supplied by an uploader are not identifiers. */
static int local_action(const char *uuid)
{
    static const char *const ids[] = {
        "90c4486e-b830-450c-b4d9-ec595818c5ff", /* maintenance */
        "5794ae54-c5b6-4d78-8cdd-6cb5fa4f48d2", /* video */
        "10b1ab0d-1c30-4f95-99dc-f9ca9df7f6ad", /* pictures */
        "82b8eb41-b7be-44a8-8053-b2620c0be61d", /* reader */
        NULL, /* recovery is never selected from a manifest */
        "97d50f3d-24c8-4ac7-ae4c-3a684e6c45d1",
        "999d23e4-006f-4a6f-a9e4-f11a1c18c95c",
        "bdaae862-afa6-46ba-8678-e93a2cbfee09",
        "f778bc5f-feb6-4f4c-b829-331b0eb0a0e7"
    };
    for (unsigned i=0; i<sizeof(ids)/sizeof(ids[0]); ++i)
        if (ids[i] && !strcasecmp(uuid,ids[i])) return (int)i+1;
    return APP_LINUX_ONLY;
}

static bool fits_panel(cJSON *root)
{
    cJSON *screens = cJSON_GetObjectItem(root,"screens");
    if (!cJSON_IsArray(screens) || !screens->child) return true;
    for (cJSON *v=screens->child; v; v=v->next)
        if (cJSON_IsString(v) && !strcasecmp(v->valuestring,"360x640")) return true;
    return false;
}

/* Read only metadata, bounded even for a malformed or unfinished upload.
 * Use an exact FatFs volume so matching SD and NAND paths never cross. */
static cJSON *manifest(const char *base, const char *name, bool *exists)
{
    char path[256];
    FIL f;
    if (snprintf(path,sizeof(path),"%s/%s",base,name) >= (int)sizeof(path)) return NULL;
    if (f_open(&f, path, FA_READ) != FR_OK) return NULL;
    *exists = true;
    FSIZE_t len = f_size(&f);
    UINT got=0;
    char *buf = len && len<=8192 ? malloc((size_t)len+1) : NULL;
    bool ok = buf && f_read(&f,buf,(UINT)len,&got)==FR_OK && got==len;
    f_close(&f);
    cJSON *root=NULL;
    if (ok) {
        buf[got]=0;
        /* Limit nesting before invoking the recursive JSON reader. */
        unsigned depth=0;
        bool quoted=false;
        for (unsigned i=0;i<got;++i) {
            char ch=buf[i];
            if (!ch) {ok=false; break;}
            if (quoted && ch=='\\') {++i; continue;}
            if (ch=='"') quoted=!quoted;
            if (quoted) continue;
            if ((ch=='[' || ch=='{') && ++depth>16) {ok=false; break;}
            if (ch==']' || ch=='}') {
                if (!depth) {ok=false; break;}
                --depth;
            }
        }
        if (ok && !depth && !quoted)
            root=cJSON_Parse(buf+(got>=3 && !memcmp(buf,"\xef\xbb\xbf",3) ? 3 : 0));
    }
    free(buf);
    return root;
}

static bool identify(mpy_app_entry_t *e, const char *base, const char *file, cJSON *root)
{
    while (!strncmp(file,"./",2)) file+=2;
    if (!relative_entry(file) ||
        snprintf(e->script_path,sizeof(e->script_path),"%s/%s",base,file) >= (int)sizeof(e->script_path))
        return false;
    FILINFO info;
    if (f_stat(e->script_path,&info)!=FR_OK || (info.fattrib & AM_DIR) || !info.fsize)
        return false;
    if (root && !fits_panel(root)) e->action=APP_WRONG_PANEL;
    else if(root && !strcmp(field(root,"runtime"),"gma") && !strcmp(file,"main.gma")) e->action=APP_GMA;
    else if (script_name(file)) e->action=info.fsize>256*1024 ? APP_TOO_LARGE : APP_SCRIPT;
    else e->action=local_action(field(root,"uuid"));
    return true;
}

#include "epass_apps/gm_plugins.inc"
static void scan_apps_dir(const char *ff_dir)
{
    DIR dir;
    if (f_opendir(&dir,ff_dir)!=FR_OK) return;
    FILINFO fno;
    while (s_app_count<MPY_MAX_APPS && f_readdir(&dir,&fno)==FR_OK && fno.fname[0]) {
        if (fno.fname[0]=='.') continue;
        bool folder=(fno.fattrib & AM_DIR)!=0;
        if (!folder && !script_name(fno.fname)) continue;
        mpy_app_entry_t *e=&s_apps[s_app_count];
        memset(e,0,sizeof(*e));
        e->from_sd=ff_dir[0]=='0';
        snprintf(e->name,sizeof(e->name),"%.47s",fno.fname);
        snprintf(e->desc,sizeof(e->desc),"MicroPython");
        snprintf(e->icon_path,sizeof(e->icon_path),"%s",PRTS_DEFAULT_ICON_PATH);
        if (!folder) {
            if (!identify(e,ff_dir,fno.fname,NULL)) continue;
        } else {
            char base[192];
            if (snprintf(base,sizeof(base),"%s/%s",ff_dir,fno.fname)>=(int)sizeof(base)) continue;
            bool exists=false;
            cJSON *root=manifest(base,"appconfig.json",&exists);
            bool web=exists;
            if (!exists) root=manifest(base,"app.json",&exists);
            if(!exists){
                root=manifest(base,"manifest.json",&exists);
                if(exists){
                    int ok=0;
                    for(unsigned idx=0;root&&idx<sizeof(gm_plugins)/sizeof(gm_plugins[0]);++idx){
                        if(strcmp(fno.fname,gm_plugins[idx].slug)||strcmp(field(root,"slug"),fno.fname))continue;
                        if(!identify(e,base,"app.epapp",NULL))break;
                        e->action=APP_EPAPP;
                        snprintf(e->name,sizeof e->name,"%.47s",field(root,"name"));
                        snprintf(e->desc,sizeof e->desc,"%.159s",field(root,"desc"));
                        ok=1;break;
                    }
                    cJSON_Delete(root);
                    if(ok)s_app_count++;
                    continue;
                }
            }
            if (!exists) {
                if (!identify(e,base,"main.py",NULL) && !identify(e,base,"main.mpy",NULL)) continue;
            } else {
                const char *name=field(root,"name"), *desc=field(root,"description");
                if (*name) snprintf(e->name,sizeof(e->name),"%.47s",name);
                if (*desc) snprintf(e->desc,sizeof(e->desc),"%.159s",desc);
                e->is_bg=!strcmp(field(root,"type"),"bg");
                const char *file=field(root,"executable");
                if (!*file && root) file=field(cJSON_GetObjectItem(root,"executable"),"file");
                bool valid=root && (*file ? identify(e,base,file,root) :
                            (!web && (identify(e,base,"main.py",root) || identify(e,base,"main.mpy",root))));
                if (!valid) e->action=APP_INCOMPLETE;
                if (root) cJSON_Delete(root);
            }
        }
        s_app_count++;
    }
    f_closedir(&dir);
}

void mpy_app_host_rescan(void)
{
    s_app_count = 0;
    bool nand=vfs_storage_is_nand_mounted(), sd=vfs_storage_is_sd_mounted();
    if (nand) scan_apps_dir("1:/app");
    if (sd) scan_apps_dir("0:/app");
    if (nand) scan_apps_dir("1:/apps");
    if (sd) scan_apps_dir("0:/apps");
}

void mpy_app_host_init(void)
{
    if (s_inited) return;
    s_vm_mtx = xSemaphoreCreateMutex();
    mpy_epass_set_hooks(&s_rtos_hooks);
    mpy_app_host_rescan();
    s_inited = true;
    printf("[mpy] MicroPython v1.24 embed ready (apps=%d)\n", s_app_count);
}

int mpy_app_host_count(void) { return s_app_count; }

const mpy_app_entry_t *mpy_app_host_get(int idx)
{
    if (idx < 0 || idx >= s_app_count) return NULL;
    s_apps[idx].running=launch.busy && !strcmp(launch.path,s_apps[idx].script_path);
    return &s_apps[idx];
}
