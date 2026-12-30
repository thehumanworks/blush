{
  description = "Blood development environment for Blush";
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
    in {
      devShells.${system}.default = pkgs.mkShellNoCC {
        BLOOD_LIBLLVM = "${pkgs.lib.getLib pkgs.llvmPackages.llvm}/lib/libLLVM.so";
        packages = [ blood pkgs.clang pkgs.git pkgs.python3 ];
      };
    };
}
