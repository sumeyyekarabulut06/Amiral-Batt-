import tkinter as tk
from tkinter import messagebox
import random

from placement import (
    SIZE,
    SHIPS,
    SHIP_COLORS,
    WATER,
    BG,
    random_fleet,
    occupied_cells,
    ship_index_at,
    is_sunk,
    build_grid,
    cell_name,
    PlacementPanel,
    OutputLog
)


def open_game(parent):
    window = tk.Toplevel(parent)
    window.title("Amiral Battı")
    window.geometry("1150x880")
    window.configure(bg=BG)

    # Bilgisayarın gemileri rastgele yerleşir.
    # Oyuncunun gemilerini yerleşim paneli (panel.fleet) tutar.
    computer_fleet = random_fleet()
    computer_cells = occupied_cells(computer_fleet)
    player_cells = set()

    player_hits = set()      # oyuncunun bilgisayara attığı kareler
    computer_hits = set()    # bilgisayarın oyuncuya attığı kareler
    computer_targets = []    # isabet sonrası denenecek komşu kareler

    enemy_buttons = {}
    player_buttons = {}

    radar_count = 3
    torpedo_count = 2

    game_over = False
    phase = "setup"          # "setup" -> yerleşim, "play" -> oyun
    mode = "normal"
    player_turn = True

    # Başlık
    title = tk.Label(
        window,
        text="AMİRAL BATTI",
        font=("Arial", 24, "bold"),
        bg=BG,
        fg="white"
    )
    title.pack(pady=8)

    status = tk.Label(
        window,
        text="Gemilerini yerleştir, sonra 'Oyunu Başlat'a bas.",
        font=("Arial", 12),
        bg=BG,
        fg="white"
    )
    status.pack(pady=6)

    setup_row = tk.Frame(window, bg=BG)
    setup_row.pack(pady=4)

    abilities = tk.Frame(window, bg=BG)
    abilities.pack(pady=6)

    boards = tk.Frame(window, bg=BG)
    boards.pack(pady=8)

    log = OutputLog(window)
    log.pack(fill="x", padx=20, pady=6)

    radar_button = None
    torpedo_button = None
    start_button = None
    panel = None

    # -------------------------------------------------
    # EKRANI GÜNCELLEME
    # -------------------------------------------------

    def refresh_own():
        for (r, c), label in player_buttons.items():
            index = ship_index_at(panel.fleet, (r, c))

            if (r, c) in computer_hits:
                if index is not None:
                    label.config(text="X", bg="#E74C3C", fg="white")
                else:
                    label.config(text="O", bg="#D5D8DC", fg="#102A43")

            elif index is not None:
                label.config(text="G", bg=SHIP_COLORS[index], fg="white")

            else:
                label.config(text=" ", bg=WATER, fg="#102A43")

    def update_start_button():
        start_button.config(
            state=(
                "normal"
                if phase == "setup" and panel.complete()
                else "disabled"
            )
        )

    def on_panel_change():
        refresh_own()
        update_start_button()

    def update_ability_buttons():
        can_use = phase == "play" and player_turn and not game_over

        radar_button.config(
            text=f"RADAR ({radar_count})",
            state="normal" if can_use and radar_count > 0 else "disabled"
        )

        torpedo_button.config(
            text=f"TORPİDO ({torpedo_count})",
            state="normal" if can_use and torpedo_count > 0 else "disabled"
        )

    # -------------------------------------------------
    # TAHTALAR
    # -------------------------------------------------

    def create_grid(parent_frame, heading, is_enemy):
        frame = tk.Frame(parent_frame, bg=BG)
        frame.pack(side="left", padx=20)

        tk.Label(
            frame,
            text=heading,
            font=("Arial", 14, "bold"),
            bg=BG,
            fg="white"
        ).pack(pady=8)

        def make_cell(grid, r, c):
            if is_enemy:
                button = tk.Button(
                    grid,
                    text=" ",
                    width=3,
                    height=1,
                    bg="#5DADE2",
                    command=lambda row=r, col=c: enemy_click(row, col)
                )
                enemy_buttons[(r, c)] = button

            else:
                button = tk.Button(
                    grid,
                    text=" ",
                    width=3,
                    height=1,
                    bg=WATER,
                    fg="white",
                    font=("Arial", 9, "bold"),
                    command=lambda row=r, col=c: own_click(row, col)
                )
                player_buttons[(r, c)] = button

            return button

        build_grid(frame, make_cell)

    # Kendi tahtana tıklama: sadece yerleşim aşamasında işe yarar
    def own_click(row, col):
        if phase == "setup":
            panel.click_cell(row, col)

    # -------------------------------------------------
    # OYUNU BAŞLAT
    # -------------------------------------------------

    def start_game():
        nonlocal phase, player_cells

        if phase != "setup" or not panel.complete():
            return

        panel.lock()
        phase = "play"
        player_cells = occupied_cells(panel.fleet)

        start_button.config(state="disabled")
        status.config(text="Oyun başladı! Sıra sende. Rakip tahtasında bir kare seç.")
        log.add("Gemilerin yerleştirildi. Oyun başladı, sıra sende!")
        update_ability_buttons()

    # -------------------------------------------------
    # OYUN MODU
    # -------------------------------------------------

    def set_mode(new_mode):
        nonlocal mode
        mode = new_mode

    # -------------------------------------------------
    # OYUN BİTTİ Mİ
    # -------------------------------------------------

    def check_victory():
        nonlocal game_over

        computer_sunk = all(cell in player_hits for cell in computer_cells)
        player_sunk = all(cell in computer_hits for cell in player_cells)

        if computer_sunk:
            game_over = True
            log.add("Oyun bitti: Tebrikler, bilgisayarın bütün gemilerini batırdın!")
            messagebox.showinfo(
                "Oyun Bitti",
                "Tebrikler! Bütün bilgisayar gemilerini batırdın!"
            )

        elif player_sunk:
            game_over = True
            log.add("Oyun bitti: Bilgisayar bütün gemilerini batırdı.")
            messagebox.showinfo(
                "Oyun Bitti",
                "Bilgisayar bütün gemilerini batırdı!"
            )

        update_ability_buttons()
        return game_over

    # -------------------------------------------------
    # OYUNCUNUN SALDIRISI
    # -------------------------------------------------

    def make_player_attack(row, col, announce=True):
        if (row, col) in player_hits:
            status.config(text="Bu kareye daha önce saldırdın!")
            return False

        player_hits.add((row, col))

        if announce:
            log.add(f"Bombanın gittiği yer: {cell_name(row, col)}")

        if (row, col) in computer_cells:
            enemy_buttons[(row, col)].config(text="X", bg="#E74C3C")

            index = ship_index_at(computer_fleet, (row, col))

            if is_sunk(computer_fleet, index, player_hits):
                status.config(text="GEMİ BATTI! Çok iyi atış!")

                if announce:
                    log.add("Gemi battı! Çok iyi atış!")

            else:
                status.config(text="İSABET! Gemiyi vurdun.")

                if announce:
                    log.add("Güzel atış, düşman gemisini vurdun!")

        else:
            enemy_buttons[(row, col)].config(text="O", bg="#D5D8DC")
            status.config(text="Iska!")

            if announce:
                log.add("Iska! Bomba denize düştü.")

        return True

    def end_turn():
        nonlocal player_turn

        player_turn = False
        set_mode("normal")
        update_ability_buttons()

        window.after(700, computer_turn)

    def enemy_click(row, col):
        if phase != "play":
            status.config(
                text="Önce gemilerini yerleştirip 'Oyunu Başlat'a bas."
            )
            return

        if game_over or not player_turn:
            return

        if mode == "radar":
            radar_scan(row, col)
            return

        if mode == "torpedo":
            torpedo_scan(row, col)
            return

        if make_player_attack(row, col):
            if check_victory():
                return

            end_turn()

    # -------------------------------------------------
    # RADAR (4x4 alan, sıra harcamaz)
    # -------------------------------------------------

    def radar_scan(row, col):
        nonlocal radar_count

        # Tıklanan kare 4x4 alanın sol üst köşesi; kenarda alan içeri kayar
        start_row = min(row, SIZE - 4)
        start_col = min(col, SIZE - 4)

        cells = [
            (r, c)
            for r in range(start_row, start_row + 4)
            for c in range(start_col, start_col + 4)
        ]

        ship_count = sum(cell in computer_cells for cell in cells)

        radar_count -= 1
        set_mode("normal")

        log.add(
            f"Radar {cell_name(start_row, start_col)} karesinden başlayan "
            f"4x4 alanı taradı: {ship_count} gemi karesi tespit edildi."
        )

        messagebox.showinfo(
            "Radar Sonucu",
            f"4x4 alanda {ship_count} gemi karesi tespit edildi."
        )

        status.config(text="Radar tamamlandı. Sıra sende.")
        update_ability_buttons()

    # -------------------------------------------------
    # TORPİDO (3x3 alan, sırayı bitirir)
    # -------------------------------------------------

    def torpedo_scan(row, col):
        nonlocal torpedo_count

        # Tıklanan kare merkez olsun, kenarlarda alan içeri kaydırılır
        start_row = min(max(row - 1, 0), SIZE - 3)
        start_col = min(max(col - 1, 0), SIZE - 3)

        cells = [
            (r, c)
            for r in range(start_row, start_row + 3)
            for c in range(start_col, start_col + 3)
            if (r, c) not in player_hits
        ]

        if not cells:
            status.config(
                text="Bu alandaki tüm kareler zaten vurulmuş. Başka alan seç."
            )
            set_mode("normal")
            return

        torpedo_count -= 1
        set_mode("normal")

        sunk_before = {
            i for i in range(len(SHIPS))
            if is_sunk(computer_fleet, i, player_hits)
        }

        hit_count = sum(cell in computer_cells for cell in cells)

        for r, c in cells:
            make_player_attack(r, c, False)

        sunk_after = {
            i for i in range(len(SHIPS))
            if is_sunk(computer_fleet, i, player_hits)
        }

        message = f"Torpido: {len(cells)} kareye atıldı, {hit_count} isabet!"

        if len(sunk_after) > len(sunk_before):
            message += f" {len(sunk_after) - len(sunk_before)} gemi battı!"

        status.config(text=message)

        log.add(
            f"Torpido {cell_name(start_row + 1, start_col + 1)} merkezli "
            f"3x3 alana atıldı. {message.split(': ', 1)[1]}"
        )

        if check_victory():
            return

        update_ability_buttons()
        end_turn()

    def select_radar():
        if phase != "play" or not player_turn or radar_count <= 0 or game_over:
            return

        set_mode("radar")

        status.config(
            text="Radar: 4x4 alanın sol üst köşesini seç (kenarlarda alan içeri kayar)."
        )

    def select_torpedo():
        if phase != "play" or not player_turn or torpedo_count <= 0 or game_over:
            return

        set_mode("torpedo")

        status.config(
            text="Torpido: 3x3 alanın merkezini seç. 9 kareye birden atış yapılır."
        )

    # -------------------------------------------------
    # BİLGİSAYARIN SIRASI
    # -------------------------------------------------

    def computer_turn():
        nonlocal player_turn

        if game_over or not window.winfo_exists():
            return

        # Önce isabet sonrası biriken komşu karelere bak, yoksa rastgele seç
        cell = None

        while computer_targets:
            candidate = computer_targets.pop()

            if candidate not in computer_hits:
                cell = candidate
                break

        if cell is None:
            available = [
                (r, c)
                for r in range(SIZE)
                for c in range(SIZE)
                if (r, c) not in computer_hits
            ]

            if not available:
                return

            cell = random.choice(available)

        row, col = cell
        computer_hits.add((row, col))

        log.add(f"Bilgisayar {cell_name(row, col)} karesine saldırdı.")

        if (row, col) in player_cells:
            for nr, nc in [
                (row - 1, col),
                (row + 1, col),
                (row, col - 1),
                (row, col + 1)
            ]:
                if (
                    0 <= nr < SIZE
                    and 0 <= nc < SIZE
                    and (nr, nc) not in computer_hits
                ):
                    computer_targets.append((nr, nc))

            index = ship_index_at(panel.fleet, (row, col))

            if is_sunk(panel.fleet, index, computer_hits):
                status.config(text="Bilgisayar bir gemini batırdı!")
                log.add("Bilgisayar bir gemini batırdı!")
            else:
                status.config(text="Bilgisayar gemine isabet ettirdi!")
                log.add("Bilgisayar gemine isabet ettirdi!")

        else:
            status.config(text="Bilgisayar ıskaladı. Sıra sende!")
            log.add("Bilgisayar ıskaladı.")

        refresh_own()

        if check_victory():
            return

        player_turn = True
        update_ability_buttons()
        log.add("Sıra sende!")

    # -------------------------------------------------
    # EKRANI KUR
    # -------------------------------------------------

    panel = PlacementPanel(setup_row, on_panel_change)
    panel.pack(side="left", padx=10)

    start_button = tk.Button(
        setup_row,
        text="Oyunu Başlat",
        font=("Arial", 12, "bold"),
        bg="#27AE60",
        fg="white",
        command=start_game
    )
    start_button.pack(side="left", padx=10)

    create_grid(boards, "SENİN TAHTAN", False)
    create_grid(boards, "BİLGİSAYARIN TAHTASI", True)

    radar_button = tk.Button(
        abilities,
        text="RADAR (3)",
        font=("Arial", 12, "bold"),
        bg="#F4D03F",
        command=select_radar
    )
    radar_button.pack(side="left", padx=10)

    torpedo_button = tk.Button(
        abilities,
        text="TORPİDO (2)",
        font=("Arial", 12, "bold"),
        bg="#E67E22",
        command=select_torpedo
    )
    torpedo_button.pack(side="left", padx=10)

    on_panel_change()
    update_ability_buttons()

    log.add("Oyun açıldı. Gemilerin otomatik yerleştirildi, istersen manuel yerleştirebilirsin.")

    tk.Button(
        window,
        text="Ana Menüye Dön",
        font=("Arial", 12, "bold"),
        command=window.destroy
    ).pack(pady=12)