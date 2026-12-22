set -eu
mkdir -p perf
arm-linux-gnueabi-gcc -march=armv5te -mtune=arm926ej-s -marm -Os -static -nostdlib -fno-builtin -fno-strict-aliasing -fomit-frame-pointer -fno-stack-protector -fno-pie -no-pie -Wl,-e,_start,-s,--build-id=none,-z,max-page-size=4096 -o perf/recover r3recovery.c
file perf/recover
wc -c perf/recover