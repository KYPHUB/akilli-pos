"""Akıllı POS uygulamasını başlatır.

İlk çalıştırmada demo veritabanı yoksa oluşturulur:
    python -m akilli_pos.seed
"""
import sys

from akilli_pos.config import DB_PATH

if __name__ == "__main__":
    if not DB_PATH.exists():
        from akilli_pos.seed import build
        print("Demo veritabanı oluşturuluyor…")
        build(DB_PATH)
    from akilli_pos.ui.main_window import run
    sys.exit(run())
