import tkinter as tk
from network_game import open_network_game
from game import open_game
from tkinter import messagebox
import traceback

# Ana pencere
root = tk.Tk()
root.title("Amiral Battı")
root.geometry("800x600")
root.resizable(False, False)
root.configure(bg="#102A43")


# Başlık
title = tk.Label(
    root,
    text="AMİRAL BATTI",
    font=("Arial", 32, "bold"),
    bg="#102A43",
    fg="white"
)
title.pack(pady=70)


subtitle = tk.Label(
    root,
    text="Deniz savaşına hazır mısın?",
    font=("Arial", 16),
    bg="#102A43",
    fg="#BCCCDC"
)
subtitle.pack(pady=10)


# Buton fonksiyonları
def computer_game():
    try:
        open_game(root)
    except Exception as e:
        traceback.print_exc()
        messagebox.showerror("Oyun Hatası", str(e))


def network_game():
    open_network_game(root)

def exit_game():
    root.destroy()


# Buton tasarımı
button_style = {
    "font": ("Arial", 14, "bold"),
    "width": 25,
    "height": 2,
    "bg": "#247BA0",
    "fg": "white",
    "activebackground": "#1B4965",
    "activeforeground": "white",
    "relief": "flat",
    "cursor": "hand2"
}

tk.Button(
    root,
    text="Bilgisayara Karşı Oyna",
    command=computer_game,
    **button_style
).pack(pady=15)

tk.Button(
    root,
    text="Network ile Oyna",
    command=network_game,
    **button_style
).pack(pady=15)

tk.Button(
    root,
    text="Çıkış",
    command=exit_game,
    **button_style
).pack(pady=15)


root.mainloop()
