{
  description = "Blush shell and Blood development environment";
  inputs.nixpkgs.url = "nixpkgs";

  # devtools
  inputs.bloodier.url = "github:thehumanworks/bloodier";
  inputs.bloodier.inputs.nixpkgs.follows = "nixpkgs";

  inputs.blood-language-server.url = "github:thehumanworks/blood-language-server";
  inputs.blood-language-server.inputs.nixpkgs.follows = "nixpkgs";

  outputs =
    { nixpkgs, ... }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      blood = pkgs.stdenvNoCC.mkDerivation rec {
        pname = "blood";
        allowSubstitutes = false;
        version = "0.0.28";
        src =
          (pkgs.fetchurl {
            url = "https://github.com/anomalyco/blood/releases/download/v${version}/blood-${version}-linux-x86_64.tar.gz";
            sha256 = "6722f48ec0407017595c0539682077132385607710f1657e3766884a6483365b";
          }).overrideAttrs
            { allowSubstitutes = false; };
        sourceRoot = ".";
        nativeBuildInputs = [ pkgs.autoPatchelfHook ];
        buildInputs = [ pkgs.stdenv.cc.cc.lib ];
        dontStrip = true;
        installPhase = ''
          mkdir -p "$out/bin" "$out/libexec/blood"
          cp -r blood blood-dev std-store share LICENSE THIRD-PARTY-NOTICES.md *.txt "$out/libexec/blood/"
          ln -s "$out/libexec/blood/blood" "$out/bin/blood"
        '';
      };
      BLOOD_LIBLLVM = "${pkgs.lib.getLib pkgs.llvmPackages.llvm}/lib/libLLVM.so";

      browserRelease = "https://github.com/context-dot-dev/blood-browser/releases/download/v0.1.14";
      browserAsset = pkgs.fetchurl {
        url = "${browserRelease}/blood-browser-linux-x64.gz";
        sha256 = "415e7da0b603b87ada0b6d73ee000b3125f3924b2be27360ba12cc6a5bdd13cd";
      };
      browserNotices = pkgs.fetchurl {
        url = "${browserRelease}/NOTICES.txt";
        sha256 = "2ef435368d05f715096a22e47b72403b9463c4f77eb0a943deffbf5bb77ee3f6";
      };
      # Keep the upstream ELF intact for the portable archive.
      portableBrowser = pkgs.runCommand "blush-browser-portable" { allowedReferences = [ ]; } ''
        mkdir "$out"
        gzip -dc ${browserAsset} > "$out/.blush-browser"
        chmod 755 "$out/.blush-browser"
        install -m644 ${browserNotices} "$out/.blush-browser-NOTICES.txt"
      '';
      browser =
        pkgs.runCommand "blush-browser"
          {
            nativeBuildInputs = [ pkgs.patchelf ];
            allowedReferences = [ pkgs.glibc ];
          }
          ''
            mkdir "$out"
            cp ${portableBrowser}/.blush-browser* "$out/"
            chmod u+w "$out/.blush-browser"
            patchelf --set-interpreter ${pkgs.stdenv.cc.bintools.dynamicLinker} \
              --set-rpath ${pkgs.glibc}/lib "$out/.blush-browser"
          '';

      # Fetch the lockfile's trees and Blood's provenance receipts together.
      # Only this fixed-output fetch needs network access to resolve packages.
      bloodDeps =
        pkgs.runCommand "blush-blood-deps"
          {
            nativeBuildInputs = [
              blood
              pkgs.git
              pkgs.cacert
            ];
            outputHashMode = "recursive";
            outputHash = "sha256-TlKrqfygZIHko0OyfRkxNVgNhLWqgsOyqmFK4vngN10=";
          }
          ''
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
        version = builtins.head (
          builtins.match ''.*priv const VERSION: str = "([^"]+)".*'' (builtins.readFile ./main.blood)
        );
        src = pkgs.lib.fileset.toSource {
          root = ./.;
          fileset = pkgs.lib.fileset.unions [
            ./package.lock
            ./native
            (pkgs.lib.fileset.fileFilter (file: file.hasExt "blood") ./.)
          ];
        };
        nativeBuildInputs = [
          blood
          pkgs.clang
        ];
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
          cp ${browser}/.blush-browser* "$out/bin/"
          install -Dm644 ${blood}/libexec/blood/LICENSE "$out/share/doc/blush/BLOOD-LICENSE.txt"
          install -Dm644 ${blood}/libexec/blood/UNICODE-LICENSE.txt "$out/share/doc/blush/UNICODE-LICENSE.txt"
          install -Dm644 ${blood}/libexec/blood/THIRD-PARTY-NOTICES.md "$out/share/doc/blush/BLOOD-THIRD-PARTY-NOTICES.md"
          runHook postInstall
        '';
        doInstallCheck = true;
        installCheckPhase = ''
          runHook preInstallCheck
          cd "$TMPDIR"
          test "$(env -i "$out/bin/blush" --version)" = "blush $version"
          if grep -qw avx2 /proc/cpuinfo; then
            env -i "$out/bin/blush" --json web status | grep -q '"browser":"ready"'
          fi
          test "$(env -i PATH=${pkgs.bash}/bin "$out/bin/blush" -c 'printf %s "$1"' tool value)" = value
          test "$(env -i PATH=${pkgs.coreutils}/bin "$out/bin/blush" --private --native -c 'printf %s "$1"' tool value)" = tool
          runHook postInstallCheck
        '';
        meta.mainProgram = "blush";
      };
      bundle = "blush-${blush.version}-linux-x86_64";
      portable =
        pkgs.runCommand bundle
          {
            nativeBuildInputs = [
              pkgs.patchelf
              pkgs.python3
            ];
            allowedReferences = [ ];
          }
          ''
            mkdir -p "$out"
            install -m755 ${blush}/bin/blush ./blush
            # Clear the bytes of the old path before removing its ELF entry.
            patchelf --set-rpath "" ./blush
            patchelf --remove-rpath --set-interpreter /lib64/ld-linux-x86-64.so.2 ./blush
            test "$(patchelf --print-needed ./blush)" = libc.so.6
            if grep -aFq /nix/store/ ./blush; then exit 1; fi
            python3 ${./scripts/archive.py} ${bundle} ./blush ${./scripts/install} \
                ${./docs/portable.md} ${blood}/libexec/blood ${portableBrowser} "$out"
          '';
    in
    {
      packages.${system} = {
        inherit blush portable;
        blush-box = import ./box { inherit pkgs blush; };
        blush-vm = import ./vm { inherit pkgs blush; };
        blush-vm-arm64 = import ./vm {
          inherit pkgs;
          guest = nixpkgs.legacyPackages.aarch64-linux;
        };
        default = blush;
      };
      packages.aarch64-darwin.blush-vm-arm64 = import ./vm {
        pkgs = nixpkgs.legacyPackages.aarch64-darwin;
        guest = nixpkgs.legacyPackages.aarch64-linux;
      };
      devShells.${system}.default = pkgs.mkShellNoCC {
        inherit BLOOD_LIBLLVM;
        BLOOD_CPU = "generic";
        BLUSH_BLOOD_DEPS = bloodDeps;
        BLUSH_BROWSER_DIR = browser;
        packages = [
          pkgs.bashInteractive
          blood
          pkgs.clang
          pkgs.git
          pkgs.bubblewrap
          pkgs.curl
          pkgs.tmux
          (pkgs.python3.withPackages (p: [ p.jsonschema ]))
        ];
      };
    };
}
