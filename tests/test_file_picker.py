"""Dialog diuji melalui modul Tkinter tiruan, tanpa membuka jendela."""

import builtins
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from proxyforge.ui.file_picker import FilePickerError, choose_proxy_file


@pytest.mark.parametrize("outcome", ["selected", "cancel", "dialog_error", "root_error"])
def test_dialog_lifecycle(monkeypatch, outcome):
    events = []
    class TclError(Exception):
        pass
    class Root:
        def __init__(self):
            events.append("create")
            if outcome == "root_error":
                raise TclError("no display")
        def withdraw(self):
            events.append("withdraw")
        def destroy(self):
            events.append("destroy")
    def ask(**kwargs):
        events.append("dialog")
        assert isinstance(kwargs["parent"], Root)
        assert kwargs["filetypes"][0][1] == "*.txt"
        if outcome == "dialog_error":
            raise TclError("failed")
        return "/tmp/proxies.txt" if outcome == "selected" else ""
    fake = SimpleNamespace(Tk=Root, TclError=TclError,
                           filedialog=SimpleNamespace(askopenfilename=ask))
    monkeypatch.setitem(sys.modules, "tkinter", fake)
    if outcome.endswith("error"):
        with pytest.raises(FilePickerError, match="display"):
            choose_proxy_file()
    else:
        assert choose_proxy_file() == (Path("/tmp/proxies.txt") if outcome == "selected" else None)
    assert events == (["create"] if outcome == "root_error" else
                      ["create", "withdraw", "dialog", "destroy"])


def test_missing_tkinter_has_actionable_error(monkeypatch):
    original = builtins.__import__
    def importing(name, *args, **kwargs):
        if name == "tkinter":
            raise ImportError("not installed")
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", importing)
    with pytest.raises(FilePickerError, match="python3-tk"):
        choose_proxy_file()


def test_real_tk_root_when_display_available():
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Display tidak tersedia; lifecycle dialog diuji menggunakan mock.")
    try:
        root.withdraw()
        assert root.winfo_exists()
    finally:
        root.destroy()
