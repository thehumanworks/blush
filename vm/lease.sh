#!/early/sh
# BusyBox udhcpc exits after acquiring a lease for this one command.
set -eu
[ "$1" = bound ] || exit 0
ip addr add "$ip/$mask" dev "$interface"
ip route add default via "${router%% *}" dev "$interface"
for server in $dns; do
    printf 'nameserver %s\n' "$server"
done > /etc/resolv.conf
