#!/system/bin/sh
MODDIR="${0%/*}"

mount_one() {
    src="$MODDIR/files/vendor/$1"
    dst="/vendor/$1"
    [ -f "$src" ] && [ -f "$dst" ] || return 0
    chmod 0644 "$src" 2>/dev/null
    chcon --reference="$dst" "$src" 2>/dev/null || chcon u:object_r:vendor_file:s0 "$src" 2>/dev/null
    if ! cmp -s "$src" "$dst" 2>/dev/null; then
        mount -o bind "$src" "$dst" 2>/dev/null
    fi
}

mount_one "lib64/libsomc_camerahal.so"
mount_one "camera/supported.dat"
mount_one "lib64/camera/libexcal_raw_conv_plugin.so"

# If class hal already started camera-provider in late-fs before post-fs-data,
# reload only camera-provider now (before cameraserver starts in class main).
WANT_INO="$(stat -c %i /vendor/lib64/libsomc_camerahal.so 2>/dev/null)"
set -- $(pidof vendor.somc.hardware.camera.provider@1.0-service 2>/dev/null)
PID="$1"
if [ -n "$WANT_INO" ] && [ -n "$PID" ] && [ -r "/proc/$PID/maps" ]; then
    if ! grep -q " $WANT_INO .*libsomc_camerahal\.so" "/proc/$PID/maps" 2>/dev/null; then
        stop vendor.somc.hardware.camera-provider-1-0 2>/dev/null
        start vendor.somc.hardware.camera-provider-1-0 2>/dev/null
    fi
fi
