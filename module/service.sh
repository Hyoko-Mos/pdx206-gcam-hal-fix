#!/system/bin/sh
MODDIR="${0%/*}"

HAL_SRC="$MODDIR/files/vendor/lib64/libsomc_camerahal.so"
DAT_SRC="$MODDIR/files/vendor/camera/supported.dat"
RAW_SRC="$MODDIR/files/vendor/lib64/camera/libexcal_raw_conv_plugin.so"

[ -f "$HAL_SRC" ] && [ -f "$DAT_SRC" ] && [ -f "$RAW_SRC" ] || exit 0

NEED_MOUNT=0
for pair in \
    "$HAL_SRC:/vendor/lib64/libsomc_camerahal.so" \
    "$DAT_SRC:/vendor/camera/supported.dat" \
    "$RAW_SRC:/vendor/lib64/camera/libexcal_raw_conv_plugin.so"
do
    src="${pair%%:*}"
    dst="${pair#*:}"
    if [ -f "$dst" ] && ! cmp -s "$src" "$dst" 2>/dev/null; then
        NEED_MOUNT=1
        break
    fi
done

NEED_RESTART=0
if [ "$NEED_MOUNT" -eq 1 ]; then
    stop cameraserver 2>/dev/null
    stop vendor.somc.hardware.camera-provider-1-0 2>/dev/null
    sleep 1
    for pair in \
        "$HAL_SRC:/vendor/lib64/libsomc_camerahal.so" \
        "$DAT_SRC:/vendor/camera/supported.dat" \
        "$RAW_SRC:/vendor/lib64/camera/libexcal_raw_conv_plugin.so"
    do
        src="${pair%%:*}"
        dst="${pair#*:}"
        if [ -f "$src" ] && [ -f "$dst" ]; then
            chmod 0644 "$src" 2>/dev/null
            chcon --reference="$dst" "$src" 2>/dev/null || chcon u:object_r:vendor_file:s0 "$src" 2>/dev/null
            if ! cmp -s "$src" "$dst" 2>/dev/null; then
                umount -l "$dst" 2>/dev/null
                mount -o bind "$src" "$dst" 2>/dev/null
            fi
        fi
    done
    NEED_RESTART=1
else
    WANT_INO="$(stat -c %i /vendor/lib64/libsomc_camerahal.so 2>/dev/null)"
    set -- $(pidof vendor.somc.hardware.camera.provider@1.0-service 2>/dev/null)
    PID="$1"
    if [ -n "$WANT_INO" ] && [ -n "$PID" ] && [ -r "/proc/$PID/maps" ]; then
        if ! grep -q " $WANT_INO .*libsomc_camerahal\.so" "/proc/$PID/maps" 2>/dev/null; then
            stop cameraserver 2>/dev/null
            stop vendor.somc.hardware.camera-provider-1-0 2>/dev/null
            sleep 1
            NEED_RESTART=1
        fi
    fi
fi

if [ "$NEED_RESTART" -eq 1 ]; then
    start vendor.somc.hardware.camera-provider-1-0 2>/dev/null
    sleep 3
    start cameraserver 2>/dev/null
fi
