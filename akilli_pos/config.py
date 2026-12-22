"""Uygulama genelindeki yol ve parametre ayarları."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
MODELS_DIR = ROOT / "models"
DB_PATH = DATA_DIR / "akilli_pos.db"

# Görüntü işleme
VISION_CONF_THRESHOLD = 0.20     # bu güvenin altındaki kutular sayılmaz (scripts/eval_count.py ile seçildi)
VISION_DUP_IOU = 0.60            # bundan çok örtüşen kutular aynı nesne sayılır
COUNT_WINDOW = 7                 # kamerada adet, son 7 karenin ortancasıdır
CAMERA_INDEX = 0

# Ses tanıma
WHISPER_MODEL = "small"          # faster-whisper model boyutu
WHISPER_LANGUAGE = "tr"
RECORD_SECONDS = 6
SAMPLE_RATE = 16000
CUSTOMER_MATCH_THRESHOLD = 0.72

# Stok tahmini
FORECAST_HORIZON_DAYS = 14
SERVICE_LEVEL_Z = 1.65           # ~%95 hizmet düzeyi

# Güvenlik
PBKDF2_ITERATIONS = 200_000
MAX_FAILED_LOGINS = 5
LOCK_MINUTES = 10
