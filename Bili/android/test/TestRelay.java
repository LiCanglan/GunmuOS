package os.gunmu.usb;
import java.util.*;
import java.io.*;
import java.net.*;
public class TestRelay {
    static byte[] msg(int kind,int offset,int cap,byte[] p){
        byte[] b=new byte[20+p.length];Relay.le(b).putInt(0x314e4d47).putInt(27).putInt(offset).putInt(cap).putInt(kind).put(p);return b;
    }
    public static void main(String...args)throws Exception{
        ArrayList<byte[]> got=new ArrayList<>();
        try(Relay r=new Relay(b->{got.add(b);return new byte[20];},(s,n)->{})){
            byte[] data=new byte[148200];new Random(13).nextBytes(data);
            byte[] f=Relay.frame(100,data);Relay.le(f).putShort(6,(short)79);
            assert Arrays.equals(Relay.unwrap(100,f),data);
            f[29]^=1;
            try{Relay.unwrap(100,f);throw new AssertionError();}catch(IOException pass){}
            assert Relay.size("bytes 128-1000/1001",128)==1001;
            try{Relay.size("bytes 0-1000/1001",128);throw new AssertionError();}catch(IOException pass){}
            assert !Relay.allowed("api.bilibili.com.attacker.org",false);
            assert !Relay.external(InetAddress.getByName("127.0.0.1"));
            r.in=new ByteArrayInputStream(data);r.length=data.length;r.previous="https://cdn.bilivideo.com/test.mp4";
            byte[] uri=(r.previous+"\0\0").getBytes("US-ASCII");
            for(int start:new int[]{0,131072}){
                got.clear();r.process(msg(1,start,131072,uri));
                int rel=0;
                for(byte[] b:got){
                    assert b.length+24<=16384&&Relay.le(b).getInt(4)==rel&&Relay.le(b).getInt(8)==data.length;
                    assert Arrays.equals(Arrays.copyOfRange(data,start+rel,start+rel+b.length-20),Arrays.copyOfRange(b,20,b.length));
                    rel+=b.length-20;assert Relay.le(b).getInt(16)==(rel==Math.min(data.length-start,131072)?1:0);
                }
                assert rel==Math.min(data.length-start,131072);
            }
            assert r.in==null;
            got.clear();r.process(msg(1,0,400,("https://localhost/test.mp4\0\0").getBytes()));
            assert Relay.le(got.get(0)).getInt(16)==3;
            System.out.println("PASS EPM + GMN1, CRC, 128KiB range split, last chunk, invalid range, disallowed host");
            if(args.length>0){
                byte[] host="api.bilibili.com".getBytes();
                got.clear();r.process(msg(2,host.length,0,host));
                assert Relay.le(got.get(0)).getInt(16)==0;
                r.process(msg(5,0,0,new byte[0]));assert r.socket==null;
                System.out.println("PASS TCP 443 connect/close");
            }
        }
    }
}
