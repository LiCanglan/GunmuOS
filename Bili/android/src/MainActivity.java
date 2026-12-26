package os.gunmu.usb;
import android.app.*;
import android.os.*;
import android.content.*;
import android.hardware.usb.*;
import android.widget.*;
import android.view.*;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import java.util.Locale;

public final class MainActivity extends Activity {
    static final String GRANT="os.gunmu.usb.GRANT";
    static final int MINT=0xff68f2d0,INK=0xff0b1726,WHITE=0xfff6fbff,GREY=0xffb0c3d7;
    LinearLayout sheet;
    TextView status,count;
    Button button;
    UsbManager usb;
    Handler h=new Handler(Looper.getMainLooper());
    boolean waiting;
    String hint="";
    static UsbDevice find(UsbManager usb){
        UsbDevice one=null;
        for(UsbDevice d:usb.getDeviceList().values())if(d.getVendorId()==7531&&d.getProductId()==515){
            if(one!=null)return null;
            one=d;
        }
        return one;
    }
    final BroadcastReceiver permission=new BroadcastReceiver(){
        public void onReceive(Context c,Intent i){
            if(!waiting||!GRANT.equals(i.getAction()))return;
            waiting=false;
            UsbDevice d=find(usb);
            if(d!=null&&usb.hasPermission(d))connect();
            else hint="未获得 USB 权限，请重试";
        }
    };
    void connect(){
        try{startForegroundService(new Intent(this,Bridge.class));hint="";}
        catch(RuntimeException e){hint="请在前台重新连接";}
    }
    int dp(int n){return Math.round(getResources().getDisplayMetrics().density*n);}
    TextView label(String s,int size,int color,int pad){
        TextView t=new TextView(this);t.setText(s);t.setTextSize(size);t.setTextColor(color);
        t.setPadding(0,dp(pad),0,0);t.setLineSpacing(dp(3),1);sheet.addView(t);return t;
    }
    final Runnable update=new Runnable(){
        public void run(){
            boolean on=Bridge.active,plug=find(usb)!=null;
            if(!plug){hint="";waiting=false;}
            status.setText(on?Bridge.state:!plug?"等待通行证接入":waiting?"等待 USB 授权":!hint.isEmpty()?hint:Bridge.state);
            count.setText(String.format(Locale.CHINA,"本次中继    %.2f MiB",Bridge.bytes/1048576.0));
            button.setText(on?"停止中继":"启动网络桥");
            button.setEnabled(on||(plug&&!waiting));button.setAlpha(button.isEnabled()?1f:0.45f);
            h.postDelayed(this,450);
        }
    };
    public void onCreate(Bundle b){
        super.onCreate(b);usb=getSystemService(UsbManager.class);
        ScrollView view=new ScrollView(this);view.setBackgroundColor(INK);
        view.setOnApplyWindowInsetsListener((v,insets)->{
            v.setPadding(insets.getSystemWindowInsetLeft(),insets.getSystemWindowInsetTop(),insets.getSystemWindowInsetRight(),insets.getSystemWindowInsetBottom());return insets;
        });
        sheet=new LinearLayout(this);sheet.setOrientation(LinearLayout.VERTICAL);
        sheet.setPadding(dp(26),dp(24),dp(26),dp(30));view.addView(sheet);setContentView(view);
        label("INTERTIDAL /   LX7      +      USB",13,MINT,10).setLetterSpacing(.09f);
        label("潮间带网络桥",34,WHITE,10).setTypeface(Typeface.DEFAULT_BOLD);
        status=label("",21,MINT,40);
        count=label("",15,GREY,6);
        button=new Button(this);button.setTextSize(17);button.setTextColor(INK);
        GradientDrawable bg=new GradientDrawable();bg.setColor(MINT);bg.setCornerRadius(dp(16));button.setBackground(bg);
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,dp(56));lp.topMargin=dp(26);sheet.addView(button,lp);
        label("接入方式",18,WHITE,38).setTypeface(Typeface.DEFAULT_BOLD);
        label("01    在通行证打开哔哩哔哩，选择电脑网络桥（USB）。",16,GREY,13);
        label("02    手机开启 OTG，用数据线接入通行证，无需开启系统 USB 网络共享。",16,GREY,14);
        label("03    点击启动并允许 USB 访问。扫码、选片和播放都在通行证完成。",16,GREY,14);
        label("会使用手机当前网络及流量。下载的视频只保存在通行证上。",13,GREY,26);
        if(Build.VERSION.SDK_INT>=33)registerReceiver(permission,new IntentFilter(GRANT),Context.RECEIVER_NOT_EXPORTED);
        else registerReceiver(permission,new IntentFilter(GRANT));
        button.setOnClickListener(v->{
            if(Bridge.active){stopService(new Intent(this,Bridge.class));return;}
            UsbDevice d=find(usb);if(d==null)return;
            if(usb.hasPermission(d)){connect();return;}
            waiting=true;
            try{usb.requestPermission(d,PendingIntent.getBroadcast(this,1,new Intent(GRANT).setPackage(getPackageName()),PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE));}
            catch(RuntimeException e){waiting=false;hint="USB 授权失败，请重新接入";}
        });
    }
    protected void onResume(){super.onResume();h.post(update);}
    protected void onPause(){h.removeCallbacks(update);super.onPause();}
    protected void onDestroy(){unregisterReceiver(permission);super.onDestroy();}
}
