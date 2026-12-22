import sys,tempfile,subprocess
from pathlib import Path
h=r'''
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <stdbool.h>
typedef unsigned char u8;
enum { SPI_MEM_NO_DATA,SPI_MEM_DATA_IN,SPI_MEM_DATA_OUT };
struct spi_mem_op {
 struct {u8 buswidth,opcode;} cmd;
 struct {u8 nbytes,buswidth;uint64_t val;} addr;
 struct {u8 nbytes,buswidth;} dummy;
 struct {u8 buswidth;unsigned dir,nbytes;union {void *in;const void *out;} buf;} data;
};
struct spi_transfer {void *rx_buf;const void *tx_buf;unsigned len,rx_nbits,tx_nbits;};
struct spi_message {struct spi_transfer *list[4];unsigned n;};
struct node{struct{void *of_node;} dev;};
struct spi_mem{struct node *spi;};
static int of_device_is_compatible(void *node,const char *name){return node!=NULL;}
static void spi_message_add_tail(struct spi_transfer*t,struct spi_message*m){m->list[m->n++]=t;}
static unsigned test(const struct spi_mem_op *op, int board){
 unsigned tmpbufsize=1+op->addr.nbytes+op->dummy.nbytes,xferpos=0,totalxferlen=0;
 struct spi_transfer xfers[4]={0};struct spi_message msg={0};
 struct node node={{board?&msg:NULL}}, *ctlr=&node;
 struct spi_mem device={&node},*mem=&device;
 u8 tmpbuf[32]={0};bool join_header;
'''
tail=r'''
 unsigned i,j;
 printf("%u:",msg.n);
 for(i=0;i<msg.n;i++){
   struct spi_transfer*t=msg.list[i];
   if(t->rx_buf)printf("rx/%u/%u",t->len,t->rx_nbits);
   else if(t->tx_buf==op->data.buf.out)printf("tx/%u/%u",t->len,t->tx_nbits);
   else for(j=0;j<t->len;j++)printf("%u.%02x ",t->tx_nbits,((u8*)t->tx_buf)[j]);
 }
 printf("=%u\n",totalxferlen);
 return 0;
}
int main(){
 unsigned c,w,a,aw,d,dw,b,dir,n,board;struct spi_mem_op op={0};
 while(scanf("%u%u%u%u%u%u%u%u%u%u",&c,&w,&a,&aw,&d,&dw,&b,&dir,&n,&board)==10){
  op.cmd.opcode=c;op.cmd.buswidth=w;op.addr.nbytes=a;op.addr.buswidth=aw;op.addr.val=0x91a3f8;
  op.dummy.nbytes=d;op.dummy.buswidth=dw;op.data.dir=dir;op.data.nbytes=n;op.data.buswidth=b;op.data.buf.in=&op;
  test(&op,board);
 }
 return 0;
}'''
cases=[];counts=[]
for path in sys.argv[2:]:
 lines=[tuple(map(int,l.split())) for l in Path(path).read_text().splitlines()]
 counts.append((path,lines));cases.extend([l[:-1]+(1,) for l in lines])
for op in [3,11,19,15,2,6,0x1f,0x84,0xd8,0x10,0x9f]:
 for width in [1,2,4]:
    for direction in [0,1,2]:
        for board in (0,1):cases.append((op,1,3,1,1,1,width,direction,2048 if direction else 0,board))
def run(name):
 code=Path('eco302/'+name+'-spi.c').read_text()
 start=code.index('join_header = op->' if name=='after' else 'tmpbuf[0] = op->cmd.opcode;')
 code=code[start:code.index('ret = spi_sync(mem->spi, &msg);',start)]
 with tempfile.TemporaryDirectory() as d:
    p=Path(d); (p/'probe.c').write_text(h+code+tail)
    subprocess.run([*sys.argv[1].split(),'-O1',p/'probe.c','-o',p/'probe.exe'],check=True)
    out=subprocess.check_output([p/'probe.exe'],input=''.join(' '.join(map(str,l))+'\n' for l in cases),text=True).splitlines()
    assert len(out)==len(cases)
    return dict(zip(cases,out))
a,b=run('before'),run('after')
for k in cases:
 assert a[k][1:]==b[k][1:],k
 assert 0<int(b[k][0])<=int(a[k][0])
 if k[7]==2 or k[-1]==0 or k[0] not in (3,11,19,15) or (k[7] and k[6]!=1):assert a[k]==b[k]
print('PASS byte order, widths, lengths, direction and fallback:',len(a),'cases')
for path,lines in counts:
 x,y=[sum(l[-1]*int(m[l[:-1]+(1,)][0]) for l in lines) for m in (a,b)]
 print(path,sum(l[-1] for l in lines),'operations, SPI transfers',x,y,'reduction %.2f%%'%(100*(1-y/x)))