#include "core.h"
/* The original PRTS timer lock serializes create, arm and delete.
 * Keep its generation counters, cancellation, final callbacks & lifecycle.
 * Handle only short periodic animations here. POSIX timers still handle
 * slow and single-shot work (operator selection, warnings, battery).
 * No SIGEV_THREAD fanout on dropped/slow frames. */
#define MANAGER AT(0x2503e8)
#define N 16
#define SLOT(h) ((Tick *)(h))
#define LOCAL(h) ((U)(h)-(U)S->ticks < sizeof S->ticks)
/* ARM EABI futex. No busy polling when transitions stop. Sequence
 * under the same lock prevents losing the first frame in the sleep race. */
SEC(10) static int notify(U op,U value,U timeout){
    register U a asm("r0")=(U)&S->tick_seq;
    register U b asm("r1")=op;
    register U c asm("r2")=value;
    register U d asm("r3")=timeout;
    register U nr asm("r7")=240;
    __asm__ volatile("svc #0":"+r"(a):"r"(b),"r"(c),"r"(d),"r"(nr):"memory","cc");
    return (int)a;
}
static U micros(void){
    U t[2];
    CALL(0x12c30,1,t); /* CLOCK_MONOTONIC, original time32 ABI */
    return t[0]*1000000U+t[1]/1000;
}
SEC(14) int alloc_tick(U clock,U *ev,U *out){
    U id=ev[0],entry=MANAGER+40*(id&65535);
    U us=AT(entry+0x38);
    if(us && us<=100000 && !AT(entry+0x3c) &&
       (AT(entry+0x40)!=1 || AT(entry+0x44))){
        for(U i=0;i<N;i++){
            Tick *t=S->ticks+i;
            if(!t->id){
                ++S->tick_count;
                t->id=id;
                t->period=us;
                *out=(U)t;
                return 0;
            }
        }
        AT(CALL(0x12f84,0))=11; /* EAGAIN */
        return -1;
    }
    return CALL(0x12c84,clock,ev,out);
}
SEC(14) int arm_tick(U h,U flags,U *spec,U old){
    if(!LOCAL(h))return CALL(0x12d14,h,flags,spec,old);
    SLOT(h)->due=micros()+spec[2]*1000000U+spec[3]/1000;
    if(S->waiting){++S->tick_seq;notify(129,1,0);}
    return 0;
}
SEC(14) int free_tick(U h){
    if(!LOCAL(h))return CALL(0x12eac,h);
    if(SLOT(h)->id)--S->tick_count;
    SLOT(h)->id=0;
    return 0;
}
/* The main thread previously only watched the exit flag. Release the
 * lock before entering the original trampoline, which checks the id
 * again. Never replay a backlog as a burst of worker threads. */
__attribute__((noinline)) void poll_ticks(U idle){
    U manager=MANAGER;
    if(!manager){CALL(0x12ed0,idle);return;}
    CALL(0x1290c,manager);
    S->waiting=0;
    if(!S->tick_count){
        U wait[2]={0,200000000},seq=S->tick_seq;
        S->waiting=1;
        CALL(0x13068,manager);
        int rc=notify(128,seq,(U)wait);
        if(rc<0 && rc!=-110 && rc!=-11 && rc!=-4)CALL(0x12ed0,32000);
        return;
    }
    U now=micros(),delay=32000;
    for(U i=0;i<N;i++){
        Tick *t=S->ticks+i;
        U id=t->id;
        if(!id)continue;
        int delta=t->due-now;
        if(delta<=0){
            t->due+=t->period;
            if((int)(t->due-now)<=0)t->due=now+t->period;
            delta=t->due-now;
            CALL(0x13068,manager);
            CALL(0x2cdb8,id);
            CALL(0x1290c,manager);
        }
        if((U)delta<delay)delay=delta;
    }
    CALL(0x13068,manager);
    U elapsed=micros()-now;
    CALL(0x12ed0,elapsed<delay ? delay-elapsed : 1000);
}
