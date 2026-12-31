#!/early/sh
set -eu
export PATH=/early
/early/busybox --install -s /early
mount -t devtmpfs devtmpfs /dev
exec </dev/console >/dev/console 2>&1
arch=$(uname -m)
if [ "$arch" = aarch64 ]; then
    trap 'poweroff -f' EXIT
else
    trap 'reboot -f' EXIT
fi
mount -t proc proc /proc
mount -t sysfs sysfs /sys
for driver in /drivers/*.ko; do insmod "$driver"; done
mount -t squashfs -o ro,nodev,nosuid /dev/vda /nix/store
if [ "$arch" = aarch64 ]; then
    mount -t virtiofs -o nodev,nosuid project /work
    # Apple's share reports ownership to the first caller. Let cell do
    # the first lookup so Git sees its own checkout, not a root-owned one.
    uid=1000
    gid=1000
else
    mount -t 9p -o trans=virtio,version=9p2000.L,nodev,nosuid project /work
    uid=$(stat -c %u /work)
    gid=$(stat -c %g /work)
    [ "$uid" -gt 0 ]
fi
mkdir /dev/pts /dev/shm /var
ln -s /tmp /var/tmp
ln -s /proc/self/fd /dev/fd
ln -s /dev/fd/0 /dev/stdin
ln -s /dev/fd/1 /dev/stdout
ln -s /dev/fd/2 /dev/stderr
mount -t devpts devpts /dev/pts
ip link set lo up
if [ -d /sys/class/net/eth0 ]; then
    ip link set eth0 up
    if [ "$arch" = aarch64 ]; then
        udhcpc -n -q -i eth0 -s /early/lease
        ip route show default | grep -q default
    else
        ip addr add 10.0.2.15/24 dev eth0
        ip route add default via 10.0.2.2
        echo 'nameserver 10.0.2.3' > /etc/resolv.conf
    fi
fi
hostname blush-vm
echo '127.0.0.1 localhost blush-vm' > /etc/hosts
echo "root:x:0:0:root:/root:/bin/bash
cell:x:$uid:$gid:Cell:/home/cell:/bin/bash" > /etc/passwd
echo "cell:x:$gid:" > /etc/group
chown "$uid:$gid" /home/cell
chmod 1777 /tmp /dev/shm

set -- /dev/vport*p1
[ -c "$1" ]
exec 3<>"$1"
echo ready >&3
read -r count <&3
set --
while [ "$#" -lt "$count" ]; do
    IFS= read -r -d '' arg <&3
    set -- "$@" "$arg"
done
run() {
    env -i PATH=/usr/local/bin:/bin:/early HOME=/home/cell \
        USER=cell LOGNAME=cell SHELL=/bin/bash LANG=C.UTF-8 TERM=xterm-256color \
        SSL_CERT_FILE=/etc/ssl/certs/ca-bundle.crt setpriv --nnp setuidgid cell "$@"
}
status=0
if [ "$count" = 0 ]; then
    [ -x /usr/local/bin/blush ]
    cd /work
    chown "$uid:$gid" /dev/hvc0
    run setsid -c blush </dev/hvc0 >/dev/hvc0 2>&1 3>&- || status=$?
else
    run sh -ec 'cd /work; exec python3 -I /forward.py "$@"' cell "$@" || status=$?
fi
sync
echo "0 $status" >&3
read -r ack <&3
