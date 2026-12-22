#pragma once
extern volatile int phone_mode,phone_stage;
int phone_fetch(const char*,const char*,char*,unsigned,unsigned,unsigned,unsigned*,volatile unsigned*,volatile unsigned*);
void phone_close_stream(void);
void phone_stop(void);
