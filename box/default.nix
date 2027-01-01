{ pkgs, blush }:
let
  tools = import ../isolation/tools.nix { inherit pkgs; };
  closure = pkgs.closureInfo { rootPaths = [ tools blush ]; };
in
pkgs.runCommandCC "blush-box" {
  meta.mainProgram = "blush-box";
} ''
  mkdir -p "$out/bin" "$out/libexec"
  $CC -Wall -Wextra -Werror -O2 ${./relay.c} -o "$out/libexec/relay"
  substitute ${./launch.py} "$out/bin/blush-box" \
    --replace-fail '@stat@' '${pkgs.coreutils}/bin/stat' \
    --replace-fail '@isolation@' '${../isolation}' \
    --replace-fail '@python@' '${pkgs.python3}/bin/python3' \
    --replace-fail '@relay@' "$out/libexec/relay" \
    --replace-fail '@bwrap@' '${pkgs.bubblewrap}/bin/bwrap' \
    --replace-fail '@closure@' '${closure}/store-paths' \
    --replace-fail '@tools@' '${tools}' \
    --replace-fail '@blush@' '${blush}'
  chmod +x "$out/bin/blush-box"
''
