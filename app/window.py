"""News Provider as a desktop app: its own window, icon and taskbar button, no browser needed.

    python app/window.py

Uses the digest server if one is already running on port 8790 (for example the systemd service from
install-linux.sh) and leaves it running. Otherwise it starts serve.py itself and stops it when the window closes.
Only one copy runs: opening it again brings the window forward. The window remembers its size, place and zoom.
Stories open in your normal browser. F5 / Ctrl+R reloads, Ctrl+Shift+R rebuilds the edition now,
Alt+Left / Alt+Right go back and forward, Ctrl+= / Ctrl+- / Ctrl+0 zoom.
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
ICON = os.path.join(HERE, "icon.svg")
NAME = "News Provider"
APP = "news-provider"              # desktop file name, StartupWMClass and settings key
APP_ID = "Devyaegis.NewsProvider"  # Windows taskbar identity (the Start menu shortcut carries the same one)
PORT = 8790


def is_digest(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=1.5) as r:
            return NAME in r.read(4096).decode("utf-8", "ignore")
    except Exception:  # noqa: BLE001
        return False


def port_free(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def page(title: str, text: str) -> str:
    return ("<!doctype html><meta charset=utf-8><body style='margin:0;height:100vh;display:grid;place-items:center;"
            "background:#f4f1ea;color:#5d626c;font:15px system-ui,sans-serif'><div style='max-width:440px;"
            f"text-align:center'><p style='color:#16181d;font:600 22px Georgia,serif;margin:0 0 8px'>{title}</p>"
            f"<p style='margin:0;line-height:1.5'>{text}</p></div>"
            "<style>@media (prefers-color-scheme:dark){body{background:#121318!important;color:#9ca0aa!important}"
            "p:first-child{color:#ece8df!important}}</style>")


def main() -> int:
    if sys.platform == "win32":                       # its own taskbar button and icon, not Python's
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:  # noqa: BLE001
            pass
    from PySide6.QtCore import QSettings, QTimer, QUrl
    from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication, QMainWindow

    app = QApplication([sys.argv[0], "-name", APP])  # -name: the X11 window class, matched to the .desktop entry
    app.setApplicationName(APP)
    app.setDesktopFileName(APP)                       # Wayland app id, matched to news-provider.desktop
    app.setWindowIcon(QIcon(ICON))

    # one copy only: a second launch asks the first to come forward
    key = f"{APP}-{os.environ.get('USER') or os.environ.get('USERNAME') or 'user'}"
    probe = QLocalSocket()
    probe.connectToServer(key)
    if probe.waitForConnected(500):
        probe.write(b"open")
        probe.waitForBytesWritten(1000)
        probe.disconnectFromServer()
        return 0
    QLocalServer.removeServer(key)                    # a stale socket left by a crash
    ipc = QLocalServer()
    ipc.listen(key)

    settings = QSettings("devyaegis", APP)
    win = QMainWindow()
    win.setWindowTitle(NAME)
    win.setWindowIcon(QIcon(ICON))
    view = QWebEngineView(win)
    win.setCentralWidget(view)
    if not win.restoreGeometry(settings.value("window") or b""):
        win.resize(1280, 900)
    view.setZoomFactor(float(settings.value("zoom", 1.0)))

    profile = QWebEngineProfile(APP, app)
    store = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), APP, "webview")
    profile.setPersistentStoragePath(store)
    profile.setCachePath(os.path.join(store, "cache"))
    os.makedirs(store, exist_ok=True)
    log = open(os.path.join(os.path.dirname(store), "server.log"), "w", encoding="utf-8")   # the server's output

    state = {"proc": None, "url": f"http://localhost:{PORT}/"}

    def ours(u: QUrl) -> bool:
        home = QUrl(state["url"])
        return u.host() == home.host() and u.port() == home.port()

    class Page(QWebEnginePage):
        def acceptNavigationRequest(self, u, kind, main_frame):        # noqa: N802 (Qt's name)
            if main_frame and u.scheme() in ("http", "https") and not ours(u):
                QDesktopServices.openUrl(u)            # stories: the normal browser
                return False
            return super().acceptNavigationRequest(u, kind, main_frame)

        def createWindow(self, _kind):                 # noqa: N802  target=_blank: the normal browser
            return Outside(self.profile(), self)

    class Outside(QWebEnginePage):
        def acceptNavigationRequest(self, u, kind, main_frame):        # noqa: N802
            QDesktopServices.openUrl(u)
            self.deleteLater()
            return False

    view.setPage(Page(profile, view))
    view.titleChanged.connect(lambda t: win.setWindowTitle(t if t and NAME in t else NAME))

    def stop_server():
        proc = state["proc"]
        state["proc"] = None
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()

    def set_zoom(z: float):
        z = min(max(round(z, 2), 0.5), 2.5)
        view.setZoomFactor(z)
        settings.setValue("zoom", z)

    def rebuild():
        if not view.url().toString().startswith(state["url"]):
            return
        view.setHtml(page("Building today's edition…", "Fetching the feeds. This takes a minute."))
        QTimer.singleShot(50, lambda: view.load(QUrl(state["url"] + "?refresh")))

    def bring_forward():
        conn = ipc.nextPendingConnection()
        if conn:
            conn.close()
        if win.isMinimized():
            win.showNormal()
        win.show()
        win.raise_()
        win.activateWindow()

    ipc.newConnection.connect(bring_forward)
    for keys, act in ((("Ctrl+R", "F5"), view.reload), (("Ctrl+Shift+R",), rebuild),
                      (("Alt+Left",), view.back), (("Alt+Right",), view.forward),
                      (("Ctrl+=", "Ctrl++"), lambda: set_zoom(view.zoomFactor() + 0.1)),
                      (("Ctrl+-",), lambda: set_zoom(view.zoomFactor() - 0.1)), (("Ctrl+0",), lambda: set_zoom(1.0))):
        for k in keys:
            QShortcut(QKeySequence(k), win, act)

    def closing():
        settings.setValue("window", win.saveGeometry())
        stop_server()

    app.aboutToQuit.connect(closing)
    win.show()
    view.setHtml(page("Opening today's edition…", ""))
    app.processEvents()

    if not is_digest(state["url"]):                    # nothing running yet: start our own server
        port = PORT if port_free(PORT) else free_port()
        state["url"] = f"http://localhost:{port}/"
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        state["proc"] = subprocess.Popen([sys.executable, os.path.join(REPO, "serve.py"), "--port", str(port)],
                                         cwd=REPO, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                         creationflags=flags)
        view.setHtml(page("Opening today's edition…", "If the page is out of date it is rebuilt first, "
                          "which takes about a minute."))
        end = time.time() + 300                        # a stale page is rebuilt before the server answers
        poll = QTimer(win)

        def check():
            if is_digest(state["url"]):
                poll.stop()
                view.load(QUrl(state["url"]))
            elif state["proc"] is None or state["proc"].poll() is not None or time.time() > end:
                poll.stop()
                stop_server()
                view.setHtml(page("News Provider didn't start", f"Its output is in <code>{log.name}</code>."))

        poll.timeout.connect(check)
        poll.start(250)
    else:
        view.load(QUrl(state["url"]))

    shot = os.environ.get("NEWS_WINDOW_SHOT")          # for checking the window: save what it shows, then close
    if shot:
        view.loadFinished.connect(lambda ok: ok and view.url().scheme() == "http" and QTimer.singleShot(
            2500, lambda: (win.grab().save(shot), app.quit())))
    try:
        return app.exec()
    finally:
        stop_server()


if __name__ == "__main__":
    sys.exit(main())
