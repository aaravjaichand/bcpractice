#!/bin/sh
# bcpractice installer for macOS and Linux.
#
#   curl -fsSL https://raw.githubusercontent.com/aaravjaichand/bcpractice/main/install.sh | bash
#
# Finds Python 3.10+, installs pipx if needed, then installs bcpractice from
# PyPI. Re-running the script updates an existing install to the latest version.

set -eu

say() { printf '%s\n' "$*"; }

# ---------- Python 3.10+ ----------
PYTHON=""
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 &&
       "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
        PYTHON=$(command -v "$candidate")
        break
    fi
done

if [ -z "$PYTHON" ]; then
    say "bcpractice needs Python 3.10 or newer, which was not found."
    if [ "$(uname)" = "Darwin" ]; then
        say "Install it with Homebrew (brew install python) or from https://www.python.org/downloads/,"
    else
        say "Install it with your package manager (e.g. sudo apt install python3),"
    fi
    say "then re-run this script."
    exit 1
fi

say "Using $("$PYTHON" --version) at $PYTHON"

# ---------- pipx ----------
# pipx keeps bcpractice isolated from the system Python. Prefer an existing
# pipx; otherwise install one (via Homebrew on macOS when available).
PIPX_MODE="command"
if ! command -v pipx >/dev/null 2>&1; then
    say "Installing pipx..."
    if [ "$(uname)" = "Darwin" ] && command -v brew >/dev/null 2>&1; then
        brew install pipx
    else
        "$PYTHON" -m pip install --user --quiet pipx
        PIPX_MODE="module"
    fi
fi

pipx_run() {
    if [ "$PIPX_MODE" = "command" ] && command -v pipx >/dev/null 2>&1; then
        pipx "$@"
    else
        "$PYTHON" -m pipx "$@"
    fi
}

# ---------- bcpractice ----------
say "Installing bcpractice..."
pipx_run install --force bcpractice
pipx_run ensurepath >/dev/null 2>&1 || true

# ---------- LaTeX check ----------
if ! command -v pdflatex >/dev/null 2>&1; then
    say ""
    say "Note: pdflatex was not found. bcpractice needs a LaTeX distribution to produce PDFs:"
    say "  macOS:   brew install --cask mactex-no-gui"
    say "  Ubuntu:  sudo apt install texlive-latex-extra"
    say "Without it, bcpractice can still generate .tex files."
fi

# ---------- done ----------
say ""
if command -v bcpractice >/dev/null 2>&1; then
    say "bcpractice installed. Run 'bcpractice setup' to get started."
else
    say "bcpractice installed. Open a new terminal (so PATH changes take effect),"
    say "then run 'bcpractice setup' to get started."
fi
