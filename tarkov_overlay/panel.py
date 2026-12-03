"""Control panel: Items / Ammo tag tables + Settings."""
from PyQt6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QPushButton, QSpinBox, QTableView,
    QTabWidget, QVBoxLayout, QWidget,
)

from .config import TAG_COLORS
from .data import fmt_rub
from .rules import classify

SORT_ROLE = Qt.ItemDataRole.UserRole + 1


# --------------------------------------------------------------------------- models
class _TagModel(QAbstractTableModel):
    columns: list = []

    def __init__(self, store, items):
        super().__init__()
        self.store = store
        self.rows = items

    def set_items(self, items):
        self.beginResetModel()
        self.rows = items
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.columns)

    def headerData(self, section, orient, role=Qt.ItemDataRole.DisplayRole):
        if orient == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.columns[section][0]
        return None

    def data(self, idx, role=Qt.ItemDataRole.DisplayRole):
        it = self.rows[idx.row()]
        getter = self.columns[idx.column()][1]
        if role == Qt.ItemDataRole.DisplayRole:
            return getter(it, self.store)
        if role == SORT_ROLE:
            key = self.columns[idx.column()][2]
            return key(it, self.store) if key else getter(it, self.store)
        if role == Qt.ItemDataRole.BackgroundRole:
            tag = classify(it, self.store.settings)
            if tag:
                c = QColor(TAG_COLORS[tag])
                c.setAlpha(70 if self.store.get_tag(it.id) else 30)  # manual = stronger
                return c
        return None

    def refresh(self):
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, len(self.columns) - 1))


def _tag_text(it, st):
    manual = st.get_tag(it.id)
    eff = classify(it, st.settings)
    if manual:
        return f"{manual} (manual)"
    return f"{eff} (auto)" if eff else ""


class ItemModel(_TagModel):
    columns = [
        ("Name", lambda i, s: i.name, None),
        ("Short", lambda i, s: i.short, None),
        ("Size", lambda i, s: f"{i.width}x{i.height}", lambda i, s: i.slots),
        ("Flea", lambda i, s: fmt_rub(i.flea_price) if i.flea_price else "-", lambda i, s: i.flea_price),
        ("Best trader", lambda i, s: f"{fmt_rub(i.trader_price)} {i.trader_name}", lambda i, s: i.trader_price),
        ("Best", lambda i, s: f"{fmt_rub(i.best_price)} {i.best_where}", lambda i, s: i.best_price),
        ("Per slot", lambda i, s: fmt_rub(i.per_slot), lambda i, s: i.per_slot),
        ("Tag", _tag_text, None),
    ]


class AmmoModel(_TagModel):
    columns = [
        ("Caliber", lambda i, s: i.ammo.caliber_name, None),
        ("Name", lambda i, s: i.name, None),
        ("Short", lambda i, s: i.short, None),
        ("Damage", lambda i, s: f"{i.ammo.damage}x{i.ammo.projectiles}" if i.ammo.projectiles > 1 else str(i.ammo.damage),
         lambda i, s: i.ammo.damage * i.ammo.projectiles),
        ("Pen", lambda i, s: str(i.ammo.pen), lambda i, s: i.ammo.pen),
        ("Armor dmg", lambda i, s: f"{i.ammo.armor_damage}%", lambda i, s: i.ammo.armor_damage),
        ("Frag", lambda i, s: f"{i.ammo.frag * 100:.0f}%", lambda i, s: i.ammo.frag),
        ("Price", lambda i, s: f"{fmt_rub(i.best_price)} {i.best_where}", lambda i, s: i.best_price),
        ("Tag", _tag_text, None),
    ]


class Filter(QSortFilterProxyModel):
    def __init__(self, store):
        super().__init__()
        self.store = store
        self.text = ""
        self.mode = "All"
        self.caliber = "All"
        self.setSortRole(SORT_ROLE)

    def set(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        it = self.sourceModel().rows[row]
        if self.text:
            t = self.text.lower()
            if t not in it.name.lower() and t not in it.short.lower():
                return False
        if self.caliber != "All" and it.ammo and it.ammo.caliber_name != self.caliber:
            return False
        m = self.mode
        if m == "All":
            return True
        tag = classify(it, self.store.settings)
        if m == "Manually tagged":
            return bool(self.store.get_tag(it.id))
        if m == "Untagged":
            return tag is None
        return tag == m.lower()

    def lessThan(self, a, b):
        va, vb = self.sourceModel().data(a, SORT_ROLE), self.sourceModel().data(b, SORT_ROLE)
        try:
            return va < vb
        except TypeError:
            return str(va) < str(vb)


# --------------------------------------------------------------------------- tabs
class _TableTab(QWidget):
    changed = pyqtSignal()

    def __init__(self, store, model, tag_buttons):
        super().__init__()
        self.store = store
        self.model = model
        self.proxy = Filter(store)
        self.proxy.setSourceModel(model)

        self.search = QLineEdit(placeholderText="Search name or short name...")
        self.search.textChanged.connect(lambda t: self.proxy.set(text=t))
        self.mode = QComboBox()
        self.mode.addItems(["All", "Green", "Red", "Purple", "Manually tagged", "Untagged"])
        self.mode.currentTextChanged.connect(lambda t: self.proxy.set(mode=t))

        self.top = QHBoxLayout()
        self.top.addWidget(self.search, 3)
        self.top.addWidget(QLabel("Show:"))
        self.top.addWidget(self.mode, 1)

        self.view = QTableView()
        self.view.setModel(self.proxy)
        self.view.setSortingEnabled(True)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.view.verticalHeader().setVisible(False)
        self.view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.view.horizontalHeader().setStretchLastSection(True)
        self.view.setColumnWidth(0, 260)

        btns = QHBoxLayout()
        btns.addWidget(QLabel("Tag selected:"))
        for text, tag in tag_buttons:
            b = QPushButton(text)
            if tag in TAG_COLORS and tag:
                b.setStyleSheet(f"QPushButton {{ border: 2px solid {TAG_COLORS[tag]}; padding: 4px 10px; }}")
            b.clicked.connect(lambda _=False, t=tag: self.tag_selected(t))
            btns.addWidget(b)
        btns.addStretch()
        self.btns = btns

        lay = QVBoxLayout(self)
        lay.addLayout(self.top)
        lay.addWidget(self.view)
        lay.addLayout(btns)

    def selected_items(self):
        rows = {self.proxy.mapToSource(i).row() for i in self.view.selectionModel().selectedRows()}
        return [self.model.rows[r] for r in rows]

    def visible_items(self):
        return [self.model.rows[self.proxy.mapToSource(self.proxy.index(r, 0)).row()]
                for r in range(self.proxy.rowCount())]

    def tag_selected(self, tag):
        for it in self.selected_items():
            self.store.set_tag(it.id, tag)
        self.commit()

    def commit(self):
        self.store.save()
        self.model.refresh()
        self.changed.emit()


class ItemsTab(_TableTab):
    def __init__(self, store, items):
        super().__init__(store, ItemModel(store, items), [
            ("Always green", "green"), ("Always red", "red"), ("Clear (use price)", None),
        ])
        need_b = QPushButton("Add to Needed (purple)")
        need_b.setStyleSheet(f"QPushButton {{ border: 2px solid {TAG_COLORS['purple']}; padding: 4px 10px; }}")
        need_b.clicked.connect(self.add_needed)
        self.btns.insertWidget(self.btns.count() - 1, need_b)
        self.view.sortByColumn(6, Qt.SortOrder.DescendingOrder)
        hint = QLabel("Every item is GREEN if its value per slot is at or above your threshold (Settings), "
                      "otherwise RED. Items on your Needed list are PURPLE. Tags here override the price rule.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #888;")
        self.layout().insertWidget(0, hint)


    def add_needed(self):
        for it in self.selected_items():
            if it.id not in self.store.settings.needed_items:
                self.store.settings.needed_items.append(it.id)
        self.commit()
        self.needed_changed.emit()

    needed_changed = pyqtSignal()


class NeededTab(QWidget):
    """Your own list of items you need (quests, hideout, crafts...). They show PURPLE in raid."""
    changed = pyqtSignal()

    def __init__(self, store, data):
        super().__init__()
        self.store, self.data = store, data
        hint = QLabel("Items you need show up PURPLE in game. Search, select, and Add. "
                      "Remove them once you have enough.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #888;")
        self.search = QLineEdit(placeholderText="Search an item to add (name or short name)...")
        self.results = QListWidget()
        self.results.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.results.itemDoubleClicked.connect(lambda _: self.add())
        add_b = QPushButton("Add selected  →")
        add_b.setStyleSheet(f"QPushButton {{ border: 2px solid {TAG_COLORS['purple']}; padding: 4px 10px; }}")
        add_b.clicked.connect(self.add)
        self.needed = QListWidget()
        self.needed.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.needed.itemDoubleClicked.connect(lambda _: self.remove())
        rem_b = QPushButton("Remove selected")
        rem_b.clicked.connect(self.remove)
        clear_b = QPushButton("Clear list")
        clear_b.clicked.connect(self.clear)

        left = QVBoxLayout(); left.addWidget(self.search); left.addWidget(self.results); left.addWidget(add_b)
        right = QVBoxLayout(); self.count_lbl = QLabel(); right.addWidget(self.count_lbl)
        right.addWidget(self.needed)
        rb = QHBoxLayout(); rb.addWidget(rem_b); rb.addWidget(clear_b); rb.addStretch(); right.addLayout(rb)
        cols = QHBoxLayout(); cols.addLayout(left, 1); cols.addLayout(right, 1)
        lay = QVBoxLayout(self); lay.addWidget(hint); lay.addLayout(cols)
        self.search.textChanged.connect(self.do_search)
        self.do_search("")
        self.refresh()

    def _row(self, it):
        w = QListWidgetItem(f"{it.name}   [{it.short}]   {fmt_rub(it.best_price)} {it.best_where}")
        w.setData(Qt.ItemDataRole.UserRole, it.id)
        return w

    def do_search(self, text):
        self.results.clear()
        t = text.strip().lower()
        if len(t) < 2:
            self.results.addItem("Type at least 2 letters...")
            return
        hits = [i for i in self.data.items.values()
                if "preset" not in i.types and (t in i.name.lower() or t in i.short.lower())]
        hits.sort(key=lambda i: (not i.short.lower().startswith(t), not i.name.lower().startswith(t), i.name))
        for it in hits[:200]:
            self.results.addItem(self._row(it))

    def add(self):
        for w in self.results.selectedItems():
            iid = w.data(Qt.ItemDataRole.UserRole)
            if iid and iid not in self.store.settings.needed_items:
                self.store.settings.needed_items.append(iid)
        self._commit()

    def remove(self):
        drop = {w.data(Qt.ItemDataRole.UserRole) for w in self.needed.selectedItems()}
        self.store.settings.needed_items = [i for i in self.store.settings.needed_items if i not in drop]
        self._commit()

    def clear(self):
        self.store.settings.needed_items = []
        self._commit()

    def _commit(self):
        self.store.save()
        self.refresh()
        self.changed.emit()

    def refresh(self):
        self.needed.clear()
        for iid in self.store.settings.needed_items:
            it = self.data.items.get(iid)
            if it:
                w = self._row(it)
                w.setForeground(QColor(TAG_COLORS["purple"]))
                self.needed.addItem(w)
        self.count_lbl.setText(f"<b>Needed ({self.needed.count()})</b> - shown purple in game")


class AmmoTab(_TableTab):
    def __init__(self, store, items):
        super().__init__(store, AmmoModel(store, items), [
            ("Green (pick up)", "green"), ("Red (drop)", "red"), ("Clear", None),
        ])
        self.caliber = QComboBox()
        self.top.insertWidget(1, QLabel("Caliber:"))
        self.top.insertWidget(2, self.caliber, 1)
        self.caliber.currentTextChanged.connect(lambda t: self.proxy.set(caliber=t or "All"))
        self.fill_calibers()

        self.pen = QSpinBox(minimum=0, maximum=100, value=40)
        g = QPushButton("Green if pen >=")
        r = QPushButton("Red if pen <")
        g.clicked.connect(lambda: self.rule(lambda a: a.pen >= self.pen.value(), "green"))
        r.clicked.connect(lambda: self.rule(lambda a: a.pen < self.pen.value(), "red"))
        self.btns.addWidget(QLabel("  Rule on shown rows:"))
        self.btns.addWidget(g)
        self.btns.addWidget(r)
        self.btns.addWidget(self.pen)
        self.view.sortByColumn(4, Qt.SortOrder.DescendingOrder)

    def fill_calibers(self):
        cals = sorted({i.ammo.caliber_name for i in self.model.rows})
        cur = self.caliber.currentText()
        self.caliber.blockSignals(True)
        self.caliber.clear()
        self.caliber.addItems(["All"] + cals)
        if cur in cals:
            self.caliber.setCurrentText(cur)
        self.caliber.blockSignals(False)

    def rule(self, pred, tag):
        for it in self.visible_items():
            if pred(it.ammo):
                self.store.set_tag(it.id, tag)
        self.commit()


class SettingsTab(QWidget):
    applied = pyqtSignal(bool)   # True if data needs reloading
    refresh_data = pyqtSignal()
    debug_snapshot = pyqtSignal()
    reset_baseline = pyqtSignal()

    def __init__(self, store):
        super().__init__()
        self.store = store
        s = store.settings
        f = QFormLayout(self)

        def section(t):
            l = QLabel(f"<b>{t}</b>")
            l.setContentsMargins(0, 10, 0, 0)
            f.addRow(l)

        section("Prices")
        self.market = QComboBox()
        self.market.addItem("Regular PvP", "regular")
        self.market.addItem("Seasonal", "pvp-season")
        self.market.setCurrentIndex(max(0, self.market.findData(s.market)))
        f.addRow("Market", self.market)
        self.no_flea = QCheckBox("No Flea Market (e.g. seasonal modifier): use trader prices only")
        self.no_flea.setChecked(s.no_flea)
        f.addRow("", self.no_flea)
        self.flea_src = QComboBox(); self.flea_src.addItems(["lastLow", "avg24h"]); self.flea_src.setCurrentText(s.flea_price_source)
        f.addRow("Flea price source", self.flea_src)
        self.fee = QDoubleSpinBox(minimum=0, maximum=50, value=s.flea_fee_pct, suffix=" %")
        f.addRow("Subtract from flea price (fees)", self.fee)

        section("Color rules")
        self.thresh = QSpinBox(minimum=0, maximum=10_000_000, singleStep=5000, value=s.green_threshold, prefix="₽ ")
        self.thresh.setGroupSeparatorShown(True)
        f.addRow("Green if value >= (else red)", self.thresh)
        self.per_slot = QCheckBox("Compare value per inventory slot (recommended)"); self.per_slot.setChecked(s.threshold_per_slot)
        f.addRow("", self.per_slot)
        self.untagged = QCheckBox("Show ammo you haven't tagged in the Ammo tab (gray, with pen/damage)"); self.untagged.setChecked(s.show_untagged)
        f.addRow("", self.untagged)

        section("What to show")
        self.vendor = QCheckBox("Simple mode: label EVERY item with its vendor (trader) sell price")
        self.vendor.setChecked(s.vendor_only)
        f.addRow("", self.vendor)
        self.hide_gear = QCheckBox("Never show my own gear (helmet, armor, rig, backpack, dogtag, weapons, secure container)")
        self.hide_gear.setChecked(s.hide_my_gear)
        f.addRow("", self.hide_gear)
        self.new_only = QCheckBox("My inventory: only show items I LOOTED this raid (never what I brought in)")
        self.new_only.setChecked(s.new_items_only)
        f.addRow("", self.new_only)
        self.in_stash = QCheckBox("Also price everything in my stash (out of raid)")
        self.in_stash.setChecked(s.show_in_stash)
        f.addRow("", self.in_stash)
        self.show_loot = QCheckBox("Container / body I'm looting: show everything")
        self.show_loot.setChecked(s.show_loot_area)
        f.addRow("", self.show_loot)
        self.tips = QCheckBox("Show price next to hover tooltips / inspect windows")
        self.tips.setChecked(s.show_tooltips)
        f.addRow("", self.tips)
        area_row = QHBoxLayout()
        pick_b = QPushButton("Set loot area..."); pick_b.clicked.connect(self.pick_area)
        gear_b = QPushButton("Set gear-slot area..."); gear_b.clicked.connect(lambda: self.pick_area("gear_area"))
        base_b = QPushButton("New raid: forget looted items (F7)"); base_b.clicked.connect(self.reset_baseline.emit)
        self.area_lbl = QLabel(self._area_text())
        area_row.addWidget(pick_b); area_row.addWidget(gear_b); area_row.addWidget(base_b); area_row.addWidget(self.area_lbl); area_row.addStretch()
        f.addRow("Loot area", area_row)

        section("Scanning")
        self.scan = QCheckBox("Scanning enabled"); self.scan.setChecked(s.scan_enabled)
        f.addRow("", self.scan)
        self.focus = QCheckBox("Only scan while Tarkov is the active window"); self.focus.setChecked(s.only_when_tarkov_focused)
        f.addRow("", self.focus)
        self.interval = QSpinBox(minimum=200, maximum=10000, singleStep=100, value=s.scan_interval_ms, suffix=" ms")
        f.addRow("Scan every", self.interval)
        self.monitor = QSpinBox(minimum=0, maximum=8, value=s.monitor, specialValueText="auto (Tarkov's screen)")
        f.addRow("Monitor (0 = auto, 1 = primary)", self.monitor)
        self.ocr = QComboBox(); self.ocr.addItems(["auto", "rapidocr", "windows", "tesseract"]); self.ocr.setCurrentText(s.ocr_backend)
        f.addRow("OCR engine", self.ocr)
        self.upscale = QDoubleSpinBox(minimum=1.0, maximum=3.0, singleStep=0.25, value=s.ocr_upscale)
        f.addRow("OCR upscale (higher = better on small text, slower)", self.upscale)
        self.slot = QDoubleSpinBox(minimum=40, maximum=100, singleStep=0.5, value=s.slot_px_at_1080, suffix=" px")
        f.addRow("Inventory slot size at 1080p", self.slot)
        self.fuzzy = QCheckBox("Fuzzy match (tolerate OCR typos)"); self.fuzzy.setChecked(s.fuzzy_match)
        f.addRow("", self.fuzzy)

        section("Overlay")
        self.font = QSpinBox(minimum=8, maximum=24, value=s.label_font_px, suffix=" px")
        f.addRow("Label font size", self.font)
        self.outline = QSpinBox(minimum=1, maximum=6, value=s.outline_px, suffix=" px")
        f.addRow("Outline width", self.outline)
        f.addRow("Hotkeys", QLabel(f"{s.hotkey_toggle_overlay} overlay on/off · {s.hotkey_toggle_scan} scanning on/off · "
                                   f"{s.hotkey_show_panel} show/hide this panel · {s.hotkey_reset_baseline} new raid"))

        row = QHBoxLayout()
        apply_b = QPushButton("Apply && Save"); apply_b.clicked.connect(self.apply)
        ref_b = QPushButton("Refresh prices now"); ref_b.clicked.connect(self.refresh_data.emit)
        dbg_b = QPushButton("Save OCR debug snapshot"); dbg_b.clicked.connect(self.debug_snapshot.emit)
        dbg_b.setToolTip("On the next scan, saves the screenshot + everything OCR read to the debug folder")
        row.addWidget(apply_b); row.addWidget(ref_b); row.addWidget(dbg_b); row.addStretch()
        f.addRow(row)
        f.addRow(QLabel(f"Settings file: {store.path}"))

    def _area_text(self):
        x0, y0, x1, y1 = self.store.settings.loot_area
        return f"x {x0:.0%}-{x1:.0%}, y {y0:.0%}-{y1:.0%} of screen"

    def pick_area(self, which="loot_area"):
        from .areapicker import AreaPicker
        what = ("the CONTAINER / BODY you're looting" if which == "loot_area"
                else "YOUR equipment slots on the left (earpiece ... sheath)")
        self._picker = AreaPicker(getattr(self.store.settings, which), what)

        def done(area):
            setattr(self.store.settings, which, area)
            self.store.save()
            self.area_lbl.setText(self._area_text())
        self._picker.picked.connect(done)
        self._picker.show()
        self._picker.activateWindow()

    def apply(self):
        s = self.store.settings
        reload = (s.market != self.market.currentData() or s.no_flea != self.no_flea.isChecked() or s.flea_price_source != self.flea_src.currentText()
                  or s.flea_fee_pct != self.fee.value())
        s.market = self.market.currentData()
        s.no_flea = self.no_flea.isChecked()
        s.new_items_only = self.new_only.isChecked()
        s.hide_my_gear = self.hide_gear.isChecked()
        s.vendor_only = self.vendor.isChecked()
        s.show_in_stash = self.in_stash.isChecked()
        s.show_loot_area = self.show_loot.isChecked()
        s.show_tooltips = self.tips.isChecked()
        s.flea_price_source = self.flea_src.currentText()
        s.flea_fee_pct = self.fee.value()
        s.green_threshold = self.thresh.value()
        s.threshold_per_slot = self.per_slot.isChecked()
        s.show_untagged = self.untagged.isChecked()
        s.scan_enabled = self.scan.isChecked()
        s.only_when_tarkov_focused = self.focus.isChecked()
        s.scan_interval_ms = self.interval.value()
        s.monitor = self.monitor.value()
        s.ocr_backend = self.ocr.currentText()
        s.ocr_upscale = self.upscale.value()
        s.slot_px_at_1080 = self.slot.value()
        s.fuzzy_match = self.fuzzy.isChecked()
        s.label_font_px = self.font.value()
        s.outline_px = self.outline.value()
        self.store.save()
        self.applied.emit(reload)

    def sync_from_settings(self):
        s = self.store.settings
        self.scan.setChecked(s.scan_enabled)


class Panel(QMainWindow):
    def __init__(self, store, data):
        super().__init__()
        self.store, self.data = store, data
        self.setWindowTitle("Tarkov Loot Overlay")
        self.resize(1150, 760)
        tabs = QTabWidget()
        items = sorted(data.items.values(), key=lambda i: i.name)
        self.items_tab = ItemsTab(store, [i for i in items if not i.is_ammo])
        self.ammo_tab = AmmoTab(store, [i for i in items if i.is_ammo])
        self.settings_tab = SettingsTab(store)
        self.needed_tab = NeededTab(store, data)
        tabs.addTab(self.items_tab, "Items")
        tabs.addTab(self.needed_tab, "Needed (purple)")
        tabs.addTab(self.ammo_tab, "Ammo")
        # keep the Needed list and the Items table colors in step
        self.items_tab.needed_changed.connect(self.needed_tab.refresh)
        self.needed_tab.changed.connect(self.items_tab.model.refresh)
        tabs.addTab(self.settings_tab, "Settings")
        self.status = QLabel()
        self.data_status = QLabel()
        w = QWidget(); lay = QVBoxLayout(w)
        lay.addWidget(tabs)
        from .updater import installed_sha
        ver = QLabel(f"version {installed_sha()[:7] or 'dev'}")
        ver.setStyleSheet("color: #888;")
        bar = QHBoxLayout(); bar.addWidget(self.data_status); bar.addStretch(); bar.addWidget(self.status)
        bar.addWidget(ver)
        lay.addLayout(bar)
        self.setCentralWidget(w)

    def reload_tables(self):
        items = sorted(self.data.items.values(), key=lambda i: i.name)
        self.items_tab.model.set_items([i for i in items if not i.is_ammo])
        self.ammo_tab.model.set_items([i for i in items if i.is_ammo])
        self.ammo_tab.fill_calibers()
        self.needed_tab.refresh()
        self.needed_tab.do_search(self.needed_tab.search.text())

    def refresh_colors(self):
        self.needed_tab.refresh()
        self.items_tab.model.refresh()
        self.ammo_tab.model.refresh()
