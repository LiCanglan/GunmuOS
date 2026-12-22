/* Single app worker. On the PC route, USB carries opaque TLS records.
 * On Ethernet, lwIP stays confined to the network task. */
void gm_cancel_https(void){gm_https_cancel=1;}
static volatile unsigned no_abort;
int gm_https(const char*uri,const char*cookie,const char*form,char*headers,unsigned hdr_cap,
             char*buf,unsigned cap,unsigned off,unsigned *total){
    if(!uri||!buf||!cap||job_active||stop_network)return -1;
    gm_https_cancel=0;
    if(headers&&hdr_cap)headers[0]=0;
    job.form=form;job.headers=headers;job.hdr_cap=hdr_cap;
    if(phone_mode){
        unsigned sz=0;volatile unsigned epoch=0;
        external_client=1;
        int n=phone_fetch(uri,cookie,buf,cap,off,total!=NULL,&sz,&epoch,&no_abort);
        external_client=0;
        if(total)*total=sz;
        job.headers=NULL;job.form=NULL;job.hdr_cap=0;
        return n;
    }
    pc_link=1;
    job.uri=uri;job.cookie=cookie;job.buf=buf;job.cap=cap;job.off=off;job.range=total!=NULL;job.total=0;
    job.cancel=&no_abort;job_cancel=0;started=ms_now();limit=30000;
    if(!tls_init_local())return -2;
    int n=fetch_http();
    if(n<0||expired()){reset_http();n=-1;}
    if(total)*total=job.total;
    memset(&job,0,sizeof job);
    return n;
}
void gm_end_https(void){
    if(pc_link){
        reset_http();tls_release();pc_link=0;
        memset(&job,0,sizeof job);
    }
    gm_https_cancel=0;
}

