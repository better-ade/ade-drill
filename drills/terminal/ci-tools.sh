#!/bin/bash
# The real tools the terminal drill (story D10) needs on Ubuntu (it installs none itself): a virtual screen (Xvfb), a
# session bus (dbus-run-session), WebKitGTK's WebDriver, tauri-driver, xdotool for the GTK file chooser, GLib's Python
# bindings for the stand-in file manager, and xdg-utils, so an open reaches the stand-in default app.
# The WebDriver package is the one apt offers: webkitgtk-webdriver from Ubuntu 26.04 on, webkit2gtk-driver before it.
# `--webdriver-package` prints that choice and stops.
set -eu

has_candidate() {
  local c
  c="$(apt-cache policy "$1" 2>/dev/null | sed -n 's/^ *Candidate: //p' | head -n1)"
  [ -n "$c" ] && [ "$c" != "(none)" ]
}

webdriver_package() {
  local p
  for p in webkitgtk-webdriver webkit2gtk-driver; do
    if has_candidate "$p"; then echo "$p"; return 0; fi
  done
  echo "apt offers neither webkitgtk-webdriver nor webkit2gtk-driver, so there is no WebKitWebDriver to install" >&2
  return 1
}

if [ "${1:-}" = --webdriver-package ]; then webdriver_package; exit; fi

sudo=""; [ "$(id -u)" = 0 ] || sudo=sudo
$sudo apt-get update -qq
wd="$(webdriver_package)" || { echo "ci-tools: no WebDriver package, stopping" >&2; exit 1; }
echo "WebDriver package: $wd"
$sudo apt-get install -y -qq --no-install-recommends "$wd" xvfb dbus dbus-x11 xdotool python3-gi \
  gir1.2-glib-2.0 fonts-dejavu-core curl ca-certificates git file xdg-utils >/dev/null
TAURI_DRIVER_VERSION=2.1.0
command -v tauri-driver >/dev/null 2>&1 || cargo install tauri-driver --version "$TAURI_DRIVER_VERSION" --locked
command -v WebKitWebDriver >/dev/null 2>&1 || [ -x /usr/bin/WebKitWebDriver ] || { echo "no WebKitWebDriver after installing $wd" >&2; exit 1; }
echo "tools: $(command -v tauri-driver), $(command -v WebKitWebDriver || echo /usr/bin/WebKitWebDriver), $(Xvfb -version 2>&1 | grep -m1 -i 'x server' || echo Xvfb)"
