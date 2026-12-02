import tkinter as tk
from tkinter import messagebox
import socket
import threading
import json
import queue

from placement import (
    SIZE,
    SHIPS,
    SHIP_COLORS,
    WATER,
    BG,
    ship_index_at,
    normalize_fleet,
    build_grid,
    cell_name,
    PlacementPanel,
    OutputLog
)

PORT = 5000
RADAR_SIZE = 4


def open_network_game(parent):
    window = tk.Toplevel(parent)
    window.title("Amiral Battı - Network")
    window.geometry("1150x900")
    window.configure(bg=BG)

    messages = queue.Queue()
    closing = threading.Event()
    state_lock = threading.RLock()
    send_lock = threading.Lock()

    server_socket = None
    connection = None

    player_id = None
    turn = 0
    phase = "setup"            # "setup" -> yerleşim, "play" -> oyun
    game_started = False       # sadece phase == "play" iken True
    game_over = False
    game_over_announced = False
    boards_created = False
    connection_started = False
    selected_action = "attack"
    ready_pressed = False
    last_radar_left = 3
    last_opp_radar = 3
    was_my_turn = False
    opponent_ready_logged = False

    panel = None
    ready_button = None

    # --- Sunucu (host) tarafının tuttuğu yetkili oyun durumu ---
    # (Ekrandaki phase/turn/game_over değişkenlerinden ayrıdır; ekran
    #  eski bir durum mesajını işlerken oyun mantığı etkilenmesin.)
    srv_phase = "setup"
    srv_turn = 0
    srv_over = False
    srv_winner = None
    ship_sets = [set(), set()]     # her oyuncunun gemi kareleri
    ready = [False, False]

    # shots[0]: oyuncu 0'ın yaptığı atışlar
    # shots[1]: oyuncu 1'in yaptığı atışlar
    shots = [dict(), dict()]
    ship_hits = [set(), set()]

    radar_remaining = [3, 3]
    torpedo_remaining = [2, 2]
    radar_message = ["", ""]

    # --- Her iki tarafın ekranda tuttuğu bilgiler ---
    my_shots = set()
    last_incoming = {}

    own_buttons = {}
    enemy_buttons = {}

    title = tk.Label(
        window,
        text="AMİRAL BATTI - NETWORK",
        font=("Arial", 23, "bold"),
        bg=BG,
        fg="white"
    )
    title.pack(pady=8)

    status = tk.Label(
        window,
        text="Oyun odası kur veya mevcut odaya katıl.",
        font=("Arial", 12),
        bg=BG,
        fg="white"
    )
    status.pack(pady=6)

    info_label = tk.Label(
        window,
        text="",
        font=("Arial", 11, "bold"),
        bg=BG,
        fg="#F7DC6F"
    )
    info_label.pack(pady=4)

    # Alt kısım: Ana Menü butonu en altta, onun üstünde Output günlüğü
    tk.Button(
        window,
        text="Ana Menüye Dön",
        font=("Arial", 11, "bold"),
        command=lambda: close_window()
    ).pack(side="bottom", pady=10)

    log = OutputLog(window)
    log.pack(side="bottom", fill="x", padx=20, pady=6)

    connection_frame = tk.Frame(window, bg=BG)
    connection_frame.pack(pady=10)

    ip_entry = tk.Entry(
        connection_frame,
        font=("Arial", 12),
        width=20
    )
    ip_entry.insert(0, "127.0.0.1")
    ip_entry.pack(pady=5)

    setup_frame = tk.Frame(window, bg=BG)
    action_frame = tk.Frame(window, bg=BG)
    boards_frame = tk.Frame(window, bg=BG)

    server_button = None
    join_button = None
    radar_button = None
    torpedo_button = None
    normal_button = None

    # -------------------------------------------------
    # SOCKET GÖNDERME
    # -------------------------------------------------

    def send_json(sock, data):
        if sock is None:
            raise OSError("Bağlantı kurulmamış.")

        payload = (json.dumps(data) + "\n").encode("utf-8")

        with send_lock:
            sock.sendall(payload)

    # -------------------------------------------------
    # OYUN DURUMU
    # -------------------------------------------------

    def make_state(pid):
        with state_lock:
            incoming = shots[1 - pid]
            outgoing = shots[pid]

            return {
                "type": "state",
                "player_id": pid,
                "phase": srv_phase,
                "you_ready": ready[pid],
                "opponent_ready": ready[1 - pid],
                "opponent_radar_remaining": radar_remaining[1 - pid],

                "incoming_shots": [
                    [r, c, result]
                    for (r, c), result in incoming.items()
                ],

                "outgoing_shots": [
                    [r, c, result]
                    for (r, c), result in outgoing.items()
                ],

                "turn": srv_turn,
                "game_over": srv_over,
                "winner": srv_winner,

                "radar_remaining": radar_remaining[pid],
                "torpedo_remaining": torpedo_remaining[pid],
                "radar_message": radar_message[pid]
            }

    def broadcast_states():
        if closing.is_set():
            return

        with state_lock:
            host_state = make_state(0)
            client_state = make_state(1)
            client_connection = connection

        messages.put(("state", host_state))

        if client_connection is not None:
            try:
                send_json(client_connection, client_state)
            except OSError as error:
                if not closing.is_set():
                    messages.put((
                        "error",
                        f"İstemciye durum gönderilemedi: {error}"
                    ))

    # -------------------------------------------------
    # HAZIR (GEMİ YERLEŞİMİ ONAYI)
    # -------------------------------------------------

    def process_ready(pid, raw_fleet):
        nonlocal srv_phase, srv_turn

        fleet = normalize_fleet(raw_fleet)

        if fleet is None:
            return

        with state_lock:
            if srv_phase != "setup" or ready[pid]:
                return

            ship_sets[pid] = {cell for ship in fleet for cell in ship}
            ready[pid] = True

            if all(ready):
                srv_phase = "play"
                srv_turn = 0

        broadcast_states()

    # -------------------------------------------------
    # NORMAL ATIŞ VE TORPİDO (3x3 alan)
    # -------------------------------------------------

    def process_attack(pid, row, col, torpedo=False):
        nonlocal srv_turn, srv_over, srv_winner

        if not (0 <= row < SIZE and 0 <= col < SIZE):
            return

        with state_lock:
            if srv_phase != "play" or srv_over or srv_turn != pid:
                return

            if torpedo:
                if torpedo_remaining[pid] <= 0:
                    return

                # Tıklanan kare merkez, kenarlarda alan içeri kayar
                sr = min(max(row - 1, 0), SIZE - 3)
                sc = min(max(col - 1, 0), SIZE - 3)

                targets = [
                    (r, c)
                    for r in range(sr, sr + 3)
                    for c in range(sc, sc + 3)
                    if (r, c) not in shots[pid]
                ]

                if not targets:
                    return

                torpedo_remaining[pid] -= 1

            else:
                if (row, col) in shots[pid]:
                    return

                targets = [(row, col)]

            target = 1 - pid
            hit_count = 0

            for r, c in targets:
                is_hit = (r, c) in ship_sets[target]
                shots[pid][(r, c)] = is_hit

                if is_hit:
                    ship_hits[target].add((r, c))
                    hit_count += 1

            if torpedo:
                radar_message[pid] = (
                    f"Torpido: {len(targets)} kareye atıldı, "
                    f"{hit_count} isabet!"
                )
            else:
                radar_message[pid] = ""

            if len(ship_hits[target]) >= sum(SHIPS):
                srv_over = True
                srv_winner = pid
            else:
                srv_turn = target

        broadcast_states()

    # -------------------------------------------------
    # RADAR
    # -------------------------------------------------

    def process_radar(pid, row, col):
        if not (0 <= row < SIZE and 0 <= col < SIZE):
            return

        with state_lock:
            if srv_phase != "play" or srv_over or srv_turn != pid:
                return

            if radar_remaining[pid] <= 0:
                return

            radar_remaining[pid] -= 1

            target = 1 - pid

            # Tıklanan kare 4x4 alanın sol üst köşesi
            start_row = min(row, SIZE - RADAR_SIZE)
            start_col = min(col, SIZE - RADAR_SIZE)

            count = 0

            for r in range(start_row, start_row + RADAR_SIZE):
                for c in range(start_col, start_col + RADAR_SIZE):
                    if (r, c) in ship_sets[target]:
                        count += 1

            radar_message[pid] = (
                f"Radar sonucu: 4x4 alanda {count} gemi hücresi bulundu."
            )

        # Radar kullanımı sıra değiştirmez.
        broadcast_states()

    # -------------------------------------------------
    # SUNUCU THREAD
    # -------------------------------------------------

    def server_thread():
        nonlocal server_socket, connection

        try:
            srv = socket.socket(
                socket.AF_INET,
                socket.SOCK_STREAM
            )

            srv.setsockopt(
                socket.SOL_SOCKET,
                socket.SO_REUSEADDR,
                1
            )

            srv.bind(("0.0.0.0", PORT))
            srv.listen(1)

            server_socket = srv

            messages.put((
                "status",
                "Oyuncu bekleniyor..."
            ))

            conn, address = srv.accept()

            if closing.is_set():
                conn.close()
                return

            conn.settimeout(0.2)

            with state_lock:
                connection = conn

            messages.put((
                "status",
                f"Diğer oyuncu bağlandı: {address[0]}"
            ))

            broadcast_states()

            buffer = b""

            while not closing.is_set():
                try:
                    data = conn.recv(4096)

                    if not data:
                        break

                    buffer += data

                    while b"\n" in buffer:
                        line, buffer = buffer.split(b"\n", 1)

                        if not line:
                            continue

                        command = json.loads(
                            line.decode("utf-8")
                        )

                        command_type = command.get("type")

                        if command_type == "ready":
                            process_ready(1, command.get("fleet"))
                            continue

                        row = int(command.get("row", -1))
                        col = int(command.get("col", -1))

                        if command_type == "attack":
                            process_attack(1, row, col)

                        elif command_type == "radar":
                            process_radar(1, row, col)

                        elif command_type == "torpedo":
                            process_attack(
                                1,
                                row,
                                col,
                                torpedo=True
                            )

                except socket.timeout:
                    continue

                except (
                    OSError,
                    ValueError,
                    KeyError,
                    json.JSONDecodeError
                ) as error:
                    if not closing.is_set():
                        messages.put((
                            "error",
                            f"Gelen veri okunamadı: {error}"
                        ))
                    break

            if not closing.is_set() and not game_over:
                messages.put((
                    "error",
                    "Diğer oyuncunun bağlantısı kesildi."
                ))

        except OSError as error:
            if not closing.is_set():
                messages.put(("error", str(error)))

    # -------------------------------------------------
    # İSTEMCİ THREAD
    # -------------------------------------------------

    def client_thread(server_ip):
        nonlocal connection

        sock = None

        try:
            sock = socket.socket(
                socket.AF_INET,
                socket.SOCK_STREAM
            )

            sock.settimeout(8)
            sock.connect((server_ip, PORT))
            sock.settimeout(0.2)

            with state_lock:
                connection = sock

            messages.put((
                "status",
                "Sunucuya bağlanıldı!"
            ))

            buffer = b""

            while not closing.is_set():
                try:
                    data = sock.recv(4096)

                    if not data:
                        break

                    buffer += data

                    while b"\n" in buffer:
                        line, buffer = buffer.split(b"\n", 1)

                        if line:
                            received = json.loads(
                                line.decode("utf-8")
                            )

                            messages.put((
                                "state",
                                received
                            ))

                except socket.timeout:
                    continue

                except (
                    OSError,
                    ValueError,
                    json.JSONDecodeError
                ) as error:
                    if not closing.is_set():
                        messages.put((
                            "error",
                            f"Sunucudan veri alınamadı: {error}"
                        ))
                    break

            if not closing.is_set() and not game_over:
                messages.put((
                    "error",
                    "Sunucu bağlantısı kesildi."
                ))

        except OSError as error:
            if not closing.is_set():
                messages.put(("error", str(error)))

    # -------------------------------------------------
    # SUNUCU BAŞLAT
    # -------------------------------------------------

    def start_server():
        nonlocal player_id, connection_started

        if connection_started:
            return

        connection_started = True
        player_id = 0

        server_button.config(state="disabled")
        join_button.config(state="disabled")
        ip_entry.config(state="disabled")

        threading.Thread(
            target=server_thread,
            daemon=True
        ).start()

    # -------------------------------------------------
    # SUNUCUYA BAĞLAN
    # -------------------------------------------------

    def connect_server():
        nonlocal player_id, connection_started

        if connection_started:
            return

        server_ip = ip_entry.get().strip()

        if not server_ip:
            messagebox.showwarning(
                "Uyarı",
                "Sunucu IP adresini gir."
            )
            return

        connection_started = True
        player_id = 1

        server_button.config(state="disabled")
        join_button.config(state="disabled")
        ip_entry.config(state="disabled")

        threading.Thread(
            target=client_thread,
            args=(server_ip,),
            daemon=True
        ).start()

    # -------------------------------------------------
    # AKSİYON SEÇ
    # -------------------------------------------------

    def set_action(action):
        nonlocal selected_action

        if not game_started or game_over:
            return

        if player_id is None or player_id != turn:
            return

        if action == "radar" and radar_remaining[player_id] <= 0:
            return

        if action == "torpedo" and torpedo_remaining[player_id] <= 0:
            return

        selected_action = action

        if action == "attack":
            info_label.config(
                text="Normal atış: Rakip tahtasından kare seç."
            )

        elif action == "radar":
            info_label.config(
                text="Radar: 4x4 alanın sol üst köşesini seç (kenarlarda alan içeri kayar)."
            )

        elif action == "torpedo":
            info_label.config(
                text="Torpido: 3x3 alanın merkezini seç. 9 kareye birden atış yapılır."
            )

    # -------------------------------------------------
    # KENDİ TAHTAN: ÇİZİM VE YERLEŞİM
    # -------------------------------------------------

    def refresh_own():
        if panel is None:
            return

        for (r, c), button in own_buttons.items():
            index = ship_index_at(panel.fleet, (r, c))

            if (r, c) in last_incoming:
                if last_incoming[(r, c)]:
                    button.config(text="X", bg="#E74C3C", fg="white")
                else:
                    button.config(text="O", bg="#D5D8DC", fg="#102A43")

            elif index is not None:
                button.config(text="G", bg=SHIP_COLORS[index], fg="white")

            else:
                button.config(text=" ", bg=WATER, fg="#102A43")

    def update_ready_button():
        if ready_button is None or panel is None:
            return

        ready_button.config(
            state=(
                "normal"
                if phase == "setup"
                and not ready_pressed
                and panel.complete()
                else "disabled"
            )
        )

    def on_panel_change():
        refresh_own()
        update_ready_button()

    def own_click(row, col):
        if phase == "setup" and not ready_pressed:
            panel.click_cell(row, col)

    def press_ready():
        nonlocal ready_pressed

        if ready_pressed or phase != "setup" or not panel.complete():
            return

        ready_pressed = True
        panel.lock()
        ready_button.config(state="disabled")

        status.config(text="Rakibin hazır olması bekleniyor...")
        log.add("Gemilerin yerleştirildi. Hazır bilgisi gönderildi.")

        if player_id == 0:
            process_ready(0, panel.fleet)
        else:
            try:
                send_json(
                    connection,
                    {
                        "type": "ready",
                        "fleet": panel.fleet
                    }
                )
            except OSError as error:
                status.config(
                    text=f"Hazır bilgisi gönderilemedi: {error}"
                )

    # -------------------------------------------------
    # TAHTALARI OLUŞTUR
    # -------------------------------------------------

    def create_boards():
        nonlocal boards_created
        nonlocal radar_button, torpedo_button, normal_button
        nonlocal panel, ready_button

        if boards_created:
            return

        boards_created = True

        connection_frame.pack_forget()
        setup_frame.pack(pady=4)
        action_frame.pack(pady=6)
        boards_frame.pack(pady=8)

        # --- Gemi yerleşim paneli + Hazır butonu ---
        panel = PlacementPanel(setup_frame, on_panel_change)
        panel.pack(side="left", padx=10)

        ready_button = tk.Button(
            setup_frame,
            text="Hazır",
            font=("Arial", 12, "bold"),
            bg="#27AE60",
            fg="white",
            state="disabled",
            command=press_ready
        )
        ready_button.pack(side="left", padx=10)

        # --- Aksiyon butonları ---
        normal_button = tk.Button(
            action_frame,
            text="Normal Atış",
            font=("Arial", 11, "bold"),
            bg="#247BA0",
            fg="white",
            command=lambda: set_action("attack")
        )
        normal_button.pack(side="left", padx=6)

        radar_button = tk.Button(
            action_frame,
            text="Radar (3)",
            font=("Arial", 11, "bold"),
            bg="#D4AC0D",
            fg="black",
            command=lambda: set_action("radar")
        )
        radar_button.pack(side="left", padx=6)

        torpedo_button = tk.Button(
            action_frame,
            text="Torpido (2)",
            font=("Arial", 11, "bold"),
            bg="#CB4335",
            fg="white",
            command=lambda: set_action("torpedo")
        )
        torpedo_button.pack(side="left", padx=6)

        for button in (normal_button, radar_button, torpedo_button):
            button.config(state="disabled")

        # --- Tahtalar ---
        own_frame = tk.Frame(boards_frame, bg=BG)
        own_frame.pack(side="left", padx=20)

        enemy_frame = tk.Frame(boards_frame, bg=BG)
        enemy_frame.pack(side="left", padx=20)

        tk.Label(
            own_frame,
            text="SENİN TAHTAN",
            font=("Arial", 14, "bold"),
            bg=BG,
            fg="white"
        ).pack(pady=8)

        tk.Label(
            enemy_frame,
            text="RAKİBİN TAHTASI",
            font=("Arial", 14, "bold"),
            bg=BG,
            fg="white"
        ).pack(pady=8)

        def make_own_cell(grid, r, c):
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
            own_buttons[(r, c)] = button
            return button

        def make_enemy_cell(grid, r, c):
            button = tk.Button(
                grid,
                text=" ",
                width=3,
                height=1,
                bg="#5DADE2",
                state="disabled",
                command=lambda row=r, col=c: attack(row, col)
            )
            enemy_buttons[(r, c)] = button
            return button

        build_grid(own_frame, make_own_cell)
        build_grid(enemy_frame, make_enemy_cell)

        on_panel_change()

    # -------------------------------------------------
    # ATIŞ GÖNDER
    # -------------------------------------------------

    def attack(row, col):
        nonlocal selected_action

        if not game_started or game_over:
            return

        if player_id is None or player_id != turn:
            return

        action = selected_action

        if action == "attack" and (row, col) in my_shots:
            status.config(text="Bu kareye daha önce atış yaptın!")
            return

        if action == "radar":
            if player_id == 0:
                process_radar(0, row, col)
            else:
                try:
                    send_json(
                        connection,
                        {
                            "type": "radar",
                            "row": row,
                            "col": col
                        }
                    )
                except OSError as error:
                    status.config(
                        text=f"Radar gönderilemedi: {error}"
                    )

        elif action == "torpedo":
            if player_id == 0:
                process_attack(
                    0,
                    row,
                    col,
                    torpedo=True
                )
            else:
                try:
                    send_json(
                        connection,
                        {
                            "type": "torpedo",
                            "row": row,
                            "col": col
                        }
                    )
                except OSError as error:
                    status.config(
                        text=f"Torpido gönderilemedi: {error}"
                    )

        else:
            if player_id == 0:
                process_attack(0, row, col)
            else:
                try:
                    send_json(
                        connection,
                        {
                            "type": "attack",
                            "row": row,
                            "col": col
                        }
                    )
                except OSError as error:
                    status.config(
                        text=f"Atış gönderilemedi: {error}"
                    )

        selected_action = "attack"

    # -------------------------------------------------
    # EKRANI GÜNCELLE
    # -------------------------------------------------

    def update_board(data):
        nonlocal game_started
        nonlocal game_over
        nonlocal player_id
        nonlocal turn
        nonlocal phase
        nonlocal game_over_announced
        nonlocal ready_pressed
        nonlocal last_radar_left, last_opp_radar
        nonlocal was_my_turn, opponent_ready_logged

        old_phase = phase

        # Gelen bilgiler yerel değişkenlere aktarılıyor.
        player_id = data["player_id"]
        turn = data["turn"]
        phase = data["phase"]

        game_started = phase == "play"
        game_over = data["game_over"]

        # Sunucu hazır olduğumuzu onayladıysa yerleşimi kilitle
        if data.get("you_ready") and not ready_pressed:
            ready_pressed = True
            panel.lock()

        update_ready_button()

        incoming_shots = {
            (item[0], item[1]): item[2]
            for item in data.get("incoming_shots", [])
        }

        outgoing_shots = {
            (item[0], item[1]): item[2]
            for item in data.get("outgoing_shots", [])
        }

        # --- Output günlüğü: önceki duruma göre yeni olaylar ---
        if old_phase == "setup" and phase == "play":
            log.add("İki oyuncu da hazır. Oyun başladı!")

        if (
            phase == "setup"
            and data.get("opponent_ready")
            and not opponent_ready_logged
        ):
            opponent_ready_logged = True
            log.add("Rakip hazır.")

        new_out = {
            cell: result
            for cell, result in outgoing_shots.items()
            if cell not in my_shots
        }

        new_in = {
            cell: result
            for cell, result in incoming_shots.items()
            if cell not in last_incoming
        }

        if len(new_out) == 1:
            (cell, result), = new_out.items()
            log.add(f"Bombanın gittiği yer: {cell_name(*cell)}")
            log.add(
                "Güzel atış, rakibin gemisini vurdun!"
                if result
                else "Iska! Bomba denize düştü."
            )

        elif len(new_out) > 1:
            log.add(
                f"Torpido: {len(new_out)} kareye atış yaptın, "
                f"{sum(new_out.values())} isabet!"
            )

        if len(new_in) == 1:
            (cell, result), = new_in.items()
            log.add(f"Rakibin saldırısı: {cell_name(*cell)}")
            log.add(
                "Rakip geminizi vurdu!"
                if result
                else "Rakip ıskaladı."
            )

        elif len(new_in) > 1:
            log.add(
                f"Rakip torpido kullandı: {len(new_in)} kareye atış, "
                f"{sum(new_in.values())} isabet!"
            )

        my_shots.clear()
        my_shots.update(outgoing_shots.keys())

        last_incoming.clear()
        last_incoming.update(incoming_shots)

        radar_left = data["radar_remaining"]
        torpedo_left = data["torpedo_remaining"]

        is_my_turn = game_started and turn == player_id and not game_over

        if radar_left < last_radar_left and data.get("radar_message"):
            log.add(data["radar_message"])

        last_radar_left = radar_left

        opponent_radar = data.get("opponent_radar_remaining", 3)

        if opponent_radar < last_opp_radar:
            log.add("Rakip radar kullandı.")

        last_opp_radar = opponent_radar

        if is_my_turn and not was_my_turn:
            log.add("Sıra sende!")

        was_my_turn = is_my_turn

        radar_button.config(
            text=f"Radar ({radar_left})",
            state=(
                "normal"
                if is_my_turn and radar_left > 0
                else "disabled"
            )
        )

        torpedo_button.config(
            text=f"Torpido ({torpedo_left})",
            state=(
                "normal"
                if is_my_turn and torpedo_left > 0
                else "disabled"
            )
        )

        normal_button.config(
            state="normal" if is_my_turn else "disabled"
        )

        refresh_own()

        for r in range(SIZE):
            for c in range(SIZE):
                cell = (r, c)

                if cell in outgoing_shots:
                    if outgoing_shots[cell]:
                        enemy_buttons[cell].config(
                            text="X",
                            bg="#E74C3C",
                            state="normal" if is_my_turn else "disabled"
                        )
                    else:
                        enemy_buttons[cell].config(
                            text="O",
                            bg="#D5D8DC",
                            state="normal" if is_my_turn else "disabled"
                        )

                else:
                    enemy_buttons[cell].config(
                        text=" ",
                        bg="#5DADE2",
                        state=(
                            "normal"
                            if is_my_turn
                            else "disabled"
                        )
                    )

        radar_result = data.get("radar_message", "")

        if phase == "setup":
            info_label.config(
                text="Gemilerini yerleştir (Manuel veya Otomatik), sonra Hazır'a bas."
            )

        elif radar_result:
            info_label.config(text=radar_result)

        elif not game_over:
            info_label.config(
                text="Normal Atış, Radar veya Torpido seçebilirsin."
            )

        if phase == "setup":
            if ready_pressed:
                status.config(
                    text="Rakibin hazır olması bekleniyor..."
                )
            elif data.get("opponent_ready"):
                status.config(
                    text="Rakip hazır! Gemilerini yerleştirip Hazır'a bas."
                )
            else:
                status.config(
                    text="Gemilerini yerleştir ve Hazır'a bas."
                )

        elif game_over:
            if not game_over_announced:
                game_over_announced = True

                if data["winner"] == player_id:
                    log.add("Oyun bitti: Kazandın!")
                    status.config(
                        text="TEBRİKLER! KAZANDIN!"
                    )

                    messagebox.showinfo(
                        "Oyun Bitti",
                        "Tebrikler! Bütün rakip gemilerini batırdın!"
                    )

                else:
                    log.add("Oyun bitti: Rakibin kazandı.")
                    status.config(
                        text="Oyunu rakibin kazandı."
                    )

                    messagebox.showinfo(
                        "Oyun Bitti",
                        "Rakibin bütün gemilerini batırdı."
                    )

        elif is_my_turn:
            status.config(
                text="Sıra sende! Rakip tahtasından kare seç."
            )

        else:
            status.config(
                text="Rakibin hamlesi bekleniyor..."
            )

    # -------------------------------------------------
    # MESAJ KUYRUĞU
    # -------------------------------------------------

    def check_messages():
        if closing.is_set():
            return

        try:
            while True:
                message_type, content = messages.get_nowait()

                if message_type == "status":
                    status.config(text=content)
                    log.add(content)

                elif message_type == "state":
                    if not boards_created:
                        create_boards()

                    update_board(content)

                elif message_type == "error":
                    status.config(text=content)
                    log.add(content)

                    messagebox.showerror(
                        "Bağlantı",
                        content
                    )

        except queue.Empty:
            pass

        if not closing.is_set():
            window.after(100, check_messages)

    # -------------------------------------------------
    # PENCEREYİ KAPAT
    # -------------------------------------------------

    def close_window():
        closing.set()

        if connection is not None:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

            try:
                connection.close()
            except OSError:
                pass

        if server_socket is not None:
            try:
                server_socket.close()
            except OSError:
                pass

        window.destroy()

    # -------------------------------------------------
    # BAĞLANTI BUTONLARI
    # -------------------------------------------------

    server_button = tk.Button(
        connection_frame,
        text="Oyun Odası Kur",
        font=("Arial", 12, "bold"),
        width=22,
        bg="#247BA0",
        fg="white",
        command=start_server
    )
    server_button.pack(pady=8)

    join_button = tk.Button(
        connection_frame,
        text="Oyuna Katıl",
        font=("Arial", 12, "bold"),
        width=22,
        bg="#247BA0",
        fg="white",
        command=connect_server
    )
    join_button.pack(pady=8)

    window.protocol(
        "WM_DELETE_WINDOW",
        close_window
    )

    window.after(100, check_messages)