#ifndef MPY_APP_HOST_H
#define MPY_APP_HOST_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define MPY_MAX_APPS 32

/* Positive values select a built-in action (one-based), never a file to
 * execute. Only SCRIPT entries are handed off to MicroPython. */
enum {
    APP_SCRIPT = 0, APP_LINUX_ONLY = -1, APP_INCOMPLETE = -2,
    APP_WRONG_PANEL = -3, APP_TOO_LARGE = -4, APP_GMA = -5, APP_EPAPP = -6
};

typedef struct {
    char name[48];
    char desc[160];
    char icon_path[128];
    char script_path[192];
    const char *builtin_src; /* non-NULL for built-in demo apps */
    bool from_sd;
    bool is_bg;
    bool running;
    int8_t action;
} mpy_app_entry_t;

void mpy_app_host_init(void);
void mpy_app_host_rescan(void);

int  mpy_app_host_count(void);
const mpy_app_entry_t *mpy_app_host_get(int idx);

/* Launch an app from SCREEN_APPLIST asynchronously in the mpy worker task */
int  mpy_app_host_launch(int idx);

/* Synchronous execution (used by CLI / Telnet / tests) with stdout capture */
int  mpy_app_host_eval(const char *code, char *out_buf, size_t out_sz);
int  mpy_app_host_run_file(const char *path, char *out_buf, size_t out_sz);

#ifdef __cplusplus
}
#endif

#endif /* MPY_APP_HOST_H */
