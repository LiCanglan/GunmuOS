#pragma once
#include <stdint.h>
#include <string.h>
// '~' or '^', hex(seqLE32, op, argumentLE32, payload, CRC16LE), LF
#define C3_MAX 512
typedef struct {uint8_t b[C3_MAX+11]; unsigned k; int active;} C3Frame;
static uint16_t c3crc(const uint8_t *p,unsigned n){
  uint16_t c=0xffff;
  while(n--){c^=(uint16_t)*p++<<8;for(int i=0;i<8;i++)c=(c&0x8000)?(c<<1)^0x1021:c<<1;}
  return c;
}
static uint32_t c3word(const uint8_t*p){uint32_t v;memcpy(&v,p,4);return v;}
static unsigned c3pack(char*out,char tag,uint32_t seq,uint8_t op,uint32_t arg,const void*p,unsigned n){
  uint8_t b[C3_MAX+11];const char hex[]="0123456789ABCDEF";
  if(n>C3_MAX)return 0;
  memcpy(b,&seq,4);b[4]=op;memcpy(b+5,&arg,4);if(n)memcpy(b+9,p,n);
  uint16_t c=c3crc(b,n+9);memcpy(b+9+n,&c,2);
  unsigned j=0;out[j++]=tag;
  for(unsigned i=0;i<n+11;i++){out[j++]=hex[b[i]>>4];out[j++]=hex[b[i]&15];}
  out[j++]='\n';out[j]=0;return j;
}
// 0 ordinary console, 1 frame in progress, 2 valid, -1 discarded
static int c3feed(C3Frame*f,uint8_t ch,char tag){
  if(ch==tag){f->active=1;f->k=0;return 1;}
  if(!f->active)return 0;
  if(ch=='\r')return 1;
  if(ch=='\n'){
    f->active=0;unsigned n=f->k/2;
    if(n<11||n>sizeof f->b||(f->k&1))return -1;
    return c3crc(f->b,n-2)==(f->b[n-2]|(f->b[n-1]<<8))?2:-1;
  }
  int x=ch>='0'&&ch<='9'?ch-'0':ch>='A'&&ch<='F'?ch-'A'+10:-1;
  if(x<0||f->k>=sizeof(f->b)*2){f->k=sizeof(f->b)*2+1;return 1;}
  if(f->k&1)f->b[f->k/2]|=x;else f->b[f->k/2]=x<<4;
  f->k++;return 1;
}

// Fast reply only. Every payload symbol has bit 7 set; no embedded UART console delimiters.
#define FAST_MAX 2048
typedef struct {uint8_t b[FAST_MAX+11];unsigned n,bits,x;int active;} FastRx;
static unsigned fastpack(uint8_t*out,uint32_t id,uint8_t status,const void*data,unsigned n){
  static uint8_t raw[FAST_MAX+11];
  if(n>FAST_MAX)return 0;
  memcpy(raw,&id,4);raw[4]=status;uint32_t len=n;memcpy(raw+5,&len,4);
  if(n)memcpy(raw+9,data,n);
  uint16_t c=c3crc(raw,n+9);memcpy(raw+n+9,&c,2);
  unsigned bits=0,x=0,k=0;out[k++]='%';
  for(unsigned i=0;i<n+11;i++){
    x|=(unsigned)raw[i]<<bits;bits+=8;
    while(bits>=7){out[k++]=128|(x&127);bits-=7;x>>=7;}
  }
  if(bits)out[k++]=128|x;
  out[k++]='\n';return k;
}
static int fastfeed(FastRx*f,uint8_t c){
  if(c=='%'){f->active=1;f->n=f->bits=f->x=0;return 1;}
  if(!f->active)return 0;
  if(c=='\n'){
    f->active=0;unsigned n=f->n;
    if(n<11||f->bits>=7||f->x||c3word(f->b+5)!=n-11)return -1;
    return c3crc(f->b,n-2)==(f->b[n-2]|(f->b[n-1]<<8))?2:-1;
  }
  if(c<128){f->active=0;return -1;}
  f->x|=(unsigned)(c&127)<<f->bits;f->bits+=7;
  if(f->bits>=8){
    if(f->n>=sizeof f->b){f->active=0;return -1;}
    f->b[f->n++]=f->x;f->bits-=8;f->x>>=8;
  }
  return 1;
}
