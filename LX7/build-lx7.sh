#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
jobs=${JOBS:-5}
(
cd gm-net
mkdir -p obj
cd obj
CFLAGS='-mcpu=arm926ej-s -marm -mfloat-abi=soft -mno-unaligned-access -ffunction-sections -fdata-sections -I.. -I../tls/include -I../jent'
arm-none-eabi-gcc $CFLAGS -O0 -Werror=implicit-function-declaration -c ../jent/src/*.c
arm-none-eabi-gcc $CFLAGS -DMBEDTLS_CONFIG_FILE='"gm_tls.h"' -O2 -c ../tls/library/{aes,asn1parse,asn1write,bignum,bignum_core,bignum_mod,bignum_mod_raw,cipher,cipher_wrap,constant_time,ctr_drbg,ecdh,ecdsa,ecp,ecp_curves,ecp_curves_new,gcm,md,oid,pk,pk_wrap,pkparse,pk_ecc,platform,platform_util,rsa,rsa_alt_helpers,sha256,sha512,ssl_ciphersuites,ssl_client,ssl_msg,ssl_tls,ssl_tls12_client,x509,x509_crt,x509_create}.c
arm-none-eabi-ar rcs ../libgmtls.a *.o
)
brand=${1:-HSD}
case "$brand" in HSD) lcd=1;; BOE) lcd=2;; WANG) lcd=0;; *) echo 'HSD / BOE / WANG'; exit 2;; esac
mkdir -p tf-system
cp -a system/. tf-system/
cp -a tf-overlay/. tf-system/
build() {
  cmake -S "$1" -B "build-$1-$brand" -G Ninja -DCMAKE_TOOLCHAIN_FILE="$PWD/$1/toolchain-arm-suniv.cmake" -DGM_DEFAULT_LCD="$lcd" -DEPASS_FW_TAG="$3$brand" -DGM_SD_ONLY="$2"
  cmake --build "build-$1-$brand" -j "$jobs"
}
build system OFF INTERTIDAL-LX7P-
build tf-system ON INTERTIDAL-LX7PT
