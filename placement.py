import random
from datetime import datetime
import tkinter as tk

SIZE = 10
SHIPS = [4, 3, 3, 2, 2]
ROW_LETTERS = "ABCDEFGHIJ"


def cell_name(row, col):
    """Kare adı: önce sütun numarası, sonra satır harfi (örn. 1F)."""
    return f"{col + 1}{ROW_LETTERS[row]}"

BG = "#102A43"
WATER = "#D6EAF8"

# Her geminin kendi rengi var (SHIPS listesindeki sırayla)
SHIP_COLORS = ["#1B4F72", "#117A65", "#6C3483", "#9A6B0A", "#566573"]


# -------------------------------------------------
# FİLO (GEMİ LİSTESİ) YARDIMCILARI
# fleet = [[(r, c), ...], ...]  -> her gemi bir hücre listesi
# fleet[i] gemisinin boyu SHIPS[i]'dir. Yerleşmemiş gemi None'dır.
# -------------------------------------------------

def ship_cells(row, col, size, horizontal):
    if horizontal:
        return [(row, col + i) for i in range(size)]

    return [(row + i, col) for i in range(size)]


def in_bounds(cells):
    return all(0 <= r < SIZE and 0 <= c < SIZE for r, c in cells)


def occupied_cells(fleet):
    return {cell for ship in fleet if ship for cell in ship}


def ship_index_at(fleet, cell):
    for index, ship in enumerate(fleet):
        if ship and cell in ship:
            return index

    return None


def is_sunk(fleet, index, hits):
    return all(cell in hits for cell in fleet[index])


def random_fleet():
    fleet = []
    used = set()

    for size in SHIPS:
        while True:
            horizontal = random.choice([True, False])
            row = random.randrange(SIZE)
            col = random.randrange(SIZE)
            cells = ship_cells(row, col, size, horizontal)

            if not in_bounds(cells):
                continue

            if any(cell in used for cell in cells):
                continue

            fleet.append(cells)
            used.update(cells)
            break

    return fleet


def normalize_fleet(raw):
    """
    Dışarıdan (network) gelen filoyu doğrular.
    Geçerliyse [[(r, c), ...], ...] döndürür, değilse None.
    """
    try:
        if len(raw) != len(SHIPS):
            return None

        fleet = []
        used = set()

        for size, ship in zip(SHIPS, raw):
            cells = [(int(r), int(c)) for r, c in ship]

            if len(cells) != size or not in_bounds(cells):
                return None

            rows = {r for r, _ in cells}
            cols = {c for _, c in cells}

            if len(rows) == 1:
                line = sorted(c for _, c in cells)
            elif len(cols) == 1:
                line = sorted(r for r, _ in cells)
            else:
                return None

            if line != list(range(line[0], line[0] + size)):
                return None

            if any(cell in used for cell in cells):
                return None

            used.update(cells)
            fleet.append(sorted(cells))

        return fleet

    except Exception:
        return None


# -------------------------------------------------
# KOORDİNATLI TAHTA (A-J satırlar, 1-10 sütunlar)
# -------------------------------------------------

def build_grid(parent, make_cell):
    """
    make_cell(grid_frame, row, col) bir widget döndürmeli.
    Tahtanın üstüne 1-10, soluna A-J etiketleri eklenir.
    """
    grid = tk.Frame(parent)
    grid.pack()

    tk.Label(grid, text=" ", width=2).grid(row=0, column=0)

    for c in range(SIZE):
        tk.Label(
            grid,
            text=str(c + 1),
            width=3,
            font=("Arial", 9, "bold")
        ).grid(row=0, column=c + 1)

    for r in range(SIZE):
        tk.Label(
            grid,
            text=ROW_LETTERS[r],
            width=2,
            font=("Arial", 9, "bold")
        ).grid(row=r + 1, column=0)

        for c in range(SIZE):
            make_cell(grid, r, c).grid(
                row=r + 1,
                column=c + 1,
                padx=1,
                pady=1
            )

    return grid


# -------------------------------------------------
# GEMİ YERLEŞİM PANELİ
# Manuel / Otomatik yerleşim, Temizle, Yeni yerleşim
# -------------------------------------------------

class PlacementPanel:
    def __init__(self, parent, on_change):
        self.on_change = on_change
        self.fleet = random_fleet()   # varsayılan: otomatik yerleşim
        self.manual = False
        self.horizontal = True
        self.locked = False
        self.message = ""

        self.frame = tk.Frame(parent, bg=BG)

        row = tk.Frame(self.frame, bg=BG)
        row.pack()

        tk.Label(
            row,
            text="GEMİ YERLEŞİMİ:",
            font=("Arial", 11, "bold"),
            bg=BG,
            fg="white"
        ).pack(side="left", padx=6)

        style = {
            "font": ("Arial", 10, "bold"),
            "bg": "#247BA0",
            "fg": "white"
        }

        self.auto_button = tk.Button(
            row, text="Otomatik Yerleşim",
            command=self.use_auto, **style
        )
        self.manual_button = tk.Button(
            row, text="Manuel Yerleşim",
            command=self.use_manual, **style
        )
        self.clear_button = tk.Button(
            row, text="Yerleşimi Temizle",
            command=self.clear, **style
        )
        self.new_button = tk.Button(
            row, text="Yeni Yerleşim",
            command=self.new_random, **style
        )
        self.direction_button = tk.Button(
            row, text="Yön: Yatay",
            command=self.toggle_direction, **style
        )

        for button in (
            self.auto_button,
            self.manual_button,
            self.clear_button,
            self.new_button,
            self.direction_button
        ):
            button.pack(side="left", padx=4)

        self.info = tk.Label(
            self.frame,
            text="",
            font=("Arial", 10),
            bg=BG,
            fg="#F7DC6F"
        )
        self.info.pack(pady=4)

        self._refresh_widgets()

    def pack(self, **kwargs):
        self.frame.pack(**kwargs)

    # ---------- durum ----------

    def complete(self):
        return all(ship is not None for ship in self.fleet)

    def _next_index(self):
        for index, ship in enumerate(self.fleet):
            if ship is None:
                return index

        return None

    def lock(self):
        self.locked = True
        self._refresh_widgets()

    def _refresh_widgets(self):
        state = "disabled" if self.locked else "normal"

        for button in (
            self.auto_button,
            self.manual_button,
            self.clear_button,
            self.new_button
        ):
            button.config(state=state)

        self.auto_button.config(
            relief="raised" if self.manual else "sunken"
        )
        self.manual_button.config(
            relief="sunken" if self.manual else "raised"
        )

        self.direction_button.config(
            text="Yön: Yatay" if self.horizontal else "Yön: Dikey",
            state=(
                "normal"
                if self.manual and not self.locked
                else "disabled"
            )
        )

        if self.locked:
            text = "Gemiler yerleştirildi."

        elif self.message:
            text = self.message

        elif self.manual:
            index = self._next_index()

            if index is None:
                text = "Tüm gemiler yerleşti."
            else:
                text = (
                    f"Sıradaki gemi: {SHIPS[index]} kareli. "
                    "Tahtandan başlangıç karesini seç "
                    "(yerleşmiş gemiye tıklarsan kaldırılır)."
                )

        else:
            text = (
                "Otomatik yerleşim yapıldı. "
                "Beğenmezsen 'Yeni Yerleşim'e bas."
            )

        self.info.config(text=text)

    def _update(self):
        self._refresh_widgets()
        self.on_change()

    # ---------- butonlar ----------

    def use_auto(self):
        if self.locked:
            return

        self.message = ""
        self.manual = False
        self.fleet = random_fleet()
        self._update()

    def new_random(self):
        self.use_auto()

    def use_manual(self):
        if self.locked:
            return

        self.message = ""
        self.manual = True
        self.fleet = [None] * len(SHIPS)
        self._update()

    def clear(self):
        self.use_manual()

    def toggle_direction(self):
        if self.locked or not self.manual:
            return

        self.message = ""
        self.horizontal = not self.horizontal
        self._update()

    # ---------- tahtaya tıklama ----------

    def click_cell(self, row, col):
        if self.locked:
            return

        if not self.manual:
            self.message = (
                "Elle yerleştirmek için 'Manuel Yerleşim'e bas."
            )
            self._update()
            return

        self.message = ""
        cell = (row, col)

        # Yerleşmiş gemiye tıklanırsa kaldır
        index = ship_index_at(self.fleet, cell)

        if index is not None:
            self.fleet[index] = None
            self._update()
            return

        index = self._next_index()

        if index is None:
            self._update()
            return

        cells = ship_cells(row, col, SHIPS[index], self.horizontal)

        if not in_bounds(cells):
            self.message = "Gemi tahtaya sığmıyor. Başka kare veya yön seç."
            self._update()
            return

        if any(c in occupied_cells(self.fleet) for c in cells):
            self.message = "Burada başka bir gemi var. Başka kare seç."
            self._update()
            return

        self.fleet[index] = cells
        self._update()


# -------------------------------------------------
# OUTPUT GÜNLÜĞÜ (zaman damgalı olay listesi)
# -------------------------------------------------

class OutputLog:
    def __init__(self, parent, height=7):
        self.lines = []
        self.frame = tk.Frame(parent, bg=BG)

        tk.Label(
            self.frame,
            text="Output:",
            font=("Arial", 10, "bold"),
            bg=BG,
            fg="white"
        ).pack(anchor="w")

        box = tk.Frame(self.frame)
        box.pack(fill="x")

        self.text = tk.Text(
            box,
            height=height,
            width=120,
            font=("Consolas", 9),
            bg="white",
            fg="#102A43",
            wrap="word",
            state="disabled"
        )

        scroll = tk.Scrollbar(box, command=self.text.yview)
        self.text.config(yscrollcommand=scroll.set)

        self.text.pack(side="left", fill="x", expand=True)
        scroll.pack(side="right", fill="y")

    def pack(self, **kwargs):
        self.frame.pack(**kwargs)

    def add(self, message):
        stamp = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
        line = f"{stamp} - {message}"
        self.lines.append(line)

        self.text.config(state="normal")
        self.text.insert("end", line + "\n")
        self.text.see("end")
        self.text.config(state="disabled")
