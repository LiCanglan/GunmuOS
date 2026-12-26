#include "api.h"

void entry(const GMA *api) {
    if (!api || api->major != 1 || api->minor < 1 || api->bytes < sizeof(GMA)) return;
    int count = 0;
    for (;;) {
        char line[32];
        api->fmt(line, sizeof line, "%d", count);
        api->box(0, 0, 360, 640, 0x101820);
        api->box(24, 152, 312, 4, 0x52dff8);
        api->text(24, 120, 336, "LITTORAL OS  /  Counter", 0xffffff, 1);
        api->text(32, 300, 328, line, 0x52dff8, 1);
        api->text(24, 570, 336, "1 -   2 +   3 Reset   4 Back", 0xffffff, 0);
        api->present(0);
        int k;
        do { k = api->key(200); } while (!k);
        if (k == 4 || k == 8) return;
        if (k == 1 && count > -9999) --count;
        if (k == 2 && count < 9999) ++count;
        if (k == 3) count = 0;
    }
}
