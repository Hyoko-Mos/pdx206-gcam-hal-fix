#!/system/bin/sh
MODDIR="${0%/*}"

# Wait for boot completion (max 60s) so Magisk / KernelSU metamodule mounts settle first
i=0
while [ "$(getprop sys.boot_completed)" != "1" ] && [ "$i" -lt 60 ]; do
    sleep 1
    i=$((i + 1))
done

resolve_src() {
    rel="$1"
    if [ -f "$MODDIR/vendor/$rel" ]; then
        echo "$MODDIR/vendor/$rel"
    elif [ -f "$MODDIR/system/vendor/$rel" ]; then
        echo "$MODDIR/system/vendor/$rel"
    fi
}

HAL_REL="lib64/libsomc_camerahal.so"
DAT_REL="camera/supported.dat"
RAW_REL="lib64/camera/libexcal_raw_conv_plugin.so"

HAL_SRC="$(resolve_src "$HAL_REL")"
DAT_SRC="$(resolve_src "$DAT_REL")"
RAW_SRC="$(resolve_src "$RAW_REL")"

# Abort safely if any module file is missing
[ -f "$HAL_SRC" ] && [ -f "$DAT_SRC" ] && [ -f "$RAW_SRC" ] || exit 0

NEED_MOUNT=0
for pair in \
    "$HAL_SRC:/vendor/$HAL_REL" \
    "$DAT_SRC:/vendor/$DAT_REL" \
    "$RAW_SRC:/vendor/$RAW_REL"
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
        "$HAL_SRC:/vendor/$HAL_REL" \
        "$DAT_SRC:/vendor/$DAT_REL" \
        "$RAW_SRC:/vendor/$RAW_REL"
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
    # Files already mounted (e.g. via Magisk / KSU metamodule).
    # Verify running camera provider actually mapped the current inode of libsomc_camerahal.so.
    WANT_INO="$(stat -c %i "/vendor/$HAL_REL" 2>/dev/null)"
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
