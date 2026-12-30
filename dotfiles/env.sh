# Loads the settings in the workbench config into the environment.
# Source it from ~/.zshrc or ~/.bashrc: . <dev-kit>/dotfiles/env.sh
#
# Config: $WORKBENCH_CONF, else $HOME/.claude/workbench.conf.
# Names: the env.example beside this file, or $WORKBENCH_EXAMPLE if set
# (the tests use this to point at a fixture).
# NAME_REF lines (secrets) are never exported.
# Values are data: nothing in a value runs, so $(...) and backticks stay literal.
# Problems print one line each to stderr. Nothing exits, because a sourced
# exit would close the shell.

_wb_self=${BASH_SOURCE:-$0}

_wb_valid() { # NAME: true when NAME is a shell identifier
    case $1 in
        '' | [0-9]* | *[!A-Za-z0-9_]*) return 1 ;;
    esac
    return 0
}

_wb_name_of() { # LINE: sets _wb_name to the NAME of a NAME=... line, else empty
    _wb_name=${1%%=*}
    if [ "$_wb_name" = "$1" ] || ! _wb_valid "$_wb_name"; then
        _wb_name=
    fi
}

_wb_has() { # NAME LIST: true when NAME is in LIST, a string of " NAME NAME "
    case $2 in
        *" $1 "*) return 0 ;;
    esac
    return 1
}

_wb_scan() { # FILE: sets _wb_found to " NAME NAME " for every setting line
    _wb_found=" "
    while IFS= read -r _wb_line || [ -n "$_wb_line" ]; do
        _wb_name_of "$_wb_line"
        if [ -n "$_wb_name" ]; then
            _wb_found="$_wb_found$_wb_name "
        fi
    done < "$1"
}

_wb_load() { # CONFIG EXAMPLE
    _wb_scan "$2"
    _wb_listed=$_wb_found
    _wb_scan "$1"
    _wb_present=$_wb_found

    while IFS= read -r _wb_line || [ -n "$_wb_line" ]; do
        _wb_name_of "$_wb_line"
        [ -n "$_wb_name" ] || continue
        case $_wb_name in
            *_REF) continue ;;
        esac
        if ! _wb_has "$_wb_name" "$_wb_listed"; then
            printf 'env.sh: %s in %s is not in %s\n' "$_wb_name" "$1" "$2" >&2
            continue
        fi
        _wb_value=${_wb_line#*=}
        case $_wb_value in
            \"*\") _wb_value=${_wb_value#?}; _wb_value=${_wb_value%?} ;;
            \'*\') _wb_value=${_wb_value#?}; _wb_value=${_wb_value%?} ;;
        esac
        export "$_wb_name=$_wb_value"
    done < "$1"

    while IFS= read -r _wb_line || [ -n "$_wb_line" ]; do
        _wb_name_of "$_wb_line"
        [ -n "$_wb_name" ] || continue
        case $_wb_name in
            *_REF) continue ;;
        esac
        if ! _wb_has "$_wb_name" "$_wb_present"; then
            printf 'env.sh: %s is not set in %s\n' "$_wb_name" "$1" >&2
        fi
    done < "$2"
}

_wb_main() { # SELF: the path this file was sourced from
    _wb_conf=${WORKBENCH_CONF:-$HOME/.claude/workbench.conf}
    case $1 in
        */env.sh | env.sh) _wb_dflt=${1%env.sh}env.example ;;
        *) _wb_dflt= ;;
    esac
    _wb_example=${WORKBENCH_EXAMPLE:-$_wb_dflt}
    if [ -z "$_wb_example" ] || [ ! -r "$_wb_example" ]; then
        printf 'env.sh: no env.example found (set WORKBENCH_EXAMPLE), no settings loaded\n' >&2
        return 0
    fi
    if [ ! -r "$_wb_conf" ]; then
        printf 'env.sh: %s not found, no settings loaded\n' "$_wb_conf" >&2
        return 0
    fi
    _wb_load "$_wb_conf" "$_wb_example"
}

_wb_main "$_wb_self"

unset -f _wb_valid _wb_name_of _wb_has _wb_scan _wb_load _wb_main
unset _wb_self _wb_conf _wb_dflt _wb_example _wb_found _wb_listed _wb_present \
    _wb_line _wb_name _wb_value

# `go install` puts a finished script here, so it runs by name from anywhere.
# Not in env.ps1: Go's Windows installer adds this folder to PATH itself.
if command -v go >/dev/null 2>&1; then
    _wb_gobin=${GOBIN:-${GOPATH:-$HOME/go}/bin}
    case ":$PATH:" in
        *":$_wb_gobin:"*) ;;
        *) export PATH="$PATH:$_wb_gobin" ;;
    esac
    unset _wb_gobin
fi
