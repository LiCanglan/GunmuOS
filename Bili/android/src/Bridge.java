package os.gunmu.usb;
import android.app.*;
import android.os.*;
import android.content.*;
import android.hardware.usb.*;
import java.io.*;
import java.util.Arrays;
public final class Bridge extends Service {
    static volatile String state="通行证已接入";
    static volatile long bytes;
    static volatile boolean active;
    volatile boolean done;
    Thread thread;
    public IBinder onBind(Intent i){return null;}
    public int onStartCommand(Intent i,int flags,int id){
        if(i!=null&&"stop".equals(i.getAction())){stopSelf();return START_NOT_STICKY;}
        if(thread!=null)return START_NOT_STICKY;
        UsbManager u=getSystemService(UsbManager.class);
        UsbDevice d=MainActivity.find(u);
        if(d==null||!u.hasPermission(d)){state="未获得 USB 权限";stopSelf();return START_NOT_STICKY;}
        NotificationManager nm=getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("bridge","USB 中继",NotificationManager.IMPORTANCE_LOW));
        PendingIntent stop=PendingIntent.getService(this,2,new Intent(this,Bridge.class).setAction("stop"),PendingIntent.FLAG_IMMUTABLE);
        PendingIntent ui=PendingIntent.getActivity(this,3,new Intent(this,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),PendingIntent.FLAG_IMMUTABLE);
        Notification n=new Notification.Builder(this,"bridge").setSmallIcon(R.drawable.link).setContentTitle("潮间带网络桥")
            .setContentText("正在为通行证中继网络").setContentIntent(ui).setOngoing(true)
            .addAction(new Notification.Action.Builder((android.graphics.drawable.Icon)null,"停止",stop).build()).build();
        try{startForeground(13,n);}catch(RuntimeException e){state="启动失败，请重新授权";stopSelf();return START_NOT_STICKY;}
        bytes=0;state="正在连接";active=true;
        thread=new Thread(()->run(u,d),"LX7-USB");thread.start();
        return START_NOT_STICKY;
    }
    void run(UsbManager u,UsbDevice d){
        UsbDeviceConnection c=null;UsbInterface face=null;
        try{
            UsbEndpoint rx=null,tx=null;
            for(int j=0;j<d.getInterfaceCount();j++){
                UsbInterface f=d.getInterface(j);
                if(f.getInterfaceClass()!=255)continue;
                rx=tx=null;
                for(int k=0;k<f.getEndpointCount();k++){
                    UsbEndpoint e=f.getEndpoint(k);
                    if(e.getType()!=UsbConstants.USB_ENDPOINT_XFER_BULK)continue;
                    if(e.getAddress()==129)rx=e;
                    if(e.getAddress()==2)tx=e;
                }
                if(rx!=null&&tx!=null){face=f;break;}
            }
            Relay.require(face!=null);
            c=u.openDevice(d);Relay.require(c!=null&&c.claimInterface(face,true));
            try(Relay link=new Relay(new Bulk(c,rx,tx),(s,b)->{if(!done){state=s;bytes=b;}})){
                if(!done)link.run();
            }
        }catch(Exception e){if(!done)state="连接中断，请确认已选电脑网络桥后重试";}
        finally{
            if(c!=null){if(face!=null)c.releaseInterface(face);c.close();}
            if(!done)stopSelf();
        }
    }
    public void onDestroy(){
        done=true;active=false;
        if(thread!=null){thread.interrupt();if(!state.startsWith("连接中断"))state="已停止中继";}
        super.onDestroy();
    }
    final class Bulk implements Relay.IO {
        UsbDeviceConnection c;UsbEndpoint rx,tx;int id=1000;
        byte[] buf=new byte[8192];
        Bulk(UsbDeviceConnection c,UsbEndpoint r,UsbEndpoint w){this.c=c;rx=r;tx=w;}
        public byte[] exchange(byte[] msg)throws IOException{
            Relay.require(!done);
            byte[] req=Relay.frame(++id,msg);
            Relay.require(c.bulkTransfer(tx,req,req.length,2500)==req.length);
            int count=0,need=24,packet=rx.getMaxPacketSize(),zeros=0;
            while(count<need){
                int n=((need-count+packet-1)/packet)*packet;
                Relay.require(n>0&&count+n<=buf.length&&!done);
                int got=c.bulkTransfer(rx,buf,count,n,2500);
                if(got==0&&zeros++<2)continue;
                Relay.require(got>0);count+=got;
                if(count>=24){need=24+Relay.le(buf).getInt(16);Relay.require(need>=24&&need<=buf.length);}
            }
            byte[] ack=Relay.unwrap(id,Arrays.copyOf(buf,count));
            if(id==1001&&!done)state="网络桥已连接";
            return ack;
        }
    }
}
