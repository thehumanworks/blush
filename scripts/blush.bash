# In an existing Bash: set BLUSH to a trusted absolute path, then source this file.
if [[ ${BLUSH-} != /* || ! -f $BLUSH || ! -x $BLUSH ]]; then
    builtin printf '%s\n' 'Blush: set BLUSH to the absolute path of the blush executable first.' >&2
    return 1
fi
builtin export BLUSH

# Check aliases explicitly: noninteractive Bash can hide them from type.
if builtin alias b &>/dev/null || builtin type -t b &>/dev/null ||
   builtin complete -p b &>/dev/null || builtin declare -F __blush_task_complete &>/dev/null; then
    if ! builtin alias b &>/dev/null && builtin declare -F __blush_task_complete &>/dev/null &&
       [[ $(builtin declare -f b) == *'"$BLUSH" "${@-home}"'* &&
          $(builtin complete -p b 2>/dev/null) == 'complete -o default -F __blush_task_complete b' ]]; then
        return 0
    fi
    builtin printf '%s\n' 'Blush: b or its completion is already in use; left unchanged. Use "$BLUSH" instead.' >&2
    return 1
fi

# Use the same command and task lists as managed Bash, without its startup hooks.
function __blush_task_complete {
    local at=1 cur=${COMP_WORDS[COMP_CWORD]-} word mode
    COMPREPLY=()
    while (( at < COMP_CWORD )); do
        case ${COMP_WORDS[at]} in
            --json|--private) ((at++)) ;;
            --timeout-ms|--id) ((at+=2)) ;;
            *) break ;;
        esac
    done
    case $((COMP_CWORD-at)):${COMP_WORDS[at]-} in
        0:*) mode=__commands ;;
        1:task) mode=__keys ;;
        2:inspect|2:invocation)
            [[ ${COMP_WORDS[at+1]} == --id ]] || return 0
            mode=__keys ;;
        2:task)
            for word in -- --wait cell wait out err cancel; do
                [[ $word == "$cur"* ]] && COMPREPLY+=("$word")
            done
            return 0 ;;
        *) return 0 ;;
    esac
    while IFS= read -r word; do
        [[ $word == "$cur"* ]] && COMPREPLY+=("$word")
    done < <("$BLUSH" "$mode")
    return 0
}
if ! builtin complete -o default -F __blush_task_complete b; then
    builtin unset -f __blush_task_complete
    builtin printf '%s\n' 'Blush: completion unavailable. Use "$BLUSH" instead.' >&2
    return 1
fi

function b { "$BLUSH" "${@-home}"; }
