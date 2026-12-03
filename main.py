"""Tarkov Loot Overlay - entry point.

Run:  python main.py
"""
import sys
import threading

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QApplication

from tarkov_overlay.config import ConfigStore
from tarkov_overlay.data import DataStore
from tarkov_overlay.overlay import Overlay
from tarkov_overlay.panel import Panel
from tarkov_overlay.scanner import Scanner


class HotkeyBridge(QObject):
    """pynput runs on its own thread; bounce key presses onto the Qt thread."""
    toggle_overlay = pyqtSignal()
    toggle_scan = pyqtSignal()
    toggle_panel = pyqtSignal()
    reset_baseline = pyqtSignal()

    def start(self, s):
        try:
            from pynput import keyboard
        except Exception as e:
            print(f"[hotkeys] disabled ({e})")
            return
        try:
            self._hk = keyboard.GlobalHotKeys({
                s.hotkey_toggle_overlay: self.toggle_overlay.emit,
                s.hotkey_toggle_scan: self.toggle_scan.emit,
                s.hotkey_show_panel: self.toggle_panel.emit,
                s.hotkey_reset_baseline: self.reset_baseline.emit,
            })
            self._hk.daemon = True
            self._hk.start()
        except Exception as e:
            print(f"[hotkeys] could not register: {e}")


class DataLoader(QObject):
    """Loads prices off the UI thread so the overlay never freezes."""
    done = pyqtSignal(str)

    def __init__(self, data, store):
        super().__init__()
        self.data, self.store = data, store
        self._busy = False

    def start(self, force=False):
        if self._busy:
            return
        self._busy = True

        def work():
            try:
                msg = self.data.load(self.store.settings, force=force)
            except Exception as e:
                msg = f"Data error: {e}"
            self._busy = False
            self.done.emit(msg)

        threading.Thread(target=work, daemon=True).start()


def lower_priority():
    """Run below normal priority so OCR never steals CPU time from the game."""
    if sys.platform == "win32":
        import ctypes
        BELOW_NORMAL_PRIORITY_CLASS = 0x4000
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(),
                                                BELOW_NORMAL_PRIORITY_CLASS)


def main():
    lower_priority()
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    store = ConfigStore()
    data = DataStore()
    msg = data.load(store.settings)
    print("[data]", msg)

    overlay = Overlay(store)
    panel = Panel(store, data)
    panel.data_status.setText(msg)
    scanner = Scanner(store, data)

    scanner.results.connect(overlay.set_matches)
    scanner.status.connect(panel.status.setText)

    loader = DataLoader(data, store)

    def on_data_loaded(msg):
        panel.data_status.setText(msg)
        scanner.rebuild_matcher()
        panel.reload_tables()
        overlay.update()

    loader.done.connect(on_data_loaded)

    def on_settings_applied(reload):
        if reload:
            loader.start(force=False)
        panel.refresh_colors()
        overlay.update()

    def refresh_data():
        panel.data_status.setText("Refreshing prices...")
        loader.start(force=True)

    panel.settings_tab.applied.connect(on_settings_applied)
    panel.settings_tab.refresh_data.connect(refresh_data)
    panel.settings_tab.debug_snapshot.connect(lambda: setattr(scanner, "debug_next", True))
    panel.items_tab.changed.connect(overlay.update)
    panel.ammo_tab.changed.connect(overlay.update)
    panel.needed_tab.changed.connect(overlay.update)

    def toggle_overlay():
        store.settings.overlay_visible = not store.settings.overlay_visible
        overlay.setVisible(store.settings.overlay_visible)

    def toggle_scan():
        store.settings.scan_enabled = not store.settings.scan_enabled
        if not store.settings.scan_enabled:
            overlay.set_matches([], (0, 0, 0, 0))
        panel.settings_tab.sync_from_settings()
        panel.status.setText("Scanning " + ("ON" if store.settings.scan_enabled else "OFF"))

    def toggle_panel():
        if panel.isVisible() and not panel.isMinimized():
            panel.hide()
        else:
            panel.showNormal()
            panel.raise_()

    hk = HotkeyBridge()
    hk.toggle_overlay.connect(toggle_overlay)
    hk.toggle_scan.connect(toggle_scan)
    hk.toggle_panel.connect(toggle_panel)

    def reset_baseline():
        scanner.tracker.request_reset()
        panel.status.setText("Baseline reset: your current inventory counts as 'already had'")

    hk.reset_baseline.connect(reset_baseline)
    panel.settings_tab.reset_baseline.connect(reset_baseline)
    hk.start(store.settings)

    # Auto-refresh prices in the background on the configured interval.
    timer = QTimer()
    timer.timeout.connect(lambda: loader.start(force=False))
    timer.start(max(5, store.settings.data_max_age_min) * 60 * 1000)

    overlay.setGeometry(QGuiApplication.primaryScreen().geometry())
    if store.settings.overlay_visible:
        overlay.show()
    if "--minimized" in sys.argv:
        panel.showMinimized()   # auto-started with Tarkov: stay out of the way, F10 opens it
    else:
        panel.show()
    scanner.start()

    app.aboutToQuit.connect(lambda: (scanner.stop(), scanner.wait(3000), store.save()))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
