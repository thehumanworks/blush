# Source in the caller itself. Do not print paths, function bodies or arguments.
case $(command readlink "/proc/$$/exe" 2>/dev/null || command ps -p "$$" -o comm=) in
    bash|*/bash|-bash) printf 'caller=bash ' ;;
    dash|*/dash|-dash) printf 'caller=dash ' ;;
    zsh|*/zsh|-zsh) printf 'caller=zsh ' ;;
    sh|*/sh|-sh) printf 'caller=sh ' ;;
    *)     printf 'caller=unknown ' ;;
esac
if ! command -v b >/dev/null 2>&1; then
    printf 'binding=missing\n'
elif [ -n "${BASH_VERSION-}" ]; then
    case $(command type -t b 2>/dev/null) in
        function) printf 'binding=function\n' ;;
        file)     printf 'binding=file\n' ;;
        alias)    printf 'binding=alias\n' ;;
        *)        printf 'binding=present\n' ;;
    esac
else
    printf 'binding=present\n'
fi
case ${BLUSH-} in
    /*) [ -f "$BLUSH" ] && [ -x "$BLUSH" ] && "$BLUSH" home --scope ;;
    *) printf '%s\n' 'Set BLUSH to the trusted absolute executable path.' >&2; return 1 ;;
esac
