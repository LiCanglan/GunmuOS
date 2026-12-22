#pragma once
#include <stdint.h>
#include <stddef.h>
typedef struct {
 unsigned major,minor,bytes,caps;
 void *(*alloc)(size_t);
 void (*release)(void*);
 int (*fmt)(char*,size_t,const char*,...);
 int (*key)(unsigned);
 void (*box)(int,int,int,int,unsigned);
 void (*text)(int,int,int,const char*,unsigned,int);
 void (*present)(int);
 int (*get)(const char*,const char*,char*,unsigned);
 unsigned (*epoch)(void);
 void *(*parse)(const char*);
 void *(*member)(void*,const char*,int);
 const char *(*str)(void*);
 int64_t (*num)(void*);
 void (*drop)(void*);
 int (*file)(void*,unsigned,int);
 int (*video)(int,int,const char*);
 int (*inflate)(char*,int,const char*,int);
 void (*qr)(const char*);
 const void *gate;
} GMA;
enum {PLAY,STOP,POSITION,DURATION,PAUSE,SEEK,ROTATE,STATUS};

