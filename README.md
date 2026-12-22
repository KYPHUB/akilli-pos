# Akıllı POS: Yapay Zekâ Destekli Satış, Barkod ve Akıllı Stok Yönetimi

KOBİ ölçekli perakende işletmeler için masaüstü satış ve stok yönetimi prototipidir. Bütün işlemler bilgisayarda yapılır; ilk kurulumdaki model indirmeleri dışında internet gerekmez.

![Satış ekranı](ekranlar/satis.png)

| SKT ve indirim | Ürün tanıma | Koyu tema |
|---|---|---|
| ![](ekranlar/skt.png) | ![](ekranlar/kamera.png) | ![](ekranlar/koyu.png) |

Başlıca modüller:

| Modül | Teknoloji | Açıklama |
|---|---|---|
| Satış / Barkod | PyQt6, SQLite | Resimli ürün rafı, barkod okuyucu (klavye öykünmeli, HID), GS1 EAN-13 doğrulama, sepet bekletme, para üstü, veresiye, fiş (PDF/yazıcı) |
| SKT ve dinamik indirim | SQLite (parti tablosu) | Son kullanma tarihi yaklaştıkça artan indirim, önce tarihi yakın olanı satma (FEFO), tarihi geçeni satmama, fire |
| Yardımcı | Kural tabanlı eşleme | Hazır soruları mağaza verisiyle cevaplar; yapay zekâ modeli ve internet kullanmaz |
| Görüntü ile ürün tanıma ve sayma | YOLOv8s (Ultralytics), OpenCV | Barkodsuz manav ürünlerini (muz, elma, portakal, brokoli, havuç) kameradan tanır ve adedini sayar |
| Sesli cari asistan | faster-whisper, kural tabanlı Türkçe NLP | "Ahmet Yılmaz'a 250 lira veresiye yaz" gibi komutları ayrıştırır ve kullanıcı onayıyla cari hesaba işler |
| Akıllı stok tahmini | scikit-learn (HistGradientBoosting) | 14 günlük talep tahmini, güvenlik stoğu ve sipariş önerisi |

## Kurulum

Gerekenler: Windows 10/11, [Python 3.10](https://www.python.org/downloads/release/python-31011/), Git ve yaklaşık 6 GB boş alan.

```powershell
git clone https://github.com/KYPHUB/akilli-pos.git
cd akilli-pos
py -3.10 -m venv .venv
.venv\Scripts\python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121   # yalnızca NVIDIA ekran kartı varsa
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main.py
```

İlk açılışta iki yıllık demo satış verisi kendiliğinden oluşturulur, görüntü modeli (YOLOv8s, 22 MB) ve ses modeli (Whisper small, yaklaşık 500 MB) indirilir. Bu yüzden ilk açılış birkaç dakika sürebilir ve internet ister; sonraki açılışlarda gerekmez.

Demo kullanıcıları (yalnızca yerel test verisi için):

| Kullanıcı | Parola | Rol |
|---|---|---|
| `admin` | `Admin2026!` | Yönetici |
| `kasa1` | `Kasa2026!` | Kasiyer |

Klavye kısayolları: **F1** yardımcı, **F2** satış, **F3** ürün tanıma, **F4** sesli kayıt, **F9** ödemeyi al, **Ctrl+K** hızlı arama, **Ctrl+D** koyu tema.

## Deneme

Program ilk açılışta rehber turunu önerir; üst çubuktaki **Rehber** düğmesiyle tekrar başlatılabilir. Görüntü ve ses modelleri arka planda yüklenir; üst çubuktaki "hazırlanıyor" yazısı kaybolunca kullanılabilir. Demo SKT tarihleri eskidiyse Ayarlar → **Demo son kullanma tarihleri** → Yenile.

| Ne denenir | Nasıl | Hazır örnek |
|---|---|---|
| Satış | Satış → ürün resmine tıkla ya da barkodu okut (**Örnek barkod**) → Ödemeyi al | Barkod okuyucu gerekmez |
| SKT indirimi | SKT ve indirim ekranı; sarı etiketli ürünü sepete ekle | Süt, ekmek, muz |
| Barkodsuz ürün | Ürün Tanıma → **Fotoğraf seç** / sürükle-bırak / kamera; adet yanlışsa düzeltilir | `data/ornek_gorseller/` |
| Sesli veresiye | Sesli kayıt → mikrofona bas, **Ses dosyası seç** (WAV, MP3, M4A, WhatsApp OGG/OPUS) ya da yaz | `data/ornek_sesler/` |
| Stok tahmini | Stok tahmini (kendiliğinden hesaplar) ya da **Kendi dosyamı kullan** (CSV/Excel: `tarih;urun;miktar`, en az 42 gün) | `data/ornek_satis.csv` |

Uçtan uca arayüz testi (veritabanının kopyasıyla, 48 adım): `python scripts/ui_smoke_test.py`

Not: `python -m akilli_pos.seed` demo verisini bugünden geriye iki yıl olarak üretir. Raporlardaki değerlendirme sonuçları `--start 2024-12-01 --end 2026-11-30` ile üretilen veriye aittir.

## Klasör yapısı

```
akilli_pos/
  db/          SQLite şeması ve bağlantı katmanı
  services/    iş kuralları: auth, products, sales, customers, stock, expiry (SKT), assistant (yardımcı), settings
  vision/      YOLOv8 ürün tanıma ve sayma
  voice/       Whisper ASR, Türkçe sayı çözümleme, komut ayrıştırıcı
  forecast/    veri üreteci, tahmin modelleri, tahmin servisi
  ui/          PyQt6 arayüzü
  seed.py      demo veri üretimi
scripts/       veri hazırlama, model eğitimi, değerlendirme, performans, uçtan uca arayüz testi
tests/         pytest birim, entegrasyon ve güvenlik testleri
results/       değerlendirme çıktıları (JSON, grafikler)
ekranlar/      ekran görüntüleri
```

## Testler ve değerlendirmeler

```powershell
pytest -q                                   # 167 test
bandit -r akilli_pos                        # statik güvenlik taraması
python scripts/eval_voice_parser.py         # komut ayrıştırma doğruluğu
python scripts/eval_asr.py                  # Whisper + ayrıştırma (TTS sesleri)
python scripts/eval_forecast.py             # tahmin yöntemleri karşılaştırması
python scripts/prepare_vision_dataset.py --coco D:/datasets/coco --out D:/datasets/urun5
python scripts/vision_experiments.py        # YOLOv8 ince ayar deneyleri
python scripts/vision_experiments3.py       # ince ayarsız YOLOv8s karşılaştırması
python scripts/eval_count.py                # ürün sayma doğruluğu ve eşik seçimi
python scripts/perf_test.py                 # performans ve yük testleri
```
