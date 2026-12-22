#!/bin/sh
# PID 1 belongs to the isolated anchor. This helper joins the gateway's network
# namespace, and never enters the host PID or network namespace.
set -eu
ip link del desk0 2>/dev/null || true
# Android tracks ethernet by the name in the interface-added event. Renaming
# the peer after moving it leaves a running device without a default network.
ip link add desk0 type veth peer name eth0 netns 1
ip addr add 10.233.0.1/30 dev desk0
ip link set desk0 up
nsenter -t 1 -n sh -ec '
    ip addr replace 10.233.0.2/30 dev eth0
    ip link set eth0 up
    ip route replace default via 10.233.0.1 dev eth0 onlink
'
