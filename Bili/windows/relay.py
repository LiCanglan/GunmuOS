"""WinUSB HTTPS GET relay. No media, UI rendering, account database or API logic."""
import struct,time,threading,sys,re
from urllib.parse import urlsplit
import requests
from wire import Link
MAGIC=0x314e4d47
H={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36','Referer':'https://www.bilibili.com/','Accept-Encoding':'identity'}
import socket,ipaddress
class ByteTunnel:
    def __init__(self):
        self.conn=None
    def close(self):
        if self.conn:self.conn.close()
        self.conn=None
    def transfer(self,kind,msg,cap):
        if kind==2:
            self.close()
            h=msg.decode('ascii')
            if not re.fullmatch(r'[a-z0-9-]+(?:\.[a-z0-9-]+)+',h) or len(h)>191:raise ValueError()
            if h not in ('api.bilibili.com','passport.bilibili.com','comment.bilibili.com') and not h.endswith(('.bilivideo.com','.bilivideo.cn','.hdslb.com','.biliimg.com','.akamaized.net')):raise ValueError()
            for x in socket.getaddrinfo(h,443,socket.AF_INET,socket.SOCK_STREAM):
                ip=x[4][0]
                if not ipaddress.ip_address(ip).is_global:continue
                try:self.conn=socket.create_connection((ip,443),timeout=4);break
                except OSError:continue
            if not self.conn:raise ConnectionError()
            self.conn.settimeout(7)
            self.conn.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        elif kind==5:self.close()
        elif kind==3 and self.conn and 0<len(msg)<=6000:self.conn.sendall(msg)
        elif kind==4 and self.conn and 0<cap<=16384:return self.conn.recv(cap)
        else:raise ValueError()
        return b''
    def exchange(self,request,send):
        magic,seq,n,cap,kind=struct.unpack_from('<5I',request)
        try:
            if len(request)!=20+n:raise ValueError()
            b=self.transfer(kind,request[20:],cap)
        except (ValueError,OSError):
            self.close();send(struct.pack('<5I',seq,0,0,int(time.time()),1));raise ValueError('中继断开')
        send(struct.pack('<5I',seq,0,len(b),int(time.time()),0)+b)
        return max(1,len(b)+n)


class Transport:
    def __init__(self):
        self.tunnel=ByteTunnel()
        self.s=requests.Session()
        self.s.trust_env=False
        self.stream=None;self.uri='';self.pos=0;self.size=0
    def clear(self):
        if self.stream:self.stream.close()
        self.stream=None;self.s.cookies.clear()
    def request(self,url,cookie,off,cap,ranged):
        u=urlsplit(url)
        if u.scheme!='https' or u.port not in (None,443) or u.username or u.password:raise ValueError()
        host=u.hostname or ''
        api=host in ('api.bilibili.com','passport.bilibili.com','comment.bilibili.com')
        if not api and not host.endswith(('.bilivideo.com','.bilivideo.cn','.hdslb.com','.biliimg.com','.akamaized.net')):raise ValueError()
        if not 0<cap<=1048576 or not 0<=off<=0x7fffffff:raise ValueError()
        if ranged and self.stream is not None and self.uri==url and self.pos==off:
            r=self.stream
        else:
            self.clear()
            headers=H.copy()
            if api and cookie:headers['Cookie']=cookie
            if ranged:headers['Range']='bytes=%d-'%off
            r=self.s.get(url,headers=headers,stream=True,allow_redirects=False,timeout=(5,8))
            self.s.cookies.clear()
            if not ranged:
                with r:
                    if r.status_code!=200:raise ValueError('HTTP '+str(r.status_code))
                    data=r.raw.read(cap+1,decode_content=True)
                    if len(data)>cap or not data:raise ValueError('响应超出设备缓冲区')
                    return data,len(data)
            self.stream=r;self.uri=url;self.pos=off
            m=re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)',r.headers.get('Content-Range',''))
            if r.status_code!=206 or not m or int(m[1])!=off:raise ValueError('不支持分段读取')
            self.size=int(m[3])
        n=min(cap,self.size-off)
        if n<=0:raise ValueError()
        b=r.raw.read(n);self.pos+=len(b)
        if len(b)!=n:raise ValueError('传输中断')
        return b,self.size
    def exchange(self,request,send):
        magic,seq,off,cap,kind=struct.unpack_from('<5I',request)
        if magic!=MAGIC:raise ValueError()
        if not seq:return 0
        if kind>=2:return self.tunnel.exchange(request,send)
        try:
            uri,cookie,end=request[20:].split(b'\0')
            if end or kind>1:raise ValueError()
            data,size=self.request(uri.decode('ascii'),cookie.decode('ascii'),off,cap,kind)
        except Exception:
            self.clear();send(struct.pack('<5I',seq,0,0,int(time.time()),3));raise
        for i in range(0,len(data),24576):
            b=data[i:i+24576]
            send(struct.pack('<5I',seq,i,size,int(time.time()),int(i+len(b)==len(data)))+b)
        return len(data)
running=True
state='等待连接'
received=0
def worker():
    global state,received
    while running:
        tr=Transport()
        try:
            with Link() as conn:
                state='已连接，等待通行证发起请求'
                def io(data):return conn.request(78,data,79)
                while running:
                    r=io(b'')
                    try:n=tr.exchange(r,io)
                    except (ValueError,requests.RequestException) as ex:
                        state=str(ex) if isinstance(ex,ValueError) and str(ex).startswith('HTTP ') else '请求失败，请在通行证重试'
                        time.sleep(.18);continue
                    if n:
                        state='已连接，网络中继正常';received+=n
                    else:time.sleep(.003 if tr.tunnel.conn else .018)
        except Exception as e:
            state='等待通行证连接' if isinstance(e,RuntimeError) else '请检查运行库版本或 USB 占用'
            time.sleep(1)
        finally:tr.tunnel.close();tr.clear();tr.s.close()
def gui():
    import tkinter as tk
    global running
    r=tk.Tk();r.title('滚木 OS  ·  USB 网络桥');r.configure(bg='#101825');r.resizable(False,False)
    def line(txt,n,c):
        w=tk.Label(r,text=txt,fg=c,bg='#101825',font=('Microsoft YaHei UI',n),anchor='w')
        w.pack(padx=24,pady=8,fill='x');return w
    line('USB   /   网络中继   1.2',18,'#ff92b6')
    status=line(state,12,'#78e5fc')
    count=line('',10,'#e5efff')
    line('在通行证上打开哔哩哔哩，然后连接 USB 数据线。',10,'#c7d6e6')
    line('LX7 新版使用通行证本机 TLS。关闭窗口即可停止中继。',10,'#c7d6e6')
    def tick():
        status.configure(text=state);count.configure(text='本次转发   %.2f MiB'%(received/1048576));r.after(350,tick)
    threading.Thread(target=worker,daemon=True).start()
    tick();r.mainloop();running=False
if __name__=='__main__':
    if '--test-network' in sys.argv:
        try:
            t=Transport();data,n=t.request('https://api.bilibili.com/x/web-interface/nav','',0,262144,0)
            sys.exit(0 if n>0 else 1)
        except Exception:sys.exit(2)
    else:gui()
