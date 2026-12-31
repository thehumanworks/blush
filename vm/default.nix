{ pkgs, blush }:
let
  inherit (pkgs) linux;
  drivers = pkgs.makeModulesClosure {
    kernel = linux.modules;
    firmware = pkgs.emptyDirectory;
    rootModules = [
      "virtio_mmio" "virtio_blk" "virtio_console" "virtio_net"
      "squashfs" "9p" "9pnet_virtio"
    ];
  };
  tools = import ../isolation/tools.nix { inherit pkgs; };
  closure = pkgs.closureInfo { rootPaths = [ tools ]; };
  disk = pkgs.runCommand "blush-vm-tools.squashfs" {
    nativeBuildInputs = [ pkgs.squashfsTools ];
  } ''
    # Package the guest closure once. No host store export or per-boot copy.
    mksquashfs $(cat ${closure}/store-paths) "$out" -noappend -no-xattrs \
      -all-root -processors 1 -comp zstd -Xcompression-level 3 -no-progress
  '';
  initrd = pkgs.runCommand "blush-vm-initrd" {
    nativeBuildInputs = [ pkgs.cpio pkgs.zstd ];
  } ''
    mkdir root
    cd root
    mkdir -p dev proc sys early drivers nix/store usr/local/bin etc home/cell tmp work
    # The flake limits Blush's references to glibc, already in the tool disk.
    # Rebuilding the shell should not repack the whole compiler and Python.
    install -m755 ${blush}/bin/blush usr/local/bin/
    cp ${pkgs.pkgsStatic.busybox}/bin/busybox early/
    ln -s busybox early/sh
    ln -s ${tools}/bin bin
    ln -s /bin usr/bin
    ln -s ${tools}/etc/ssl etc/ssl
    install -m755 ${./init.sh} init
    install -m644 ${./forward.py} forward.py
    i=0
    while read -r module; do
      xz -dc "$module" > "drivers/$(printf '%03d' "$i").ko"
      i=$((i+1))
    done < ${drivers}/insmod-list
    find . -exec touch -h -d @1 {} +
    find . -print0 | sort -z | cpio -o -0 -H newc -R +0:+0 --reproducible \
      | zstd -T1 -3 > "$out"
  '';
in
pkgs.runCommand "blush-vm" {
  meta.mainProgram = "blush-vm";
} ''
  mkdir -p "$out/bin"
  substitute ${./launch.py} "$out/bin/blush-vm" \
    --replace-fail '@isolation@' '${../isolation}' \
    --replace-fail '@python@' '${pkgs.python3}/bin/python3' \
    --replace-fail '@qemu@' '${pkgs.qemu_kvm}/bin/qemu-system-x86_64' \
    --replace-fail '@kernel@' '${linux}/bzImage' \
    --replace-fail '@initrd@' '${initrd}' \
    --replace-fail '@disk@' '${disk}'
  chmod +x "$out/bin/blush-vm"
''
