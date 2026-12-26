#!/bin/sh
# Connects this computer to your others through OpenAgentNet: https://openagentnet.vercel.app/connect
# It puts one small program into ~/.openagentnet/app and starts it. Remove that folder to undo it.
set -eu

main() {
  app="$HOME/.openagentnet/app"
  from="oan-mcp @ https://github.com/vincenzo-afk/OpenAgentNet/archive/refs/heads/main.zip#subdirectory=mcp-server"
  mkdir -p "$HOME/.openagentnet"
  echo "Getting ready. The first time takes about a minute."

  python=""
  for p in python3.14 python3.13 python3.12 python3.11 python3; do
    if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys, venv, ensurepip; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then
      python="$p"
      break
    fi
  done

  if [ -n "$python" ]; then
    [ -x "$app/bin/python" ] && "$app/bin/python" -m pip --version >/dev/null 2>&1 || "$python" -m venv --clear "$app"
    "$app/bin/python" -m pip install --quiet --disable-pip-version-check --upgrade --force-reinstall --no-deps "$from"
    "$app/bin/python" -m pip install --quiet --disable-pip-version-check "$from"
  else
    # No Python 3.11 or newer here: uv, from its makers, brings one that only this program uses.
    uv="$(command -v uv || true)"
    if [ -z "$uv" ]; then
      uv="$HOME/.openagentnet/uv/uv"
      [ -x "$uv" ] || curl -fsSL https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$HOME/.openagentnet/uv" UV_NO_MODIFY_PATH=1 sh >/dev/null
    fi
    [ -x "$app/bin/python" ] || "$uv" venv --quiet --python 3.12 "$app"
    "$uv" pip install --quiet --python "$app/bin/python" --reinstall-package oan-mcp "$from"
  fi

  export OAN_BASE_URL="https://openagentnet.vercel.app/v1"
  # The program asks you things, so it reads from the terminal and not from this script.
  if (: </dev/tty) 2>/dev/null; then exec "$app/bin/oan-agent" connect "$@" </dev/tty; fi
  exec "$app/bin/oan-agent" connect "$@"
}

main "$@"
