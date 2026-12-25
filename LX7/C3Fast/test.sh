set -eu
cd "$(dirname "$0")"
base=../system
d=$(mktemp -d)
mkdir -p "$d"
sed '/^#include "/{ /c3.inc/b; /stream.inc/b; d; }' "$base/gm/net.c" >"$d/net_host.inc"
gcc -O2 -pthread -I"$d" -I"$base/gm" test.c -o "$d/stream"
timeout 12 "$d/stream"

gcc -O2 -I"$base/port" http_test.c -o "$d/http"
"$d/http"
