// ESP32C3 Dev Module, USB CDC On Boot enabled. UART1 RX4 TX5.
#include <WiFi.h>
#include <WiFiUdp.h>
#include <lwip/sockets.h>
#include <Preferences.h>
#include <time.h>
#include "frame.h"
#if !ARDUINO_USB_CDC_ON_BOOT
#error Enable USB CDC On Boot
#endif
Preferences prefs;
WiFiClient sock;
C3Frame rx;
char tx[1100], line[160];
bool enabled=true, online=false, overflowed=false;
unsigned pos=0, requests=0, errors=0;
uint32_t lastIO=0, retryAt=0;
String ssid, pass;
bool allowed(const String& h){
  if(h.length()<3 || h.length()>253 || h.startsWith(".") || h.indexOf("..")>=0)return false;
  for(unsigned i=0;i<h.length();i++){
    char c=h[i]; if(!isalnum((unsigned char)c)&&c!='.'&&c!='-')return false;
  }
  return h=="api.bilibili.com" || h=="passport.bilibili.com" || h=="comment.bilibili.com" ||
    h.endsWith(".bilivideo.com")||h.endsWith(".bilivideo.cn")||h.endsWith(".hdslb.com")||
    h.endsWith(".biliimg.com")||h.endsWith(".akamaized.net");
}
static const char *reason="init";
static int lastErr=0;
static unsigned failedDial=0,opened=0,readFails=0,remoteClose=0;
static uint32_t bytesIn=0,bytesOut=0;
struct AddrSet {IPAddress ip[12];String name;uint32_t until=0;unsigned count=0,cursor=0;};
static AddrSet addr;
static bool public4(IPAddress a){
  return a[0]&&a[0]!=10&&a[0]!=127&&a[0]<224&&!(a[0]==169&&a[1]==254)&&
    !(a[0]==172&&a[1]>=16&&a[1]<=31)&&!(a[0]==192&&a[1]==168)&&!(a[0]==100&&a[1]>=64&&a[1]<=127);
}
static unsigned be16(const uint8_t*p){return p[0]*256u+p[1];}
static bool skipName(const uint8_t*b,int len,int&pos){
  while(pos<len){
    int c=b[pos++];if(!c)return true;
    if((c&192)==192){if(pos>=len)return false;pos++;return true;}
    if(c>63||pos+c>len)return false;
    pos+=c;
  }
  return false;
}
// Query only DHCP-provided DNS servers. Limit cache lifetime and validate each IPv4 address.
static bool addresses(const String&name){
  if(!allowed(name)){reason="host-policy";return false;}
  if(addr.name==name&&addr.count&&(int32_t)(addr.until-millis())>0)return true;
  addr.name=name;addr.count=0;addr.cursor=0;reason="dns";
  static uint8_t buf[1500],query[300];
  for(int i=0;i<2;i++){
    IPAddress dns=WiFi.dnsIP(i);
    if(!dns[0])continue;
    WiFiUDP udp;
    if(!udp.begin(49152+(esp_random()%16000)))continue;
    unsigned id=esp_random()&65535;memset(query,0,12);
    query[0]=id>>8;query[1]=id;query[2]=1;query[5]=1;
    int q=12;
    for(int a=0;a<(int)name.length();){
      int e=name.indexOf('.',a);if(e<0)e=name.length();
      if(e-a>63||e==a)return false;
      query[q++]=e-a;memcpy(query+q,name.c_str()+a,e-a);q+=e-a;a=e+1;
    }
    query[q++]=0;query[q++]=0;query[q++]=1;query[q++]=0;query[q++]=1;
    if(!udp.beginPacket(dns,53))continue;
    udp.write(query,q);if(!udp.endPacket())continue;
    uint32_t start=millis();
    while(millis()-start<950){
      if(!udp.parsePacket()){delay(2);continue;}
      int l=udp.read(buf,sizeof buf);
      if(udp.remotePort()!=53||!(udp.remoteIP()==dns)||l<q||be16(buf)!=id||
        !(buf[2]&128)||(buf[2]&2)||(buf[3]&15)||be16(buf+4)!=1||memcmp(buf+12,query+12,q-12))continue;
      unsigned ttl=60;int pos=q;
      for(unsigned j=0;j<be16(buf+6)&&addr.count<12;j++){
        if(!skipName(buf,l,pos)||pos+10>l)break;
        unsigned size=be16(buf+pos+8);
        if(pos+10+size>(unsigned)l)break;
        if(be16(buf+pos)==1&&be16(buf+pos+2)==1&&size==4){
          IPAddress ip(buf+pos+10);bool keep=public4(ip);
          for(unsigned k=0;k<addr.count;k++)if(addr.ip[k]==ip)keep=false;
          if(keep){
            addr.ip[addr.count++]=ip;
            uint32_t t=(be16(buf+pos+4)<<16)|be16(buf+pos+6);if(t<ttl)ttl=t;
          }
        }
        pos+=10+size;
      }
      if(addr.count){addr.until=millis()+ttl*1000;return true;}
      break;
    }
  }
  IPAddress a;
  if(WiFi.hostByName(name.c_str(),a)&&public4(a)){
    addr.ip[0]=a;addr.count=1;addr.until=millis()+10000;return true;
  }
  return false;
}
static bool dial(WiFiClient& c,const String& host){
  uint32_t t=millis();lastErr=0;
  if(!addresses(host))return false;
  for(unsigned i=0;i<3&&millis()-t<5700;i++){
    if(!WiFi.isConnected()){reason="wifi-down";return false;}
    IPAddress a=addr.ip[addr.cursor++%addr.count];
    c.stop();errno=0;
    if(c.connect(a,443,1650)){c.setNoDelay(true);opened++;reason="open";return true;}
    failedDial++;lastErr=errno;reason="tcp-connect";delay(18);
  }
  addr.until=0;return false;
}
// Use a single socket receive path. Retries never replay data already given to TLS.
static int transfer(WiFiClient& c,uint8_t*buf,unsigned n,bool sending){
  const int fd=c.fd();unsigned sent=0;uint32_t start=millis();lastErr=0;
  if(fd<0){reason="no-socket";return -1;}
  while(millis()-start<7000){
    if(!WiFi.isConnected()){reason="wifi-down";return -1;}
    int k=sending?send(fd,buf+sent,n-sent,MSG_DONTWAIT):recv(fd,buf,n,MSG_DONTWAIT);
    if(k>0){
      if(!sending){bytesIn+=k;reason="read";return k;}
      bytesOut+=k;sent+=k;
      if(sent==n){reason="write";return sent;}
      continue;
    }
    if(!k){remoteClose++;reason="peer-closed";return sending?-1:0;}
    int e=errno;
    if(e!=EAGAIN&&e!=EWOULDBLOCK&&e!=EINTR){lastErr=e;reason=sending?"send-error":"recv-error";return -1;}
    delay(1);
  }
  reason=sending?"send-timeout":"recv-timeout";return -1;
}

void reply(uint8_t status,const void*p=nullptr,unsigned n=0){
  unsigned size=c3pack(tx,'~',c3word(rx.b),status,(uint32_t)time(nullptr)|(rx.b[4]==1?0x80000000u:0u),p,n);
  Serial1.write((uint8_t*)tx,size);
  lastIO=millis();
}
// Op 7 reads once. Op 8 replays the same TCP bytes at a lower baud rate.
static uint8_t fastTx[2400], tcpData[FAST_MAX];
static uint32_t savedId, savedLen, retries, downBytes, lastRate, firstByte;
static unsigned savedSize;
static void sendFast(uint32_t rate){
  delayMicroseconds(1200);
  Serial1.flush();
  Serial1.updateBaudRate(rate);
  Serial1.write(fastTx,savedSize);
  Serial1.flush();
  Serial1.updateBaudRate(115200);
  lastIO=millis();lastRate=rate;
}
static void readFast(unsigned op,uint32_t arg){
  const uint32_t id=c3word(rx.b), rate=arg>>11, want=(arg&2047)+1;
  if(rate<100000||rate>1600000)return;
  if(op==8){
    if(!savedSize||savedId!=id||savedLen!=want)return;
    ++retries;sendFast(rate);return;
  }
  savedId=id;savedLen=want;
  int n=enabled?transfer(sock,tcpData,want,false):-1;
  if(n<0)readFails++;
  if(n<0){errors++;sock.stop();}
  if(n>0){if(!downBytes)firstByte=millis();downBytes+=n;}
  savedSize=fastpack(fastTx,id,n<0?1:0,tcpData,n>0?n:0);
  sendFast(rate);
}
void handleFrame(){
  uint8_t op=rx.b[4],*p=rx.b+9;
  unsigned n=rx.k/2-11, cap=c3word(rx.b+5);
  requests++;
  if((op==7||op==8)&&!n){readFast(op,cap);return;}
  savedSize=0;
  if(op==1){reply(enabled&&WiFi.isConnected()&&time(nullptr)>1735689600?0:1);return;}
  if(op==5){sock.stop();reply(0);return;}
  if(enabled&&WiFi.isConnected()){
    if(op==2&&n&&n<=253){
      sock.stop();p[n]=0;String h((char*)p);
      if(h.length()==n&&dial(sock,h)){sock.setNoDelay(true);reply(0);return;}
    }else if(op==3&&n&&transfer(sock,p,n,true)==(int)n){reply(0);return;}
    else if(op==4&&!n&&cap&&cap<=C3_MAX){
      int k=transfer(sock,tcpData,cap,false);
      if(k>=0){reply(0,tcpData,k);return;}
      readFails++;
    }
  }else reason="bridge-offline";
  if(Serial)Serial.printf("[TCP] op=%u reason=%s errno=%d nodes=%u rssi=%d\n",op,reason,lastErr,addr.count,WiFi.RSSI());
  errors++;sock.stop();reply(1);
}
void joinWifi(){
  addr.until=0;sock.stop();retryAt=millis()+18000;
  if(ssid.length()){WiFi.begin(ssid.c_str(),pass.c_str());WiFi.setTxPower(WIFI_POWER_8_5dBm);}
}
// USB-only bounded test socket, fixed public API target. It never touches UART session bytes.
static WiFiClient probe;
static uint32_t probeTime;
static void checkLink(){
  static uint8_t b[512];
  if(!enabled||!WiFi.isConnected()){Serial.println("#err offline");return;}
  probeTime=millis();
  if(!strcmp(line,"!probe")){
    probe.stop();Serial.println(dial(probe,"api.bilibili.com")?"#ok":"#err dial");return;
  }
  if(!strcmp(line,"!probe close")){probe.stop();Serial.println("#ok");return;}
  if(!strcmp(line,"!probe read")){
    int k=transfer(probe,b,112,false);
    if(k<0){Serial.printf("#err %s\n",reason);return;}
    static char hex[1030];hex[0]='#';
    for(int i=0;i<k;i++){hex[i*2+1]="0123456789abcdef"[b[i]>>4];hex[i*2+2]="0123456789abcdef"[b[i]&15];}
    hex[1+2*k]=10; Serial.write((uint8_t*)hex,2+2*k);return;
  }
  if(!strncmp(line,"!probe ",7)&&pos>7&&((pos-7)%2)==0){
    for(unsigned j=7;j<pos;j+=2){
      if(!isxdigit(line[j])||!isxdigit(line[j+1])){Serial.println("#err format");return;}
      char x[]={line[j],line[j+1],0};b[(j-7)/2]=strtoul(x,NULL,16);
    }
    Serial.println(transfer(probe,b,(pos-7)/2,true)>0?"#ok":"#err write");return;
  }
  Serial.println("#err command");
}
void command(){
  line[pos]=0;
  if(!strncmp(line,"!probe",6)){checkLink();return;}
  if(!strncmp(line,"!wifi ",6)){
    char *sep=strchr(line+6,'|');
    if(!sep||sep==line+6||sep-line-6>32||strlen(sep+1)>63||(sep[1]&&strlen(sep+1)<8)){
      Serial.println("Use !wifi SSID|password (8-63 bytes or empty)");return;
    }
    *sep=0;ssid=line+6;pass=sep+1;
    prefs.putString("ssid",ssid);prefs.putString("key",pass);
    WiFi.disconnect();joinWifi();Serial.println("Connecting...");
  }else if(!strcmp(line,"!forget")){
    sock.stop();prefs.clear();ssid="";pass="";WiFi.disconnect(false,true);Serial.println("Cleared");
  }else if(!strcmp(line,"!status")){
    Serial.printf("WiFi=%s IP=%s time=%ld bridge=%d requests=%u errors=%u\n",
      WiFi.isConnected()?"UP":"DOWN",WiFi.localIP().toString().c_str(),(long)time(nullptr),enabled,requests,errors);
    Serial.printf("C3 Stream baud=%lu rxBytes=%lu replay=%lu elapsedMs=%lu\n",
      (unsigned long)lastRate,(unsigned long)downBytes,(unsigned long)retries,(unsigned long)(downBytes?millis()-firstByte:0));
    Serial.printf("TCP2 nodes=%u opened=%u dialFails=%u readFails=%u eof=%u in=%lu out=%lu last=%s errno=%d RSSI=%d heap=%u\n",
      addr.count,opened,failedDial,readFails,remoteClose,(unsigned long)bytesIn,(unsigned long)bytesOut,reason,lastErr,WiFi.RSSI(),ESP.getFreeHeap());
  }else if(!strcmp(line,"!low")){WiFi.setTxPower(WIFI_POWER_5dBm);Serial.println("low");}else if(!strcmp(line,"!normal")){WiFi.setTxPower(WIFI_POWER_8_5dBm);Serial.println("normal");}else if(!strcmp(line,"!test")){
    WiFiClient c;bool ok=WiFi.isConnected()&&dial(c,"api.bilibili.com");c.stop();
    Serial.println(ok?"TCP 443 OK":"TCP 443 FAIL");
  }else if(!strcmp(line,"!off")||!strcmp(line,"!on")){
    enabled=!strcmp(line,"!on");if(!enabled)sock.stop();Serial.println(enabled?"Bridge on":"Bridge off");
  }else if(line[0]=='!')Serial.println("!wifi SSID|password  !status  !test  !forget  !off  !on");
  else if(!rx.active&&millis()-lastIO>500){Serial1.write((uint8_t*)line,pos);Serial1.write('\n');}
  else Serial.println("UART busy");
}
void setup(){
  Serial.setTxBufferSize(4096);Serial.setRxBufferSize(1024);Serial.begin(115200);Serial1.setRxBufferSize(4096);Serial1.begin(115200,SERIAL_8N1,4,5);
  prefs.begin("gunmuc3",false);ssid=prefs.getString("ssid","");pass=prefs.getString("key","");
  WiFi.persistent(false);WiFi.mode(WIFI_STA);WiFi.setSleep(true);WiFi.setTxPower(WIFI_POWER_8_5dBm);WiFi.setAutoReconnect(true);
  configTime(0,0,"ntp.aliyun.com","time.cloudflare.com","pool.ntp.org");joinWifi();
}
void loop(){
  if(probe.fd()>=0&&millis()-probeTime>12000)probe.stop();
  if(online!=WiFi.isConnected()){
    online=WiFi.isConnected();Serial.println(online?"WiFi UP":"WiFi DOWN");
    if(!online){addr.until=0;sock.stop();probe.stop();}
  }
  if(!online&&ssid.length()&&(int32_t)(millis()-retryAt)>=0)joinWifi();
  while(Serial1.available()){
    int c=Serial1.read();if(c<0)break;
    int r=c3feed(&rx,c,'^');
    if(r==2)handleFrame();else if(r<0)errors++;else if(!r&&Serial)Serial.write(c);
  }
  while(Serial.available()){
    int c=Serial.read();if(c<0)break;
    if(c=='\r'||c=='\n'){
      if(overflowed)Serial.println("Line too long");
      else if(pos)command();
      memset(line,0,sizeof line);pos=0;overflowed=false;
    }else if(pos<sizeof(line)-1)line[pos++]=c;else overflowed=true;
  }
  if(!Serial1.available())delay(1);
}
