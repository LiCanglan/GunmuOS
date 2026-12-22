"""Apply to the Eco 6.1 R7 Linux 5.4.302 sources after panel.py."""
from pathlib import Path
import sys

p = Path(sys.argv[1]) / 'drivers/tty/vt/vt.c'
s = p.read_text()
fn = 'static void vt_console_print(struct console *co, const char *b, unsigned count)'
if 'epass_bootlog_setup' not in s:
    a = s.index(fn)
    b = s.index('static struct tty_driver *vt_console_device', a)
    chunk = s[a:b]
    def change(old, new):
        global chunk
        assert chunk.count(old) == 1, old
        chunk = chunk.replace(old, new)
    change(fn, '''/* The EPASS compositor owns the LCD after boot. Keep printk on
 * serial and in the log buffer, and leave ordinary VT writes alone. */
static bool epass_bootlog __ro_after_init;

static int __init epass_bootlog_setup(char *value)
{
	return kstrtobool(value, &epass_bootlog) == 0;
}
__setup("epass_bootlog=", epass_bootlog_setup);

''' + fn)
    change('int kmsg_console;', 'int kmsg_console;\n\tunsigned int columns;')
    change('if (!printable)', 'if (!printable || (epass_bootlog && system_state >= SYSTEM_RUNNING))')
    change('start = (ushort *)vc->vc_pos;\n\tstart_x = vc->vc_x;\n\tcnt = 0;\n\twhile (count--) {',
           '''/* 360 visible pixels on a rotated, padded 384-pixel scanout. */
	columns = vc->vc_cols;
	if (epass_bootlog && columns == 48 && vc->vc_rows == 40)
		columns = 45;
	start = (ushort *)vc->vc_pos;
	start_x = vc->vc_x;
	cnt = 0;
	while (count--) {''')
    change('if (vc->vc_x == vc->vc_cols - 1)', 'if (vc->vc_x >= columns - 1)')
    p.write_text(s[:a]+chunk+s[b:])
