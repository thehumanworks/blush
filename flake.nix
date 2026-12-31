{
  description = "Blush shell and Blood development environment";
  inputs.nixpkgs.url = "nixpkgs";
  outputs = { nixpkgs, ... }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      blood = pkgs.stdenvNoCC.mkDerivation rec {
        pname = "blood";
        allowSubstitutes = false;
        version = "0.0.28";
        src = (pkgs.fetchurl {
          url = "https://github.com/anomalyco/blood/releases/download/v${version}/blood-${version}-linux-x86_64.tar.gz";
          sha256 = "6722f48ec0407017595c0539682077132385607710f1657e3766884a6483365b";
        }).overrideAttrs { allowSubstitutes = false; };
        sourceRoot = ".";
        nativeBuildInputs = [ pkgs.autoPatchelfHook ];
        buildInputs = [ pkgs.stdenv.cc.cc.lib ];
        dontStrip = true;
        installPhase = ''
          mkdir -p "$out/bin" "$out/libexec/blood"
          cp -r blood blood-dev std-store share LICENSE *.txt "$out/libexec/blood/"
          ln -s "$out/libexec/blood/blood" "$out/bin/blood"
        '';
      };
      BLOOD_LIBLLVM = "${pkgs.lib.getLib pkgs.llvmPackages.llvm}/lib/libLLVM.so";

      # Fetch the lockfile's trees and Blood's provenance receipts together.
      # Only this fixed-output fetch needs network access to resolve packages.
      bloodDeps = pkgs.runCommand "blush-blood-deps" {
        nativeBuildInputs = [ blood pkgs.git pkgs.cacert ];
        outputHashMode = "recursive";
        outputHash = "sha256-8cMXNvLDTh3ITC52QgeqzN9b5dvjtuAVSXQAbzzCByA=";
      } ''
        export HOME="$TMPDIR/home" BLOOD_PKG_CACHE="$TMPDIR/pkgs"
        mkdir -p "$HOME" source
        cd source
        cp ${./package.blood} package.blood
        cp ${./package.lock} package.lock
        blood pkg fetch
        rm -rf "$BLOOD_PKG_CACHE/git"
        mv "$BLOOD_PKG_CACHE" "$out"
      '';

      blush = pkgs.stdenvNoCC.mkDerivation {
        pname = "blush";
        version = builtins.head (builtins.match
          ''.*priv const VERSION: str = "([^"]+)".*''
          (builtins.readFile ./main.blood));
        src = pkgs.lib.fileset.toSource {
          root = ./.;
          fileset = pkgs.lib.fileset.unions [
            ./package.lock
            ./native
            (pkgs.lib.fileset.fileFilter (file: file.hasExt "blood") ./.)
          ];
        };
        nativeBuildInputs = [ blood pkgs.clang ];
        allowedReferences = [ pkgs.glibc ];
        inherit BLOOD_LIBLLVM;
        # Blood's default x86-64 target assumes AVX2. A distributed shell
        # must also run on the baseline CPUs seen in small VMs.
        BLOOD_CPU = "generic";
        BLOOD_OFFLINE = "1";
        buildPhase = ''
          runHook preBuild
          export HOME="$TMPDIR/home" BLOOD_PKG_CACHE="$TMPDIR/pkgs"
          mkdir -p "$HOME"
          cp -r ${bloodDeps} "$BLOOD_PKG_CACHE"
          chmod -R u+w "$BLOOD_PKG_CACHE"
          blood --frozen build -o ./blush
          runHook postBuild
        '';
        installPhase = ''
          runHook preInstall
          install -Dm755 blush "$out/bin/blush"
          runHook postInstall
        '';
        doInstallCheck = true;
        installCheckPhase = ''
          runHook preInstallCheck
          cd "$TMPDIR"
          test "$(env -i "$out/bin/blush" --version)" = "blush $version"
          test "$(env -i PATH=${pkgs.coreutils}/bin "$out/bin/blush" --private -c 'printf hello')" = hello
          runHook postInstallCheck
        '';
        meta.mainProgram = "blush";
      };
      bundle = "blush-${blush.version}-linux-x86_64";
      portable = pkgs.runCommand bundle {
        nativeBuildInputs = [ pkgs.patchelf pkgs.gnutar pkgs.gzip ];
        allowedReferences = [];
      } ''
        set -o pipefail
        mkdir -p "$out" ${bundle}
        install -m755 ${blush}/bin/blush ${bundle}/blush
        install -m755 ${./scripts/install} ${bundle}/install
        install -m644 ${./docs/portable.md} ${bundle}/README.md
        # Clear the bytes of the old path before removing its ELF entry.
        patchelf --set-rpath "" ${bundle}/blush
        patchelf --remove-rpath --set-interpreter /lib64/ld-linux-x86-64.so.2 ${bundle}/blush
        test "$(patchelf --print-needed ${bundle}/blush)" = libc.so.6
        if grep -aFq /nix/store/ ${bundle}/blush; then exit 1; fi
        tar --sort=name --mtime=@1 --owner=0 --group=0 --numeric-owner --mode=go-w \
            -cf - ${bundle} | gzip -n > "$out/${bundle}.tar.gz"
        cd "$out"
        sha256sum ${bundle}.tar.gz > ${bundle}.tar.gz.sha256
      '';
    in {
      packages.${system} = {
        inherit blush portable;
        default = blush;
      };
      devShells.${system}.default = pkgs.mkShellNoCC {
        inherit BLOOD_LIBLLVM;
        BLOOD_CPU = "generic";
        BLUSH_BLOOD_DEPS = bloodDeps;
        packages = [ blood pkgs.clang pkgs.git pkgs.python3 pkgs.bubblewrap pkgs.tmux ];
      };
    };
}
