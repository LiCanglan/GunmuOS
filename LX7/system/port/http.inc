/* Streaming HTTP/1.1; sealed to Bilibili HTTPS. No redirects, no proxy. */
static char keep_host[192],media_url[4096];
static unsigned media_at,media_size;
static unsigned char rxblock[2048];
static unsigned rpos,rend;
static void reset_http(void){
    disconnect_tls();
    rpos=rend=media_at=media_size=0;
    memset(media_url,0,sizeof media_url);
    keep_host[0]=0;
}
static int get_byte(void){
    if(rpos==rend){
        int n=read_tls(rxblock,sizeof rxblock);
        if(n<=0)return -1;
        rend=n;rpos=0;
    }
    return rxblock[rpos++];
}
static int read_line(char *buf,unsigned cap){
    unsigned i=0;
    while(i+1<cap){
        int c=get_byte();
        if(c<=0||c=='\n')return -1;
        if(c=='\r'){buf[i]=0;return get_byte()=='\n'?(int)i:-1;}
        buf[i++]=(char)c;
    }
    return -1;
}
static int read_exact(char *dest,unsigned count){
    unsigned left=rend-rpos;
    if(left>count)left=count;
    if(left){memcpy(dest,rxblock+rpos,left);rpos+=left;dest+=left;count-=left;}
    while(count){
        int n=read_tls((unsigned char*)dest,count);
        if(n<=0)return 0;
        count-=n;dest+=n;
    }
    return 1;
}
static int number(const char **s,unsigned base,unsigned *v){
    const char *start=*s;unsigned x=0;
    for(;;){
        unsigned char c=**s;
        unsigned n=c>='0'&&c<='9'?c-'0':c>='a'&&c<='f'?c-'a'+10:c>='A'&&c<='F'?c-'A'+10:16;
        if(n>=base)break;
        if(x>(0x7fffffffu-n)/base)return 0;
        x=x*base+n;(*s)++;
    }
    *v=x;return *s!=start;
}
static int has_suffix(const char*h,const char*s){
    size_t n=strlen(h),m=strlen(s);
    return n>m&&!strcmp(h+n-m,s);
}
static int allowed(const char *uri,const char **path,char *host,int *api){
    if(strncmp(uri,"https://",8)||strlen(uri)>=sizeof media_url)return 0;
    for(const unsigned char*p=(const unsigned char*)uri;*p;p++)if(*p<=32||*p>=127||*p=='\\'||*p=='#')return 0;
    const char *a=uri+8,*b=strchr(a,'/');
    if(!b||b==a||(size_t)(b-a)>=sizeof keep_host)return 0;
    *path=b;
    if(b-a>4&&!memcmp(b-4,":443",4))b-=4;
    for(const char*p=a;p<b;p++)if(!(isalnum((unsigned char)*p)||*p=='.'||*p=='-'))return 0;
    memcpy(host,a,b-a);host[b-a]=0;
    *api=!strcmp(host,"api.bilibili.com")||!strcmp(host,"passport.bilibili.com")||!strcmp(host,"comment.bilibili.com");
    return *api||has_suffix(host,".bilivideo.com")||has_suffix(host,".bilivideo.cn")||has_suffix(host,".hdslb.com")||has_suffix(host,".biliimg.com")||has_suffix(host,".akamaized.net");
}
static int media_part(void){
    if(media_at>=media_size)return -1;
    unsigned n=media_size-media_at;
    if(n>job.cap)n=job.cap;
    if(!read_exact(job.buf,n))return -1;
    media_at+=n;job.total=media_size;
    if(media_at==media_size)reset_http();
    return (int)n;
}
static int fetch_http(void){
    char host[sizeof keep_host],buf[8192],range[64]={0};
    const char *path;
    int api;
    if(!job.cap||!allowed(job.uri,&path,host,&api)||strlen(job.cookie)>2000||strpbrk(job.cookie,"\r\n"))return -1;
    if(job.range&&media_size&&job.off==media_at&&!strcmp(media_url,job.uri))return media_part();
    if(job.range)snprintf(range,sizeof range,"Range: bytes=%u-\r\n",job.off);
    const char *cookie=api?job.cookie:"";
    const char *form=job.form?job.form:"";
    char extra[128]="";
    if(job.form){
        if(strcmp(host,"api.bilibili.com")||job.range||strlen(form)>512||strpbrk(form,"\r\n"))return -1;
        snprintf(extra,sizeof extra,"Content-Type: application/x-www-form-urlencoded\r\nContent-Length: %u\r\n",(unsigned)strlen(form));
    }
    int len=snprintf(buf,sizeof buf,"%s %s HTTP/1.1\r\nHost: %s\r\n"
        "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36\r\n"
        "Referer: https://www.bilibili.com/\r\nAccept-Encoding: identity\r\n%s%s%s%s%sConnection: keep-alive\r\n\r\n%s",
        job.form?"POST":"GET",path,host,range,*cookie?"Cookie: ":"",cookie,*cookie?"\r\n":"",extra,form);
    if(len<=0||(size_t)len>=sizeof buf)return -1;
    int reused=!media_size&&!strcmp(host,keep_host);
    for(;;){
        if(!reused){
            reset_http();
            if(!open_tls(host))return -1;
            strcpy(keep_host,host);
        }
        if(send_tls(buf,len)&&read_line(buf+len,sizeof buf-len)>=12)break;
        if(!reused||job.form)return -1;
        reused=0;
    }
    if(strncmp(buf+len,"HTTP/1.",7)||strncmp(buf+len+8,job.range?" 206":" 200",4))return -1;
    int chunked=0,close_after=0,has_len=0,has_range=0;
    unsigned bytes=0,first=0,last=0,total=0;
    for(int i=0;;i++){
        int n=read_line(buf,sizeof buf);
        if(n<0||i>128)return -1;
        if(!n)break;
        char *colon=strchr(buf,':');if(!colon)return -1;
        *colon=0;const char *v=colon+1;while(*v==' '||*v=='\t')v++;
        if(!strcasecmp(buf,"Set-Cookie")&&job.headers&&job.hdr_cap&&!strcmp(host,"passport.bilibili.com")){
            size_t n=strcspn(v,";"),off=strlen(job.headers);
            if(n>0&&n<800&&off+n+16<job.hdr_cap)
                snprintf(job.headers+off,job.hdr_cap-off,"Set-Cookie: %.*s\r\n",(int)n,v);
        }else if(!strcasecmp(buf,"Content-Length")){
            if(has_len||!number(&v,10,&bytes)||*v)return -1;
            has_len=1;
        }else if(!strcasecmp(buf,"Transfer-Encoding")){
            if(strcasecmp(v,"chunked"))return -1;
            chunked=1;
        }else if(!strcasecmp(buf,"Content-Range")){
            if(has_range||strncmp(v,"bytes ",6))return -1;
            v+=6;
            if(!number(&v,10,&first)||*v++!='-'||!number(&v,10,&last)||*v++!='/'||!number(&v,10,&total)||*v)return -1;
            has_range=1;
        }else if(!strcasecmp(buf,"Content-Encoding")&&strcasecmp(v,"identity"))return -1;
        else if(!strcasecmp(buf,"Connection")&&!strcasecmp(v,"close"))close_after=1;
    }
    if(chunked&&has_len)return -1;
    if(job.range){
        if(!has_range||chunked||first!=job.off||first>last||last+1!=total||(has_len&&bytes!=total-first))return -1;
        strcpy(media_url,job.uri);media_at=first;media_size=total;
        return media_part();
    }
    if(has_range)return -1;
    unsigned count=0;
    if(chunked){
        for(;;){
            if(read_line(buf,sizeof buf)<=0)return -1;
            const char *v=buf;
            if(!number(&v,16,&bytes)||(*v&&*v!=';')||bytes>job.cap-count)return -1;
            if(!bytes){
                for(int i=0;;i++){
                    int n=read_line(buf,sizeof buf);if(n<0||i>32)return -1;if(!n)break;
                }
                break;
            }
            if(!read_exact(job.buf+count,bytes)||get_byte()!='\r'||get_byte()!='\n')return -1;
            count+=bytes;
        }
    }else if(has_len){
        if(bytes>job.cap||!read_exact(job.buf,bytes))return -1;
        count=bytes;
    }else{
        close_after=1;
        count=rend-rpos;if(count>job.cap)return -1;
        memcpy(job.buf,rxblock+rpos,count);
        for(;;){
            int n=read_tls(rxblock,sizeof rxblock);
            if(n<0||(unsigned)n>job.cap-count)return -1;
            if(!n)break;
            memcpy(job.buf+count,rxblock,n);count+=n;
        }
    }
    if(close_after||rpos!=rend)reset_http();
    job.total=count;
    return count?(int)count:-1;
}
