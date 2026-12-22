"""Stage a separate copy, never edit the app or BSP that was passed in."""
from pathlib import Path
import argparse, shutil, re, os, hashlib
here=Path(__file__).resolve().parents[1]
def replace(t,a,b,n=1):
    if t.count(a)!=n:raise ValueError('source mismatch: '+a[:90])
    return t.replace(a,b)
def copy(src,out):
    src=src.resolve();out=out.resolve()
    if out.exists() or src==out or src in out.parents:raise ValueError('need a NEW sibling destination: '+str(out))
    shutil.copytree(src,out,symlinks=True,ignore=shutil.ignore_patterns('.git','output','dl','__pycache__'))
def app(src,out):
    copy(src,out)
    v=out/'src/vdec'
    if (v/'bitreader.h').read_bytes().replace(b'\r\n',b'\n')!=(here/'include/bitreader.h').read_bytes().replace(b'\r\n',b'\n'):
        raise RuntimeError('incompatible bitreader.h')
    for fn in ['src/bitreader.c','src/f1base.c','include/f1base.h']:
        shutil.copyfile(here/fn,v/Path(fn).name)
    # Namespace the vendored 5.4 control structs when newer host UAPI headers
    # also define them. No member offsets or control IDs change.
    p=v/'h264-ctrls-5.4.h'
    u=p.read_text('utf8')
    tags=re.findall(r'^struct (v4l2_\w+) \{',u,re.M)
    if len(tags)!=8:raise RuntimeError("need the eight 5.4 stateless controls")
    prefix=''.join('#define '+k+' epass54_'+k+'\n' for k in tags)
    prefix+=''.join('#undef '+k+'\n' for k in re.findall(r'^#define (V4L2_H264_\w+)',u,re.M))
    p.write_text(replace(u,'#include <linux/types.h>','#include <linux/types.h>\n'+prefix),'utf8')
    p=v/'mp4_demux.h' 
    t=replace(p.read_text('utf8'),'#include <stdint.h>','#include <stdint.h>\n#include "f1base.h"')
    t=replace(t,'struct mp4_demux {','struct mp4_demux {\n\tf1_window window;\n\tuint32_t fraction, denominator;')
    p.write_text(t,'utf8')
    p=v/'mp4_demux.c'
    t=p.read_text('utf8')
    i=t.index('if (timescale && m->stts_delta)');j=t.index(';',i)+1
    t=t[:i]+'''if (timescale && m->stts_delta) {
            uint64_t us=(uint64_t)m->stts_delta*1000000;
            if (us/timescale>UINT32_MAX) return false;
            m->frame_duration_us=(uint32_t)(us/timescale);
            m->fraction=(uint32_t)(us%timescale);
            m->denominator=timescale;
        }'''+t[j:]
    t=replace(t,'m->sample_buf_cap = m->max_sample_size;', 'm->sample_buf_cap = m->max_sample_size;\n\tm->window.bytes=0; m->window.start=0;')
    i=t.index('n = pread(',t.index('int mp4_read_sample('))
    j=t.index('if (size)',i)
    t=t[:i]+'''/* Read up to 8 adjacent video samples using only the already reserved
       buffer. Never over-read gaps, another track, a seek or a wrapped extent. */
    uint32_t rel = f1_window_hit(&m->window,s->offset,s->size);
    if (rel==UINT32_MAX) {
        uint32_t bytes=s->size;
        for (unsigned k=1;k<8 && k<m->samples_count-index;k++) {
            const struct mp4_sample *next=s+k;
            if (!next->size || next->offset<s->offset ||
                next->offset-s->offset!=bytes || next->size>m->sample_buf_cap-bytes ||
                bytes>=65536 || next->size>65536-bytes) break;
            bytes+=next->size;
        }
        m->window.bytes=0;
        if ((off_t)s->offset<0 || (uint64_t)(off_t)s->offset!=s->offset) return MP4_ERR_RANGE;
        do { n=pread(m->fd,m->sample_buf,bytes,(off_t)s->offset); } while(n<0 && errno==EINTR);
        if(n<0 || (uint32_t)n!=bytes)return MP4_ERR_IO;
        m->window.start=s->offset; m->window.bytes=bytes;
        rel=0;
    }
    if (data) *data=m->sample_buf+rel;
    '''+t[j:]
    t=replace(t,'#include <fcntl.h>','#include <fcntl.h>\n#include <errno.h>')
    t=replace(t,'&& mdhd_sz >= 16)','&& mdhd_sz >= 16 && (!mdhd[0] || mdhd_sz >= 24))')
    p.write_text(t,'utf8')
    p=out/'src/render/mediaplayer.c'
    t=p.read_text('utf8')
    i=t.index('cached = total_kb >=');j=t.index(';',i)+1
    t=t[:i]+'cached = f1_queue_depth(total_kb);'+t[j:]
    t=replace(t,'if (cap_count + p->smooth_bufs > VDEC_MAX_CAP_BUFS)','if (cap_count >= VDEC_MAX_CAP_BUFS) p->smooth_bufs = 0;\n        else if (cap_count + p->smooth_bufs > VDEC_MAX_CAP_BUFS)')
    t=replace(t,'usleep(5 * 1000);' ,'usleep(f1_slot_delay(retry));',2)
    i=t.index('static void mp_pace_wait');j=t.index('\n}',i)+2
    t=t[:i]+'''static void mp_pace_wait(mediaplayer_t *mp, f1_pacer *state)
{
    const mp_dev_priv_t *p=mp->priv;
    if(!state->period)f1_init(state,mp->frame_duration_us,p->demux.fraction,p->demux.denominator);
    uint32_t wait=f1_wait(state,mp_get_now_us());
    while(wait){
        unsigned slice=wait>20000?20000:wait;
        usleep(slice);
        wait-=slice;
        if(wait){
            pthread_rwlock_rdlock(&mp->thread.rwlock);
            int stop=mp->thread.requested_stop;
            pthread_rwlock_unlock(&mp->thread.rwlock);
            if(stop)break;
        }
    }
}'''+t[j:]
    t=replace(t,'long long next_frame_time = 0;','f1_pacer next_frame_time = {0};',2)
    t=replace(t,'mp_get_now_us() - next_frame_time)','mp_get_now_us() - (long long)next_frame_time.next)')
    p.write_text(t,'utf8')
    p=out/'CMakeLists.txt'
    t=replace(p.read_text('utf8'),'src/vdec/bitreader.c','src/vdec/bitreader.c\n    src/vdec/f1base.c',2)
    t+='''
if(NOT TARGET_PC)
  set_source_files_properties(src/vdec/f1base.c src/vdec/bitreader.c
    src/vdec/h264_parser.c src/vdec/mp4_demux.c src/vdec/nalu.c
    PROPERTIES COMPILE_FLAGS "-O2 -fno-strict-aliasing")
endif()
'''
    p.write_text(t,'utf8')
    print('staged player:',out)
if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('source',type=Path);a.add_argument('destination',type=Path)
    opt=a.parse_args()
    app(opt.source,opt.destination)