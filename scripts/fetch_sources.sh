#!/bin/bash
# Fetch original Standoff 2 builds from archive.org into phone storage.
set -u
DEST=${DEST:-/mnt/sdcard/DanyStand/sources}
BASE=https://archive.org/download
declare -A OBB_MD5=(
	[0.10.11]=e7ff3905c806a823e06a91fc98e9e9db
	[0.12.0]=c7e5846a0c78798b730b01952a654f39
	[0.15.6]=a5b2d2bd324f7630d9248f7d0d0dd75a
	[0.26.0]=b50430046b808b513384a0fcdccfb9a7
)
declare -A APK_URL=(
	[0.10.11]="$BASE/gp-standoff-2-0.10.11-85/%5BGP%5D%20Standoff%202%20%280.10.11%29.apk"
	[0.12.0]="$BASE/gp-standoff-2-0.12.0/%5BGP%5D%20Standoff%202%20%280.12.0%29.apk"
	[0.15.6]="$BASE/gp-standoff-2-0.15.6/%5BGP%5D%20Standoff%202%20%280.15.6%29.apk"
	[0.26.0]="$BASE/gp-standoff-2-0.26.0/%5BGP%5D%20Standoff%202%20%280.26.0%29.apk"
)
declare -A OBB_URL=(
	[0.10.11]="$BASE/gp-standoff-2-0.10.11-85/main.85.com.axlebolt.standoff2.obb"
	[0.12.0]="$BASE/gp-standoff-2-0.12.0/main.130.com.axlebolt.standoff2.obb"
	[0.15.6]="$BASE/gp-standoff-2-0.15.6/main.300.com.axlebolt.standoff2.obb"
	[0.26.0]="$BASE/gp-standoff-2-0.26.0/main.3132.com.axlebolt.standoff2.obb"
)

dl() {
	local url=$1 out=$2
	mkdir -p "$(dirname "$out")"
	if [ -s "$out" ]; then
		echo "SKIP existing $out"
		return
	fi
	echo "GET $url"
	curl -L --fail --retry 3 --retry-delay 5 -C - -o "$out" "$url" || {
		echo "FAIL $url"
		rm -f "$out"
	}
}

for v in 0.12.0 0.15.6 0.10.11 0.26.0; do
	dl "${APK_URL[$v]}" "$DEST/$v/standoff2-$v.apk"
	dl "${OBB_URL[$v]}" "$DEST/$v/main.$(case $v in 0.10.11) echo 85 ;; 0.12.0) echo 130 ;; 0.15.6) echo 300 ;; 0.26.0) echo 3132 ;; esac).com.axlebolt.standoff2.obb"
	obb=$(ls "$DEST/$v"/*.obb 2>/dev/null | head -1)
	if [ -n "$obb" ]; then
		sum=$(md5sum "$obb" | cut -d" " -f1)
		if [ "$sum" = "${OBB_MD5[$v]}" ]; then echo "OBB OK $v $sum"; else echo "OBB MISMATCH $v got=$sum want=${OBB_MD5[$v]}"; fi
	fi
done
echo FETCH_DONE
