"""
Baca session cookie cat.bkn.go.id langsung dari Chrome (tanpa copy manual).
Decrypt menggunakan macOS Keychain + AES-128-CBC.
"""

import os
import re
import shutil
import sqlite3
import subprocess
import tempfile

from Crypto.Cipher import AES
from Crypto.Protocol.KDF import PBKDF2
from rich.console import Console

console = Console()

CHROME_COOKIES_PATH = os.path.expanduser(
    "~/Library/Application Support/Google/Chrome/Default/Cookies"
)


def _get_chrome_key() -> bytes:
    key_raw = subprocess.check_output(
        ["security", "find-generic-password", "-a", "Chrome", "-s", "Chrome Safe Storage", "-w"],
        stderr=subprocess.DEVNULL,
    ).strip()
    return PBKDF2(key_raw, b"saltysalt", dkLen=16, count=1003)


def _decrypt(enc: bytes, key: bytes) -> str:
    payload = enc[3:]  # strip v10/v11 prefix
    cipher = AES.new(key, AES.MODE_CBC, b" " * 16)
    dec = cipher.decrypt(payload)
    pad_len = dec[-1]
    if pad_len <= 16:
        dec = dec[:-pad_len]
    # PHP session ID: 26 lowercase alphanumeric chars
    clean = re.sub(rb"[^a-z0-9]", b"", dec)
    return clean[-26:].decode()


def get_cat_cookie() -> str:
    """
    Baca dan decrypt cookie 'cat' dari Chrome untuk cat.bkn.go.id.
    Returns nilai cookie atau string kosong jika gagal/tidak ada.
    """
    try:
        key = _get_chrome_key()
        tmp = tempfile.mktemp(suffix=".db")
        shutil.copy2(CHROME_COOKIES_PATH, tmp)
        conn = sqlite3.connect(tmp)
        rows = conn.execute(
            "SELECT name, encrypted_value FROM cookies WHERE host_key LIKE '%cat.bkn.go.id%'"
        ).fetchall()
        conn.close()
        os.unlink(tmp)

        for name, enc in rows:
            if name == "cat" and enc:
                val = _decrypt(enc, key)
                console.log(f"[green]Cookie dibaca dari Chrome:[/green] cat={val[:8]}...")
                return val

        console.log("[yellow]Cookie 'cat' tidak ditemukan di Chrome.[/yellow]")
        return ""
    except Exception as e:
        console.log(f"[yellow]Gagal baca cookie Chrome: {e}[/yellow]")
        return ""
