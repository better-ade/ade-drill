#!/bin/bash
# The real tools the terminal drill (story D10) needs on Ubuntu (it installs none itself): a virtual screen (Xvfb), a
# session bus (dbus-run-session), WebKitGTK's WebDriver (webkit2gtk-driver), tauri-driver, xdotool for the GTK file
# chooser, GLib's Python bindings for the stand-in file manager, and xdg-utils, so an open reaches the stand-in default app.
set -eu
sudo=""; [ "$(id -u)" = 0 ] || sudo=sudo
$sudo apt-get update -qq
$sudo apt-get install -y -qq --no-install-recommends webkit2gtk-driver xvfb dbus dbus-x11 xdotool python3-gi \
  gir1.2-glib-2.0 fonts-dejavu-core curl ca-certificates git file xdg-utils >/dev/null
TAURI_DRIVER_VERSION=2.1.0
command -v tauri-driver >/dev/null 2>&1 || cargo install tauri-driver --version "$TAURI_DRIVER_VERSION" --locked
command -v WebKitWebDriver >/dev/null 2>&1 || [ -x /usr/bin/WebKitWebDriver ] || { echo "no WebKitWebDriver after installing webkit2gtk-driver" >&2; exit 1; }
echo "tools: $(command -v tauri-driver), $(command -v WebKitWebDriver || echo /usr/bin/WebKitWebDriver), $(Xvfb -version 2>&1 | grep -m1 -i 'x server' || echo Xvfb)"
