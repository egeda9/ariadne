# Where this checkout's virtualenv lives. Sourced, not executed.
#
# There are two working layouts, and the difference is not a preference:
#
#   in-tree   .venv/ next to the code. The normal case.
#   out-of-tree  under $HOME. Required when the checkout sits on a filesystem
#               that cannot host a virtualenv — exFAT/FAT (external drives, some
#               NAS mounts) support neither symlinks, which `venv` needs, nor
#               `chmod`, which `pip` needs for the scripts it installs.
#
# Auto-detection picks the right one by testing the filesystem, so neither case
# needs configuration. It is overridable because auto-detection should never be
# the only option for something this consequential:
#
#   VENV_MODE=auto|in-tree|out-of-tree     (default: auto)
#   VENV_DIR=/explicit/path                (wins over VENV_MODE)
#
# Everything that runs project code resolves the interpreter through here — one
# definition, so `start.sh` and `./py` can never disagree about which Python is
# "the" Python for this checkout.

# Where an out-of-tree virtualenv goes, derived from the checkout's absolute
# path. Per-checkout on purpose: a single shared path means two clones silently
# share one set of installed dependencies, and the second one to be set up
# appears to work until the two need different versions. Override with VENV_HOME.
graphrag_out_of_tree_dir() {
  local abs; abs="$(cd "${1:-.}" && pwd -P)"
  local digest; digest="$(printf '%s' "$abs" | cksum | cut -d' ' -f1)"
  printf '%s\n' "$HOME/.venvs/$(basename "$abs")-${digest}"
}

# Can the filesystem holding "$1" hold a symlink? exFAT/FAT cannot, and they
# also reject chmod — both of which a virtualenv needs.
graphrag_supports_symlinks() {
  local probe="$1/.symlink-probe.$$"
  if ln -s . "$probe" 2>/dev/null; then rm -f "$probe"; return 0; fi
  return 1
}

# Echo the virtualenv directory for this checkout. Never creates anything.
graphrag_venv_dir() {
  local root="${1:-.}"
  local outside="${VENV_HOME:-$(graphrag_out_of_tree_dir "$root")}"

  if [ -n "${VENV_DIR:-}" ]; then
    printf '%s\n' "$VENV_DIR"; return 0
  fi

  case "${VENV_MODE:-auto}" in
    in-tree)     printf '%s\n' "$root/.venv"; return 0 ;;
    out-of-tree) printf '%s\n' "$outside";    return 0 ;;
    auto) ;;
    *) echo "venv.sh: VENV_MODE must be auto, in-tree or out-of-tree (got '${VENV_MODE}')" >&2
       return 2 ;;
  esac

  # An existing in-tree virtualenv wins: it unambiguously belongs to this
  # checkout, so a checkout that already works keeps working.
  #
  # An existing out-of-tree one deliberately does NOT win. It lives outside the
  # tree, so its mere existence says nothing about whether *this* checkout should
  # use it — and preferring it meant a fresh clone on an ordinary disk silently
  # adopted another checkout's dependencies instead of creating its own.
  if [ -x "$root/.venv/bin/python" ]; then printf '%s\n' "$root/.venv"; return 0; fi

  if graphrag_supports_symlinks "$root"; then
    printf '%s\n' "$root/.venv"
  else
    printf '%s\n' "$outside"
  fi
}

# Create it if absent, with dependencies. Idempotent.
graphrag_ensure_venv() {
  local dir="$1" root="${2:-.}" quiet="${3:-}"
  [ -x "$dir/bin/python" ] && return 0

  [ -n "$quiet" ] || printf '==> Creating the virtualenv at %s…\n' "$dir"
  python3 -m venv "$dir" || return 1
  "$dir/bin/pip" install -q --upgrade pip
  "$dir/bin/pip" install -q -r "$root/requirements.txt"
}
