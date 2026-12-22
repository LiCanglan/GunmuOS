#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
if [[ ! -d system/third_party || ! -d gm-net || ! -d p9-overlay ]];then
 echo "Use the full GunmuOS-LX7P-P9P-Source archive and run bash build-p9.sh HSD" >&2
 exit 2
fi
exec bash build-p9.sh "$@"
