FROM gg-redroid:13-gms AS base
FROM gg-redroid:13-gms
COPY --from=base /vendor/lib64/hw/gralloc.redroid.so /vendor/lib64/hw/gralloc.desk-base.so
COPY --from=base /vendor/lib/hw/gralloc.redroid.so /vendor/lib/hw/gralloc.desk-base.so
# Android init skips group-writable service files, including files from umask 002 checkouts.
COPY --chmod=0644 gralloc64.so /vendor/lib64/hw/gralloc.redroid.so
COPY --chmod=0644 gralloc32.so /vendor/lib/hw/gralloc.redroid.so
COPY --chmod=0755 desk-camera /system/bin/desk-camera
COPY --chmod=0644 desk-camera.rc /system/etc/init/
COPY --chmod=0644 desk-camera.xml /vendor/etc/vintf/manifest/
