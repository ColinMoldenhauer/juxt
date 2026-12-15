# Bash completion for juxt.  Enable it with
#
#     eval "$(juxt --bash-completion)"        # in ~/.bashrc
#
# zsh can reuse the same function through bashcompinit:
#
#     autoload -U bashcompinit && bashcompinit
#     eval "$(juxt --bash-completion)"
#
# Path arguments complete with {placeholders} left in place, exactly like the
# :pattern command bar inside the app: juxt plots/{sensor}/2<TAB> lists what
# every sensor directory holds, so a template can be built top-down.
#
# Candidates come from juxt-complete when it is on PATH (it starts in
# milliseconds because it never imports Qt), otherwise from juxt itself.
# Set JUXT_COMPLETE to the full path of the helper when juxt lives in a
# virtualenv that is not active.

# Fill _juxt_complete_reply with the candidates for word $1, which follows the
# words $2... (the command name excluded).  The helper needs the whole line, not
# just the word before the cursor: the template and the --NAME pins typed so far
# decide what a value can be.  Returns non-zero when no helper could answer, so
# callers fall back.
_juxt_complete_words() {
    local cur=$1 out line
    shift
    local -a cmd=()

    if [[ -n ${JUXT_COMPLETE:-} ]]; then
        cmd=("$JUXT_COMPLETE" --)
    elif command -v juxt-complete >/dev/null 2>&1; then
        cmd=(juxt-complete --)
    elif command -v juxt >/dev/null 2>&1; then
        cmd=(juxt --complete-words)
    else
        return 1
    fi

    out=$("${cmd[@]}" "$@" "$cur" 2>/dev/null) || return 1

    _juxt_complete_reply=()
    while IFS= read -r line; do
        # A helper on Windows may answer with CRLF -- an older build, or one
        # from a different install.  A candidate must never carry the CR onto
        # the command line, so drop it here as well as at the source.
        line=${line%$'\r'}
        [[ -n $line ]] && _juxt_complete_reply+=("$line")
    done <<< "$out"
    return 0
}

_juxt_completion() {
    local cur line
    local -a _juxt_complete_reply=()

    cur=${COMP_WORDS[COMP_CWORD]}

    COMPREPLY=()
    if ! _juxt_complete_words "$cur" "${COMP_WORDS[@]:1:COMP_CWORD-1}"; then
        # No helper, or one too old to understand us -- plain filenames.
        while IFS= read -r line; do COMPREPLY+=("$line"); done \
            < <(compgen -f -- "$cur")
        return
    fi

    COMPREPLY=("${_juxt_complete_reply[@]}")
    ((${#COMPREPLY[@]} == 1)) || return 0

    # Inside an open quote (a template typed as "plots/{a}/{b}.png", which is
    # how it has to be typed for the --NAME pins after it to complete at all
    # on bash 5.1) readline replaces only the text after the quote and, on a
    # lone match, closes the quote before the append character.
    local word=${COMPREPLY[0]} quoted=0 below
    [[ $cur == [\"\']* ]] && quoted=1

    if [[ $word != *[/_.-] ]]; then
        # A finished word gets its space.  Inside quotes readline adds it after
        # the closing quote; one appended here would land inside the quotes.
        if ((quoted)); then
            compopt +o nospace 2>/dev/null
        else
            COMPREPLY[0]+=" "
        fi
        return 0
    fi

    # -o nospace keeps the word open where completion stopped at a boundary --
    # a directory, or a token separator before the next {placeholder}.  Inside
    # quotes that is not enough, as the quote would still be closed.  A second
    # candidate extending the word prevents it: readline then inserts just the
    # shared part.  The level below makes for useful extra candidates, since
    # it is what a listing shown right away (show-all-if-ambiguous) should show.
    ((quoted)) || return 0
    if _juxt_complete_words "$word" "${COMP_WORDS[@]:1:COMP_CWORD-1}"; then
        for below in "${_juxt_complete_reply[@]}"; do
            [[ $below == "$word"?* ]] && COMPREPLY+=("$below")
        done
    fi
    ((${#COMPREPLY[@]} > 1)) || COMPREPLY+=("$word ")
}

# nosort keeps the order the helper gives: axis pins first, then the options by
# group.  bash older than 4.4 does not know it and lists alphabetically.
complete -o nosort -o nospace -F _juxt_completion juxt 2>/dev/null ||
    complete -o nospace -F _juxt_completion juxt

# ble.sh takes the word apart before a compspec sees it: a {placeholder} is
# read as a brace expansion, so the word juxt is asked to complete has lost its
# braces and every candidate we return is filtered out again.  ble.sh offers
# its own extension point, which does see the word as typed, so use that when
# it is loaded.  These definitions are inert under plain bash.

# Candidates are inserted verbatim -- no quoting of the braces -- and only a
# finished word is closed with a space.  A candidate ending on a separator is
# an invitation to keep typing: a directory, or the boundary in front of the
# next {placeholder}.
function ble/complete/action:juxt/initialize { return 0; }
function ble/complete/action:juxt/initialize.batch { inserts=("${cands[@]}"); }
function ble/complete/action:juxt/complete {
    [[ $CAND == *[/_.-] ]] || ble/complete/action/complete.addtail ' '
}
function ble/complete/action:juxt/get-desc { ble/complete/action:plain/get-desc; }

function ble/cmdinfo/complete:juxt {
    local cur=$COMPS

    local -a _juxt_complete_reply=()
    _juxt_complete_words "$cur" "${comp_words[@]:1:comp_cword-1}" || return 1
    ((${#_juxt_complete_reply[@]})) || return 1

    # Show bare names in the menu, the way file completion does.
    local COMP_PREFIX=
    [[ $cur == */* ]] && COMP_PREFIX=${cur%/*}/

    local flag_source_filter=1   # the helper already filtered by prefix
    local word
    for word in "${_juxt_complete_reply[@]}"; do
        ble/complete/cand/yield juxt "$word"
    done
    return 0
}
