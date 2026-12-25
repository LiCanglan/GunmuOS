#include <stdio.h>
#include <string.h>
#include <ctype.h>
#include <assert.h>
static struct {const char *uri,*cookie,*form; char *buf,*headers; unsigned cap,off,total,range,hdr_cap;} job;
static const char *wire;
static int read_tls(unsigned char *dst,unsigned n){
    if(n>strlen(wire))n=strlen(wire);
    memcpy(dst,wire,n);wire+=n;return n;
}
static void disconnect_tls(void){}
static int open_tls(const char*s){return 1;}
static int send_tls(const char*s,unsigned n){return !job.range||strstr(s,"Range: bytes=")!=NULL;}
static int pc_link=1,fast=0;
void gm_c3_payload(int on){fast=on;}
int gm_c3_connected(void){return 1;}
#include "http.inc"
int main(){
    char b[16];
    job.uri="https://sample.bilivideo.com/play";job.cookie="";job.cap=4;job.buf=b;job.range=1;
    wire="HTTP/1.1 206 Partial Content\r\nContent-Length: 6\r\nContent-Range: bytes 0-5/10\r\n\r\nabcdef";
    assert(fetch_http()==4&&job.total==10&&!memcmp(b,"abcd",4));
    job.off=4;assert(fetch_http()==2&&!memcmp(b,"ef",2));
    wire="HTTP/1.1 206 Partial Content\r\nContent-Range: bytes 6-9/10\r\n\r\nghij";
    job.off=6;assert(fetch_http()==4&&!memcmp(b,"ghij",4));
    wire="HTTP/1.1 200 OK\r\nContent-Length: 6\r\n\r\nabcdef";
    job.off=0;assert(fetch_http()==4&&job.total==6);
    job.off=4;assert(fetch_http()==2&&!memcmp(b,"ef",2));
    wire="HTTP/1.1 200 OK\r\nContent-Length: 6\r\n\r\nabcdef";assert(fetch_http()<0);
    reset_http();wire="HTTP/1.1 206 Partial Content\r\nContent-Range: bytes 5-9/10\r\n\r\nfghij";assert(fetch_http()<0);
    reset_http();job.range=0;job.off=0;job.cap=sizeof b;
    job.uri="https://api.bilibili.com/x/web-interface/index/top/rcmd?ps=12";
    wire="HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\n{\"ok\":1} ";
    assert(fetch_http()==9&&!fast);
    reset_http();wire="HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n4\r\nabcd\r\n2\r\nef\r\n0\r\n\r\n";
    assert(fetch_http()==6&&!memcmp(b,"abcdef",6)&&!fast);
    puts("PASS partial CDN, 200 start, 206 continuation, invalid offsets rejected");
}
