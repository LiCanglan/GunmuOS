#pragma once
#include <stdint.h>
#include <stdbool.h>
/* Hysteresis, no DRAM or peripheral clock changes. */
typedef struct { uint32_t last_event, last_sample, idle_ticks, last_switch; unsigned mhz, quiet; } gm_policy;
static inline unsigned gm_choose(gm_policy *p,uint32_t now,uint32_t idle,bool eco,bool busy) {
    uint32_t dt=now-p->last_sample;
    if(busy || now-p->last_event < 1100U) {
        p->quiet=0;
        return 600;
    }
    if(dt<500) return p->mhz;
    uint32_t free_ticks=idle-p->idle_ticks;
    p->last_sample=now;p->idle_ticks=idle;
    if(dt>1200 || free_ticks>dt || free_ticks*100 < dt*24) {
        p->quiet=0;
        return 600;
    }
    if(free_ticks*100 < dt*55) { p->quiet=0; return p->mhz; }
    if(p->quiet<4)p->quiet++;
    if(p->quiet<4 || now-p->last_switch<2500)return p->mhz;
    return eco ? 336 : 480;
}
