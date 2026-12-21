FROM gg-redroid:13-gms AS base
FROM gg-redroid:13-gms
COPY --from=base /vendor/lib64/hw/gralloc.redroid.so /vendor/lib64/hw/gralloc.desk-base.so
COPY --from=base /vendor/lib/hw/gralloc.redroid.so /vendor/lib/hw/gralloc.desk-base.so
COPY gralloc64.so /vendor/lib64/hw/gralloc.redroid.so
COPY gralloc32.so /vendor/lib/hw/gralloc.redroid.so
COPY desk-camera /system/bin/desk-camera
COPY desk-camera.rc /system/etc/init/
COPY desk-camera.xml /vendor/etc/vintf/manifest/
