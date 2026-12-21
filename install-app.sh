#!/usr/bin/env bash
# Add News Provider to Linux like any other app (KDE, GNOME, ...), for the current user: in the app menu with its
# icon (search for it, pin it to the taskbar), and `news-provider` in the terminal. Run it again after moving the folder.
#   ./install-app.sh            add or update
#   ./install-app.sh --remove   take it away again (the archive of past editions stays)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
APP=news-provider
DESKTOP="$HOME/.local/share/applications/$APP.desktop"
ICON="$HOME/.local/share/icons/hicolor/scalable/apps/$APP.svg"
BIN="$HOME/.local/bin/$APP"
DATA="$HOME/.local/bin/$APP-data"
WIDGET=dev.newsprovider.widget

refresh() {
  update-desktop-database "$(dirname "$DESKTOP")" 2>/dev/null || true
  gtk-update-icon-cache -q "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
  command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 --noincremental >/dev/null 2>&1 || true   # KDE's app menu
}

if [[ "${1:-}" == "--remove" ]]; then
  rm -f "$DESKTOP" "$ICON"
  grep -qs "News Provider launcher" "$BIN" && rm -f "$BIN"
  grep -qs "News Provider data" "$DATA" && rm -f "$DATA"
  command -v kpackagetool6 >/dev/null && kpackagetool6 -t Plasma/Applet -r "$WIDGET" >/dev/null 2>&1 || true
  refresh
  echo "Removed News Provider and its widget from the app menu. Window settings: ~/.config/devyaegis/$APP.conf, ~/.local/share/$APP"
  exit 0
fi

# The window is Qt's web view (PySide6 + Qt WebEngine)
need=()
python3 -c "import PySide6.QtWebEngineWidgets" 2>/dev/null || need+=(pyside6 qt6-webengine)
if (( ${#need[@]} )); then
  if command -v pacman >/dev/null; then
    echo "Installing ${need[*]}..."
    sudo pacman -S --needed --noconfirm "${need[@]}"
  else
    echo "Install these first with your package manager: ${need[*]}"; exit 1
  fi
fi

chmod +x "$ROOT/news.sh"
mkdir -p "$(dirname "$DESKTOP")" "$(dirname "$ICON")" "$(dirname "$BIN")"
cp "$ROOT/app/icon.svg" "$ICON"
printf '#!/usr/bin/env sh\n# News Provider launcher (made by install-app.sh)\nexec sh "%s/news.sh" "$@"\n' "$ROOT" > "$BIN"
chmod +x "$BIN"
# What the widget reads: the running digest server's edition, else the last one built on disk
cat > "$DATA" <<DATAEOF
#!/usr/bin/env sh
# News Provider data (made by install-app.sh): today's edition as JSON, for the widget
curl -fsS --max-time 3 http://127.0.0.1:8790/data.json 2>/dev/null || cat "$ROOT/site/data.json"
DATAEOF
chmod +x "$DATA"
cat > "$DESKTOP" <<DESK
[Desktop Entry]
Type=Application
Name=News Provider
GenericName=News digest
Comment=The daily Philippine news digest
Exec=sh "$ROOT/news.sh"
Icon=$APP
Terminal=false
Categories=Network;News;
StartupWMClass=$APP
StartupNotify=true
Keywords=news;digest;philippines;weather;transit;
DESK
chmod +x "$DESKTOP"

# The widget (KDE Plasma 6): right-click the desktop or a panel > Add Widgets > News Provider
if command -v kpackagetool6 >/dev/null; then
  kpackagetool6 -t Plasma/Applet -u "$ROOT/plasmoid" >/dev/null 2>&1 \
    || kpackagetool6 -t Plasma/Applet -i "$ROOT/plasmoid" >/dev/null
  WIDGET_NOTE="The News Provider widget is in Add Widgets (restart Plasma if it was already on screen: systemctl --user restart plasma-plasmashell)."
else
  WIDGET_NOTE="kpackagetool6 not found, so the Plasma widget wasn't installed."
fi
refresh
echo "Ready: News Provider is in your app menu, and news-provider works in the terminal."
echo "$WIDGET_NOTE"
case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) echo "Add ~/.local/bin to your PATH for the terminal command." ;; esac
echo "The window starts the digest server while it is open. To keep it running (and rebuilding at 6 AM / 6 PM)"
echo "even when the window is closed, also run ./install-linux.sh; the window then uses that server."
