# A single tool closure for namespace and microVM commands.
{ pkgs }:
pkgs.buildEnv {
  name = "blush-cell-tools";
  pathsToLink = [ "/bin" "/etc/ssl" ];
  paths = with pkgs; [
    bashInteractive coreutils findutils gnugrep gnused gawk diffutils
    patch gnutar gzip gitMinimal ripgrep curl cacert python3 gcc gnumake
  ];
}
