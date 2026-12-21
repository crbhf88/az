#!/bin/sh
# PID 1 belongs to the isolated anchor. This helper joins the gateway's network
# namespace, and never enters the host PID or network namespace.
set -eu
ip link del desk0 2>/dev/null || true
ip link add desk0 type veth peer name handset
ip link set handset netns 1
ip addr add 10.233.0.1/30 dev desk0
ip link set desk0 up
nsenter -t 1 -n sh -ec '
    ip link set handset name eth0
    ip addr add 10.233.0.2/30 dev eth0
    ip link set eth0 up
    ip route replace default via 10.233.0.1 dev eth0 onlink
'
