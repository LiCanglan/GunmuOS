// SPDX-License-Identifier: GPL-3.0-or-later
// Compatible with epass src/vdec/bitreader.h. Keep the ABI; no 64-bit shifts
// on the ARM926 hot path. Never read across an access-unit boundary.
#include "bitreader.h"
#include <limits.h>
void br_init(struct bitreader *b,const uint8_t *p,unsigned n) {
    b->data=p; b->size=n; b->n_epb=0; b->byte=0;
    b->bits_in_cache=0; b->epb_cache=0xffffff; b->first_byte=0; b->cache=0;
}
static inline bool refill(struct bitreader *b) {
    while (b->byte<b->size) {
        unsigned v=b->data[b->byte++];
        b->epb_cache=((b->epb_cache<<8)|v)&0xffffff;
        if (b->epb_cache==3) { b->n_epb++; continue; }
        b->first_byte=v; b->bits_in_cache=8;
        return true;
    }
    return false;
}
static inline unsigned mask(unsigned n) { return (1u<<n)-1; }
static inline unsigned take(struct bitreader *b,unsigned n) {
    b->bits_in_cache-=n;
    return (b->first_byte>>b->bits_in_cache)&mask(n);
}
bool br_read(struct bitreader *b,uint32_t *out,unsigned n) {
    if(n>32)return false;
    if(n<=b->bits_in_cache){*out=take(b,n);return true;}
    if((n-b->bits_in_cache+7)/8>b->size-b->byte)return false;
    n-=b->bits_in_cache;
    unsigned v=take(b,b->bits_in_cache);
    while(n) {
        if(!refill(b))return false;
        unsigned k=n>8?8:n;
        v=(v<<k)|take(b,k);
        n-=k;
    }
    *out=v;return true;
}
uint32_t br_u1(struct bitreader *b) {
    if(!b->bits_in_cache && !refill(b))return 0;
    return (b->first_byte>>--b->bits_in_cache)&1;
}
uint32_t br_u(struct bitreader *b,unsigned n){
    if(n<=b->bits_in_cache)return take(b,n);
    unsigned v=0;br_read(b,&v,n);return v;
}
bool br_skip(struct bitreader *b,unsigned n) {
    unsigned tmp;
    while(n>32){if(!br_read(b,&tmp,32))return false;n-=32;}
    return br_read(b,&tmp,n);
}
bool br_ue(struct bitreader *b,uint32_t *out){
    unsigned zeros=0;
    for(;;){
        if(!b->bits_in_cache&&!refill(b))return false;
        unsigned n=b->bits_in_cache,v=b->first_byte&mask(n);
        if(!v){zeros+=n;b->bits_in_cache=0;if(zeros>31)return false;continue;}
        // CLZ is a single ARMv5TE instruction. Skip the prefix in one step.
        unsigned z=__builtin_clz(v)-(32-n);
        b->bits_in_cache=n-z-1;
        zeros+=z;
        if(zeros>31)return false;
        unsigned suffix=0;
        if(zeros<=b->bits_in_cache)suffix=take(b,zeros);
        else if(!br_read(b,&suffix,zeros))return false;
        *out=mask(zeros)+suffix;
        return true;
    }
}
bool br_se(struct bitreader *b,int32_t *out) {
    unsigned u;
    if(!br_ue(b,&u))return false;
    *out=(u&1)?(int32_t)(u/2+1):-(int32_t)(u/2);return true;
}
uint32_t br_ue_v(struct bitreader *b){uint32_t v=0;br_ue(b,&v);return v;}
int32_t br_se_v(struct bitreader *b){int32_t v=0;br_se(b,&v);return v;}
unsigned br_pos(const struct bitreader *b){return b->byte*8-b->bits_in_cache;}
unsigned br_remaining(const struct bitreader *b){return (b->size-b->byte)*8+b->bits_in_cache;}
unsigned br_epb_count(const struct bitreader *b){return b->n_epb;}
bool br_byte_aligned(const struct bitreader *b){return !b->bits_in_cache;}
bool br_more_rbsp_data(const struct bitreader *b){
    struct bitreader t=*b;
    if(!br_remaining(&t))return false;
    if(!br_u1(&t))return true;
    if(t.first_byte&mask(t.bits_in_cache))return true;
    t.bits_in_cache=0;
    while(refill(&t))if(t.first_byte)return true;
    return false;
}