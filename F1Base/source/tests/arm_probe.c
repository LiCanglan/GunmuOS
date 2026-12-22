#include "h264_parser.h"
#include <stddef.h>
#include <string.h>
#include "mp4_demux.h"
#include <unistd.h>
#include <errno.h>
#include "f1base.h"
static int err;
int *__errno_location(void){return &err;}
void *memcpy(void *a,const void*b,size_t n){unsigned char *q=a; const unsigned char *r=b;while(n--)*q++=*r++;return a;}
void *memset(void *a,int v,size_t n){unsigned char *q=a;while(n--)*q++=v;return a;}
void __aeabi_memcpy4(void*a,const void*b,size_t n){memcpy(a,b,n);}
void __aeabi_memcpy(void*a,const void*b,size_t n){memcpy(a,b,n);}
void __aeabi_memclr4(void*a,size_t n){memset(a,0,n);}
void __aeabi_memclr(void*a,size_t n){memset(a,0,n);}
struct h264_parser ctx;
struct h264_slice_hdr hdr;
unsigned setup(uint8_t *p,unsigned sz){h264_parser_init(&ctx);return h264_parser_parse_avcc(&ctx,p,sz);}
unsigned slice(uint8_t *p,unsigned sz){
    struct nalu n={p,sz};
    if(h264_parser_parse_slice(&ctx,&n,&hdr)<0)return 0;
    return sizeof hdr;
}
#ifndef REF
unsigned calls;
struct mp4_demux dm;
struct mp4_sample samples[12000];
uint8_t cache[262144];
ssize_t pread(int fd,void *buf,size_t n,off_t off){
    calls++;if(fd<0)return -1;
    memcpy(buf,(void*)(0x400000+off),n);return n;
}
unsigned read_one(unsigned i,unsigned count,unsigned max,unsigned fail){
    if(!i){dm.window.bytes=0;calls=0;}
    dm.samples=samples;dm.samples_count=count;
    dm.sample_buf=cache;dm.sample_buf_cap=max;
    dm.fd=fail?-1:1;
    const uint8_t *data;
    return mp4_read_sample(&dm,i,&data,0)?0:(unsigned)data;
}
int clock_test(void){
    f1_pacer t;
    f1_init(&t,33366,20000,30000);
    uint64_t wall=4294967000ull;
    for(unsigned i=0;i<300;i++)wall+=f1_wait(&t,wall);
    if(t.next!=4294967000ull+10010000)return 1;
    if(f1_wait(&t,wall+1000000))return 2;
    if(f1_queue_depth(0)||f1_queue_depth(25000)||f1_queue_depth(57700)!=3)return 3;
    if(f1_slot_delay(0)!=1000||f1_slot_delay(3)!=5000)return 4;
    return 0;
}
#endif