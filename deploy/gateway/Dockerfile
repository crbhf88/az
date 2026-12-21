FROM alpine:3.22@sha256:49340b346798875b5592e5d420241f2f9cfba5f47e62ebb1446a1b34734e898f
RUN apk add --no-cache iproute2 nftables curl python3 ca-certificates
COPY sing-box /usr/bin/sing-box
COPY gateway.py /gateway.py
COPY link.sh /link.sh
CMD ["python3", "-B", "/gateway.py"]
