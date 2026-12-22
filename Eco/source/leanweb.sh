cd /opt/eco
exec >/dev/kmsg 2>&1
echo EPASS:usb-test >/dev/kmsg
if [ ! -f /var/run/dropbear.pid ]; then echo EPASS:net-idle; fi
if [ -n "$(ls /sys/class/udc)" ]; then
sh /opt/eco/usb rndis
sleep 1
if [ -d /sys/class/net/usb0 ] && [ -s /var/run/dropbear.pid ] && kill -0 "$(cat /var/run/dropbear.pid)"; then echo EPASS:net-on >/dev/kmsg; fi
sh /opt/eco/usb none
sleep 1
if [ ! -d /sys/class/net/usb0 ] && [ ! -f /var/run/dropbear.pid ]; then echo EPASS:net-off >/dev/kmsg; fi
else echo EPASS:net-off >/dev/kmsg; fi
sh /opt/eco/usb check
echo EPASS:usb-check1-$? >/dev/kmsg
sh /opt/eco/usb check
echo EPASS:usb-check2-$? >/dev/kmsg
g=/sys/kernel/config/usb_gadget/g1
sh /opt/eco/usb mtp
if [ -d "$g/functions/ffs.mtp" ] && [ -e /dev/ffs-mtp/ep0 ]; then echo EPASS:mtp-first >/dev/kmsg; fi
sh /opt/eco/usb web
echo EPASS:web-start-$? >/dev/kmsg
sleep 2
if [ ! -e "$g/configs/c.1/ffs.mtp" ]; then echo EPASS:mtp-released >/dev/kmsg; fi
sh /opt/eco/usb mtp
if [ -d "$g/functions/ffs.mtp" ] && [ -e /dev/ffs-mtp/ep0 ]; then echo EPASS:mtp-restored >/dev/kmsg; fi
sh /opt/eco/usb web
echo EPASS:fast-web-$? >/dev/kmsg
sh /opt/eco/usb mtp
if [ -e /dev/ffs-mtp/ep0 ]; then echo EPASS:fast-mtp >/dev/kmsg; fi
sh /opt/eco/usb none 2>/dev/null
if [ ! -e /tmp/eco.webpid ] && [ ! -e /tmp/web.ready ] && [ ! -d /sys/kernel/config/usb_gadget/epweb ] && [ ! -e /dev/ffs-epass/ep0 ]; then
    echo EPASS:web-clean >/dev/kmsg
fi
ln -s /root /assets/linked
./webusb pipe <device > /tmp/info
echo EPASS:info-$? >/dev/kmsg
busybox wc -c /tmp/info >/dev/kmsg
./webusb pipe <frames >/tmp/result
echo EPASS:transfer-$? >/dev/kmsg

busybox cmp /tmp/result expected
echo EPASS:compare-$? >/dev/kmsg
test -f /tmp/eco.refresh && echo EPASS:reload-ok >/dev/kmsg
test ! -f /assets/round/.eco-usb.part && echo EPASS:partial-cleared >/dev/kmsg
cat /assets/round/test.txt >/dev/kmsg
echo EPASS:lab-finished >/dev/kmsg
sleep 60
