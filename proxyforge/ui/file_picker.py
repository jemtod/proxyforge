"""Dialog file native; impor Tkinter ditunda agar CLI bisa dibuka tanpa GUI."""

from pathlib import Path


class FilePickerError(Exception):
    """Dialog tidak dapat dibuka, misalnya karena display tidak tersedia."""


def choose_proxy_file() -> Path | None:
    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError as exc:
        raise FilePickerError("Tkinter belum tersedia. Instal python3-tk pada Linux.") from exc
    root = None
    try:
        root = tk.Tk()
        root.withdraw()
        filename = filedialog.askopenfilename(
            parent=root, title="Pilih file proxy (satu proxy per baris)",
            filetypes=[("Daftar proxy", "*.txt"), ("Semua file", "*")],
        )
        return Path(filename) if filename else None
    except tk.TclError as exc:
        raise FilePickerError(
            "Dialog file tidak dapat dibuka. Jalankan dari sesi desktop dengan display aktif."
        ) from exc
    finally:
        if root is not None:
            try:
                root.destroy()
            except tk.TclError:
                pass
