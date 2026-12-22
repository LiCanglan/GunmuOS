package os.gunmu.usb;
import java.io.*;
import java.net.*;
import java.nio.*;
import java.util.*;
import java.util.regex.*;
import java.util.zip.CRC32;
import javax.net.ssl.HttpsURLConnection;

final class Relay implements Closeable {
    interface IO { byte[] exchange(byte[] reply) throws IOException; }
    interface Stats { void tick(String text,long bytes); }
    final IO io; final Stats stats;
    long total, lastMedia;
    volatile boolean closed;
    volatile Socket socket;
    volatile HttpsURLConnection media;
    InputStream in;
    String previous;
    int at, length;
    Relay(IO io,Stats s){this.io=io; stats=s;}
    static void require(boolean good)throws IOException{if(!good)throw new IOException("Invalid frame");}
    static ByteBuffer le(byte[] b){return ByteBuffer.wrap(b).order(ByteOrder.LITTLE_ENDIAN);}
    static int crc(byte[] b,int off){CRC32 c=new CRC32();c.update(b,off,b.length-off);return (int)c.getValue();}
    static byte[] frame(int id,byte[] body){
        byte[] p=new byte[24+body.length];
        le(p).putInt(0x45504153).putShort((short)1).putShort((short)78).putInt(0).putInt(id).putInt(body.length).putInt(crc(body,0)).put(body);
        return p;
    }
    static byte[] unwrap(int id,byte[] raw)throws IOException{
        require(raw.length>=24);
        ByteBuffer b=le(raw);
        require(b.getInt()==0x45504153 && b.getShort()==1 && b.getShort()==79);
        b.getInt();
        require(b.getInt()==id && b.getInt()==raw.length-24 && b.getInt()==crc(raw,24));
        return Arrays.copyOfRange(raw,24,raw.length);
    }
    static boolean allowed(String h,boolean video){
        if(h==null || h.length()>191 || !h.matches("[a-z0-9-]+(\\.[a-z0-9-]+)+"))return false;
        if(h.endsWith(".bilivideo.com")||h.endsWith(".bilivideo.cn")||h.endsWith(".akamaized.net"))return true;
        return !video && (h.equals("api.bilibili.com")||h.equals("passport.bilibili.com")||h.equals("comment.bilibili.com")||h.endsWith(".hdslb.com")||h.endsWith(".biliimg.com"));
    }
    static boolean external(InetAddress ip){
        if(ip.isAnyLocalAddress()||ip.isLoopbackAddress()||ip.isLinkLocalAddress()||ip.isSiteLocalAddress()||ip.isMulticastAddress())return false;
        byte[] a=ip.getAddress();
        return a.length==4 ? a[0]!=0 && (a[0]&255)<224 && !(a[0]==100 && (a[1]&192)==64) : (a[0]&254)!=252;
    }
    void closeSocket(){Socket s=socket;socket=null;if(s!=null)try{s.close();}catch(IOException ignored){}}
    void drop(){HttpsURLConnection c=media;media=null;previous=null;in=null;if(c!=null)c.disconnect();}
    public void close(){closed=true;closeSocket();drop();}
    byte[] tunnel(int op,byte[] data,int cap)throws IOException{
        if(op==2){
            closeSocket();
            String h=new String(data,"US-ASCII");
            require(allowed(h,false));
            for(InetAddress ip:InetAddress.getAllByName(h)){
                if(!external(ip)||closed)continue;
                Socket s=new Socket();
                socket=s;
                try{s.connect(new InetSocketAddress(ip,443),3300);s.setSoTimeout(6800);s.setTcpNoDelay(true);return new byte[0];}
                catch(IOException ex){closeSocket();}
            }
            throw new IOException("Connect");
        }
        if(op==5){closeSocket();return new byte[0];}
        Socket s=socket;
        require(s!=null);
        if(op==3){
            require(data.length>0&&data.length<=6000);
            s.getOutputStream().write(data);return new byte[0];
        }
        require(op==4&&cap>0&&cap<=16384);
        byte[] b=new byte[Math.min(12288,cap)];int got=s.getInputStream().read(b);
        return Arrays.copyOf(b,Math.max(0,got));
    }
    static final Pattern RANGE=Pattern.compile("bytes (\\d+)-(\\d+)/(\\d+)");
    static int size(String range,int start)throws IOException{
        Matcher m=RANGE.matcher(range==null?"":range);require(m.matches());
        long n=Long.parseLong(m.group(3));
        require(n<=Integer.MAX_VALUE&&start>=0&&n>start&&Long.parseLong(m.group(1))==start&&Long.parseLong(m.group(2))==n-1);
        return (int)n;
    }
    void openMedia(String uri,int start)throws IOException{
        drop();
        URL url=new URL(uri);String h=url.getHost();
        require(url.getProtocol().equals("https") && (url.getPort()==-1||url.getPort()==443) && url.getUserInfo()==null && url.getRef()==null && allowed(h,true));
        for(InetAddress ip:InetAddress.getAllByName(h))require(external(ip));
        HttpsURLConnection c=(HttpsURLConnection)url.openConnection();
        media=c;c.setUseCaches(false);c.setInstanceFollowRedirects(false);
        c.setConnectTimeout(4000);c.setReadTimeout(5500);
        c.setRequestProperty("Range","bytes="+start+"-");
        c.setRequestProperty("Accept-Encoding","identity");
        c.setRequestProperty("Referer","https://www.bilibili.com/");
        c.setRequestProperty("User-Agent","Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36");
        require(c.getResponseCode()==206);
        length=size(c.getHeaderField("Content-Range"),start);
        in=c.getInputStream();previous=uri;at=start;
    }
    byte[] range(byte[] data,int pos,int cap)throws IOException{
        require(pos>=0&&cap>0&&cap<=131072&&data.length>=12&&data.length<=4098);
        int n=data.length;
        require(data[n-1]==0&&data[n-2]==0);
        for(int i=0;i<n-2;i++)require(data[i]>32 && data[i]!=127 && data[i]!='\\');
        String uri=new String(data,0,n-2,"US-ASCII");
        for(int attempt=0;;attempt++){
            try{
                if(!uri.equals(previous)||pos!=at||in==null)openMedia(uri,pos);
                byte[] b=new byte[Math.min(length-pos,cap)];
                require(b.length>0);
                new DataInputStream(in).readFully(b);
                at+=b.length;lastMedia=System.nanoTime();
                if(at==length)drop();
                return b;
            }catch(IOException err){drop();if(attempt!=0||closed||err instanceof SocketTimeoutException)throw err;}
        }
    }
    byte[] reply(int id,int rel,int size,int flags,byte[] data,int n){
        byte[] out=new byte[20+n];
        le(out).putInt(id).putInt(rel).putInt(size).putInt((int)(System.currentTimeMillis()/1000)).putInt(flags).put(data,rel,n);
        return out;
    }
    void process(byte[] msg)throws IOException{
        require(msg.length>=20);
        ByteBuffer h=le(msg);require(h.getInt()==0x314e4d47);
        int seq=h.getInt(),off=h.getInt(),cap=h.getInt(),kind=h.getInt();
        if(seq==0)return;
        byte[] p=Arrays.copyOfRange(msg,20,msg.length),data;
        try{
            if(kind==1)data=range(p,off,cap);
            else{require(kind>=2&&kind<=5&&p.length==off);data=tunnel(kind,p,cap);}
        }catch(IOException|RuntimeException e){
            if(kind==1)drop();else closeSocket();
            io.exchange(reply(seq,0,0,kind==1?3:1,new byte[0],0));
            stats.tick("网络中断，请在通行证重试",total);return;
        }
        total+=data.length+p.length;
        if(kind==1){
            for(int i=0;i<data.length;i+=12288){
                int n=Math.min(12288,data.length-i);
                io.exchange(reply(seq,i,length,i+n==data.length?1:0,data,n));
            }
        }else io.exchange(reply(seq,0,data.length,0,data,data.length));
        stats.tick(kind==1?"正在转发视频流":"网络桥已连接",total);
    }
    void run()throws IOException,InterruptedException{
        int idle=0;
        byte[] poll=new byte[0];
        while(!closed&&!Thread.currentThread().isInterrupted()){
            byte[] b=io.exchange(poll);require(b.length>=20&&le(b).getInt()==0x314e4d47);
            if(le(b).getInt(4)==0){
                if(in!=null&&System.nanoTime()-lastMedia>15000000000L)drop();
                Thread.sleep(idle++<30?3:22);
            }else{idle=0;process(b);}
        }
    }
}

