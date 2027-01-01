{ pkgs, guest ? pkgs, blush ? null }:
let
  inherit (guest) linux;
  arm = guest.stdenv.hostPlatform.isAarch64;
  drivers = pkgs.makeModulesClosure {
    kernel = linux.modules;
    firmware = pkgs.emptyDirectory;
    rootModules = [
      "virtio_mmio" "virtio_blk" "virtio_console" "virtio_net"
      "squashfs" "9p" "9pnet_virtio"
    ];
  };
  # The pinned arm64 kernel already includes the virtual devices and
  # SquashFS. Load these two drivers in dependency order so the Mac
  # builder does not have to execute Linux kmod.
  fuse = "${linux.modules}/lib/modules/${linux.modDirVersion}/kernel/fs/fuse";
  modules = if arm then pkgs.writeText "virtiofs-drivers" ''
    ${fuse}/fuse.ko.xz
    ${fuse}/virtiofs.ko.xz
  '' else "${drivers}/insmod-list";
  # Assemble cached guest packages with host tools, even for a foreign CPU.
  tools = import ../isolation/tools.nix {
    pkgs = guest // { inherit (pkgs) buildEnv; };
  };
  closure = pkgs.closureInfo { rootPaths = [ tools ]; };
  disk = pkgs.runCommand "blush-vm-tools.squashfs" {
    nativeBuildInputs = [ pkgs.squashfsTools ];
  } ''
    # Package the guest closure once. No host store export or per-boot copy.
    mksquashfs $(cat ${closure}/store-paths) "$out" -noappend -no-xattrs \
      -all-root -processors 1 -comp zstd -Xcompression-level 3 -no-progress
  '';
  initrd = pkgs.runCommand "blush-vm-initrd" {
    nativeBuildInputs = [ pkgs.cpio pkgs.zstd ] ++ pkgs.lib.optional pkgs.stdenv.hostPlatform.isDarwin pkgs.xz;
  } ''
    mkdir root
    cd root
    mkdir -p dev proc sys early drivers nix/store usr/local/bin etc home/cell tmp work
    ${if arm then ''
      install -m755 ${./lease.sh} early/lease
    '' else ''
      # Blush only references glibc, already in the tool disk. Rebuilding
      # the shell should not repack the whole compiler and Python.
      install -m755 ${blush}/bin/blush usr/local/bin/
      cp ${blush}/bin/.blush-browser* usr/local/bin/
    ''}
    cp ${guest.pkgsStatic.busybox}/bin/busybox early/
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
    done < ${modules}
    find . -exec touch -h -d @1 {} +
    find . -print0 | sort -z | cpio -o -0 -H newc -R +0:+0 --reproducible \
      | zstd -T1 -3 > "$out"
  '';
in if arm then
pkgs.runCommand "blush-vm-arm64" {} ''
  mkdir "$out"
  cp ${linux}/Image "$out/Image"
  cp ${initrd} "$out/initrd"
  cp ${disk} "$out/tools.squashfs"
''
else
pkgs.runCommand "blush-vm" {
  meta.mainProgram = "blush-vm";
} ''
  mkdir -p "$out/bin"
  substitute ${./launch.py} "$out/bin/blush-vm" \
    --replace-fail '@stat@' '${pkgs.coreutils}/bin/stat' \
    --replace-fail '@isolation@' '${../isolation}' \
    --replace-fail '@python@' '${pkgs.python3}/bin/python3' \
    --replace-fail '@qemu@' '${pkgs.qemu_kvm}/bin/qemu-system-x86_64' \
    --replace-fail '@kernel@' '${linux}/bzImage' \
    --replace-fail '@initrd@' '${initrd}' \
    --replace-fail '@disk@' '${disk}'
  chmod +x "$out/bin/blush-vm"
''
