// SPDX-License-Identifier: GPL-3.0-or-later
#include "f1base.h"
void f1_init(f1_pacer *p,uint32_t period,uint32_t rem,uint32_t den) {
    p->next=0;
    p->period=period?period:33333;
    p->carry=0;
    p->rem=rem<den?rem:0;
    p->den=den?den:1;
}
/* Called by a single presentation thread. Never discard a reference frame.
   Rebase after a stall rather than flushing a burst of overdue pictures. */
uint32_t f1_wait(f1_pacer *p,uint64_t now) {
    if(!p->next || (now>p->next && now-p->next>=p->period) ||
       (p->next>now && p->next-now>(uint64_t)p->period+1)){
        p->next=now;p->carry=0;
    }
    uint32_t wait=p->next>now?(uint32_t)(p->next-now):0;
    p->next+=p->period;
    if(p->carry>=p->den-p->rem){p->carry-=p->den-p->rem;p->next++;}
    else p->carry+=p->rem;
    return wait;
}
uint32_t f1_window_hit(const f1_window *w,uint64_t offset,uint32_t size){
    if(!size||offset<w->start||size>w->bytes||offset-w->start>w->bytes-size)
        return UINT32_MAX;
    return (uint32_t)(offset-w->start);
}
uint32_t f1_slot_delay(unsigned attempt){
    // First retry soon after a vblank. Back off for persistent pressure.
    return attempt<3?(1000u<<attempt):5000u;
}
uint32_t f1_queue_depth(uint32_t total_kib){
    // Never expand the DPB on the small part. Bound presentation latency
    // and reserved pictures on 64 MiB even at low input frame rates.
    return total_kib>=40960?3:0;
}