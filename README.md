# CocGanimetBotu — Sinsi Goblin ile Otonom Ganimet Sistemi

Clash of Clans ana köyünde yalnızca **Sinsi Goblin (Sneaky Goblin)** ordusuyla saldıran bir bot. İnsan müdahalesi
olmadan şunları tekrar tekrar yapar:
- rakip arar;
- ganimeti okuyup saldırıp saldırmayacağına karar verir;
- saldırır;
- ganimet bitince teslim olup köye döner.

LDPlayer 9 emülatöründe, TH17 hesapta canlı çalışıyor.

>[!WARNING]
> Supercell Hizmet Şartları üçüncü taraf otomasyon araçlarını yasaklar. Tespit edilen hesaplar kalıcı
> olarak banlanabilir. Bot oyun istemcisini değiştirmez, belleğe veya ağ trafiğine dokunmaz; yalnızca ekranı okur ve
> dokunma gönderir. Bu, ban riskini ortadan kaldırmaz. Kullanım tamamen kullanıcının sorumluluğundadır.

>[!TIP]
> **Durum (2026-12-12):**
> - 2026-12-11'e kadar toplam 405 canlı saldırı: 166 milyon altın, 158 milyon iksir, 1,4 milyon kara iksir.
> - Son test koşusu: 18 dakikada 20 saldırı, 0 hata. 8,2 milyon altın ve 8,8 milyon iksir toplandı; saatte 58,8 milyon
>   altın+iksir.
> - Yeni adla (`cocganimetbotu`) ilk koşu, 2026-12-12: 4 dakikada 5 saldırı, 0 hata. 1,47 milyon altın ve 1,78 milyon
>   iksir toplandı; saatte 50,2 milyon altın+iksir. Ekran görüntüsü aşağıda.
> - Bir saldırı ortalama ~46-52 sn, goblinleri yerleştirmek ~10-14 sn sürüyor.
> - Goblinler haritanın dört kenarına, sınırın hemen dışında rastgele noktalara bırakılıyor. Aralık güncellemesinden
>   sonra oyun sınır çizgisini soluk ve kesik çiziyor; bot onu göremediği üslerde kaba sınırla ve boş giden
>   dokunuşlardan öğrenerek çalışıyor (bkz. [7.6](#76-konuşlandırma-dört-kenara-rastgele)).

---

## Bot çalışırken: videolar ve ekran görüntüleri

Aşağıdaki hareketli önizlemeler videoların küçültülmüş hâlleri (saniyede 8 kare). Tam kaliteli videoyu indirmek için
başlıktaki bağlantıya tıklayın. Bütün dosyalar `docs/media/` klasöründe.

> [!NOTE]
> Videolarda ve önizlemelerde oyuncu adları, klan adları ve haritadaki klan etiketleri pikselleştirilerek gizlendi.

**1. Başlatma** (9 sn): `cocganimetbotu farm` verilir; bot savaş menüsüne gider, rakip arar ve keşif ekranına gelir.
[Tam video (mp4)](docs/media/01-baslatma.mp4)

<img src="docs/media/01-baslatma.webp" alt="Botun başlatılması" width="560">

**2. Saldırı** (33 sn): Goblinler dört kenara bırakılır. Ganimet değişmeyince bot teslim olur ve sonuç ekranına geçer.
[Tam video (mp4)](docs/media/02-saldiri.mp4)

<img src="docs/media/02-saldiri.webp" alt="Sinsi Goblin saldırısı" width="560">

**3. Köye dönüş ve yeni saldırı** (11 sn): Sonuç ekranında kazanç okunur, "Eve Dön" denir ve hemen yeni arama başlar.
[Tam video (mp4)](docs/media/03-koye-donus-ve-yeni-saldiri.mp4)

<img src="docs/media/03-koye-donus-ve-yeni-saldiri.webp" alt="Köye dönüş ve yeni saldırı" width="560">

**Terminal çıktısı:** Solda tek saldırılık ilk koşu, sağda 5 saldırılık bir koşunun sonu. Her saldırı satırında o
saldırının kazancı ve toplam yazar; koşu Ctrl+C ile bitince özet tablosu çıkar.

<table>
  <tr>
    <td width="50%"><img src="docs/media/ilk-kosu-ozeti.png" alt="Tek saldırılık koşunun terminal çıktısı ve özeti"></td>
    <td width="50%"><img src="docs/media/bes-saldirilik-kosu.png" alt="5 saldırılık koşunun terminal çıktısı ve özeti"></td>
  </tr>
</table>

---

## İçindekiler

1. [Ne yapar?](#1-ne-yapar)
2. [Kurulum](#2-kurulum)
3. [Kullanım](#3-kullanım)
4. [Klasör yapısı](#4-klasör-yapısı)
5. [Mimari](#5-mimari)
6. [Bir saldırının adım adım akışı](#6-bir-saldırının-adım-adım-akışı)
7. [Ayrıntılar: ekran tanıma, gezinme, kurtarma, OCR, konuşlandırma](#7-ayrıntılar)
8. [Ayarlar (`config/default.yaml`)](#8-ayarlar)
9. [Sorun giderme](#9-sorun-giderme)
10. [Ölçümler ve geçmiş](#10-ölçümler-ve-geçmiş)
11. [Oyunla ilgili bulgular](#11-oyunla-ilgili-bulgular)
12. [Testler](#12-testler)

---

## 1. Ne yapar?

`cocganimetbotu farm` komutu verildiğinde bot şunları sırayla ve durmadan yapar:

1. Emülatöre bağlanır. Oyun kapalıysa açar ve köy ekranına gelene kadar bekler. Araya giren ekranları (Supercell
   logosu, yükleme ekranı, ödül sandığı, reklam) geçer.
2. **Savaş → Eşleşme Bul → Saldır!** ile rakip arar.
3. Keşif ekranında rakibin ganimetini (altın, iksir, kara iksir) ekrandan okur.
4. Altın + iksir **1.000.000'dan azsa "İleri"** der (1.700 altın) ve sıradaki üsse geçer.
5. Ganimet yeterliyse saldırır:
   - ekrandaki ince kırmızı sınır çizgisini bulur;
   - birlik çubuğunda Sinsi Goblin ve kahraman kartlarını **şablonla** bulur (kart sırası önemli değil);
   - Sinsi Goblinleri haritanın dört kenarına, çizginin hemen dışında rastgele noktalara bırakır;
   - ardından bulunan kahramanları goblinlerin bırakılabildiği noktalara bırakır ve her birinin kartına bir kez
     dokunarak özelliğini kullanır.
6. Her şey bırakıldıktan sonra **7–10 sn arası rastgele** bekler ve teslim olur. Teslim olmak çalınan ganimeti korur.
7. Sonuç ekranından kazancı okur ve "Eve Dön" der.
8. Kazancı ve toplamı terminale yazar. Dosyaya kayıt, görsel ya da defter tutulmaz; her şey terminalde görünür.
9. Başa döner. Şu durumlarda kendiliğinden durur:
   - hedef saldırı sayısına ya da süreye ulaşılınca;
   - depolar dolunca;
   - altın azalınca;
   - birlik çubuğunda Sinsi Goblin kartı bulunamayınca (ordu boş): köye döner, hata notu yazar; hesap değiştirme
     açıksa **sıradaki hesaba geçer**, kapalıysa durur. Kahraman bulunamazsa yalnızca uyarı verilir.

Hiç goblin bırakılamayan saldırı, saldırı sayısına eklenmez.

Bot yalnızca izin verilen düğmelere dokunur (bkz. [7.10](#710-izinli-dokunuşlar)). Satın alma, elmas, yükseltme,
toplama, kupalı savaş gibi düğmelere dokunamaz; denerse kendini durdurur.

**Tipik bir saldırı** (2026-12-11 test koşusunun ortalaması):

| Aşama | Süre |
|---|---|
| Arama ve keşif (ortalama 1,4 üs), sonuç ekranı, köye dönüş | ~17 sn |
| Goblinleri yerleştirme (~145 dokunuş, bunların ~20'si boşa) | ~14 sn |
| Yerleştirmeden sonra savaş (6 sn ganimet değişmeyince biter) | ~21 sn |
| **Toplam** | **~52 sn** (saatte ~70 saldırı) |

---

## 2. Kurulum

### 2.1 Gereksinimler

| Ne | Ayrıntı |
|---|---|
| İşletim sistemi | Windows 10/11 |
| Python | 3.12 veya üstü (`python --version`); 3.14 ile test edildi |
| Emülatör | LDPlayer 9, varsayılan yer `C:\LDPlayer\LDPlayer9`. Farklıysa `config/local.yaml` içinde `ldplayer.install_dir` |
| Emülatör ekranı | **1280×720**, dpi 240. Bot bütün koordinatları bu çözünürlüğe göre ölçtü |
| Oyun | Clash of Clans, **arayüz dili Türkçe**. Düğme şablonları Türkçe arayüzden kırpıldı |
| Ordu | Birlik çubuğunda **Sinsi Goblin** (yeri önemli değil, şablonla bulunur). Kahramanlar varsa onlar da bırakılır |

Python paketleri `pyproject.toml` içindedir:
- `numpy`, `opencv-python`: görüntü işleme;
- `av`: scrcpy video akışını çözmek;
- `adbutils`: emülatörle konuşmak;
- `pydantic`, `pyyaml`: ayarlar;
- `typer`: komut satırı;
- `loguru`: terminal günlüğü;
- `rich`: başlangıç paneli ve koşu sonu özet tablosu.

Tesseract, YOLO ya da başka bir yapay zekâ modeli **gerekmez**.

### 2.2 Adımlar

```powershell
cd C:\Users\<kullanıcı>\Desktop\CocGanimetBotu
python -m venv .venv                                   # proje için ayrı Python ortamı
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"  # bağımlılıklar + cocganimetbotu komutu (+ pytest)
.\.venv\Scripts\cocganimetbotu.exe fetch-deps          # scrcpy sunucusunu indirir, SHA-256 ile doğrular
.\.venv\Scripts\cocganimetbotu.exe emulator start      # LDPlayer'ı açar, Android açılana kadar bekler
.\.venv\Scripts\cocganimetbotu.exe doctor              # ortam kontrolü
```

Proje eskiden `otonom` adını taşıyordu. Eski adla kurulmuş bir ortamı güncellerken önce eski paketi kaldırın:
`.\.venv\Scripts\python.exe -m pip uninstall -y otonom`, sonra yukarıdaki `pip install -e ".[dev]"` satırını çalıştırın.

`doctor` her satırda OK, UYARI ya da HATA yazar. Denetledikleri:
- Python sürümü;
- LDPlayer kurulumu ve örneği (çözünürlük, Android açık mı);
- `adb`;
- scrcpy sunucusu ve SHA-256 doğrulaması;
- cihaz bağlantısı ve ekran boyutu;
- Clash of Clans'ın yüklü olup olmadığı.

HATA satırı varsa önce o düzeltilmelidir. Satırda ne yapılacağı yazar, ör. "`cocganimetbotu fetch-deps` çalıştırın".

---

## 3. Kullanım

### 3.1 Günlük kullanım

```powershell
.\.venv\Scripts\cocganimetbotu.exe farm                     # sınırsız (Ctrl+C ile durur)
.\.venv\Scripts\cocganimetbotu.exe farm --attacks 20        # 20 saldırıdan sonra dur
.\.venv\Scripts\cocganimetbotu.exe farm --hours 2           # 2 saat sonra dur
.\.venv\Scripts\cocganimetbotu.exe farm --threshold 1500000 # eşik: altın+iksir >= 1,5 milyon
```

**Terminal görünümü.** Başlarken hedefi ve ayarları bir panelde gösterir, sonra her adımı tek satırda yazar:

```
╭─ CocGanimetBotu · Sinsi Goblin ganimet botu ─────────────╮
│                                                          │
│  Hedef      20 saldırı                                   │
│  Eşik       1.000.000 altın+iksir                        │
│  Ordu       yalnızca Sinsi Goblin, dört kenara rastgele  │
│  Cihaz      LDPlayer #0 · scrcpy 60 FPS                  │
│  Durdurmak  Ctrl+C                                       │
│                                                          │
╰──────────────────────────────────────────────────────────╯
21:04:02 │ ekran: - → home
21:04:09 │ keşif: 1.102.888 altın · 853.933 iksir · 8.203 kara iksir
21:04:10 │ ⚔ saldırı 1.956.821 altın+iksir (1. üs)
21:04:24 │ goblinler bırakıldı: 113 goblin, 4 kenara 148 dokunuş, 12.9 sn
21:04:38 │ savaş bitiriliyor: ganimet değişmiyor (28 sn)
21:04:41 ✔ saldırı 1 bitti: +682.306 altın  +65.310 iksir  +1.062 kara  (48 sn)  │  toplam 682.306 altın · 65.310 iksir
21:04:55 ▲ goruntu akisi koptu (...); akis yeniden baslatiliyor
```

| İşaret | Anlamı |
|---|---|
| `│` (camgöbeği) | Bilgi: ekran geçişi, keşif, saldırı kararı, yerleştirme, savaş sonu |
| `✔` (yeşil) | Bir saldırı bitti: kazanç ve koşunun toplamı |
| `▲` (sarı) | Uyarı: bot kendini düzeltip devam eder (akış kopması, tanımsız ekran, depo dolu) |
| `✖` (kırmızı) | Bot durdu; satırda neden yazar |

`-v` ile ayrıntılı satırlar da görünür (sınır çizgisi kapsaması, kenar başına dokunuş, boş grup, düğme skorları).

Durduğunda bir özet tablosu basar:

```
╭─ Koşu bitti · 20 saldırı tamamlandı ─────────────────────╮
│                                                          │
│    Saldırı                             20  (29 arama)    │
│    Altın                                    8.223.617    │
│    İksir                                    8.768.525    │
│    Kara iksir                                  70.694    │
│    Süre                                   17 dk 48 sn    │
│    Saatte altın+iksir                      57.276.883    │
│    Ortalama saldırı       52 sn (yerleştirme 13.9 sn)    │
│    Hata / kurtarma                              0 / 1    │
│                                                          │
╰──────────────────────────────────────────────────────────╯
```

**Durdurmak:** Ctrl+C. Bot savaşın ortasında durdurulursa bir sonraki başlatmada savaşı tanır, teslim olur ve devam
eder. Hiçbir şey bozulmaz.

**Depolar dolunca:** bot iki saldırı üst üste ganimetin köye eklenmediğini görürse "depolar dolu" deyip durur. Hesabı
değiştirip ya da ganimeti harcayıp yeniden başlatın.

### 3.2 Bütün komutlar

| Komut | Ne yapar | Oyuna dokunur mu? |
|---|---|---|
| `cocganimetbotu farm [--attacks N] [--hours H] [--threshold X] [--tara/--tarama] [--aktif N]` | Otonom ganimet döngüsü: ara → değerlendir → saldır → köy | Evet (izinli düğmeler) |
| `cocganimetbotu doctor` | Ortam kontrolü (bkz. 2.2) | Hayır |
| `cocganimetbotu emulator status` | LDPlayer örneklerini listeler: çözünürlük, açık/kapalı, adb seri no | Hayır |
| `cocganimetbotu emulator start \| stop \| restart` | LDPlayer örneğini açar, kapatır, yeniden başlatır (`ldconsole`) | Hayır |
| `cocganimetbotu emulator resolution W H [--dpi 240]` | Emülatör çözünürlüğünü değiştirir (emülatör kapalıyken) | Hayır |
| `cocganimetbotu app start \| stop \| status` | Oyunu başlatır, kapatır, ön plandaki uygulamayı yazar | Hayır |
| `cocganimetbotu goto home \| attack_menu \| army_panel` | Oyunu o ekrana götürür. Savaştaysa teslim olur | Evet (izinli düğmeler) |
| `cocganimetbotu switch 2 [--tara]` | Saldırmadan listedeki 2. hesaba geçer; kayıtlı hesap yoksa ya da `--tara` ile önce listeyi okur (bkz. 7.11) | Evet (izinli düğmeler) |
| `cocganimetbotu classify [görüntü...] [--watch sn]` | Hangi ekranda olunduğunu ve çapa skorlarını yazar. `--watch 30`: 30 sn boyunca ekran değişimlerini izler | Hayır |
| `cocganimetbotu screenshot [-o dosya.png] [--capture scrcpy\|screencap]` | 1280×720 ekran görüntüsü alır → `runs/screenshots/` | Hayır |
| `cocganimetbotu record [--seconds 60] [--interval 2]` | Ekranı dokunmadan kaydeder (yalnızca değişen kareler) → `runs/recordings/` | Hayır |
| `cocganimetbotu template AD [--image dosya] [--set default]` | Ekrandan yeni bir düğme şablonu kırpar → `assets/templates/`, `data/ui_registry.yaml` | Hayır (pencere açar) |
| `cocganimetbotu report [hesapN]` | Hesap verilerinden raporları yeniden yazar → `hesap_verileri/` (bkz. 7.12) | Hayır |
| `cocganimetbotu fetch-deps [--force]` | scrcpy sunucusunu indirir → `assets/bin/` | Hayır |

Genel seçenekler komuttan önce yazılır:
- `--verbose` / `-v`: ayrıntılı günlük;
- `--config dosya.yaml`: varsayılan ayarların yerine başka bir dosya;
- `--profile ad`: `config/profiles/<ad>.yaml` dosyasını da üstüne birleştirir.

---

## 4. Klasör yapısı

### 4.1 Genel bakış

```
CocGanimetBotu/
├── README.md               bu belge
├── pyproject.toml          Python paketi tanımı: bağımlılıklar, `cocganimetbotu` komutu, pytest ayarları
├── LICENSE
├── .gitignore              git'e girmeyecek dosyalar (bkz. 4.8)
├── .gitattributes          satır sonu ayarları
│
├── config/                 AYARLAR: eşikler, izinli düğmeler, emülatör yolu ...
├── data/                   OYUN BİLGİSİ: ekran tanıma kuralları, düğmelerin yeri ve şablonları
├── assets/                 GÖRSELLER: düğme şablonları, rakam örnekleri, scrcpy sunucusu
├── src/cocganimetbotu/     KAYNAK KOD: botun bütün mantığı
├── tests/                  OTOMATİK TESTLER ve gerçek ekran görüntüleri
├── docs/media/             README'deki videolar (mp4 + hareketli webp önizleme) ve ekran görüntüleri
│
├── notlar/                 SİSTEM NOTLARI: her gün bir dosya; uyarı, hata, hesap değişimi, koşu özeti (git dışı)
├── hesaplar/               KİŞİSEL: açılışta hesap listesinden kesilen hesap adı görüntüleri (git dışı)
├── hesap_verileri/         KİŞİSEL: her hesap için klasör; oturumlar, dokunuşlar, saldırılar, grafikli rapor (git dışı)
├── runs/                   (gerektiğinde) ELLE ALINAN ekran görüntüleri ve kayıtlar: `screenshot`, `record` (git dışı)
└── .venv/                  Python sanal ortamı (git dışı; `python -m venv .venv` oluşturur)
```

Hangi iş için hangi klasör:

| Ne yapmak istiyorsunuz? | Klasör |
|---|---|
| Davranışı değiştirmek (eşik, süreler) | `config/` |
| Oyun güncellenip bir düğme değişince uyarlamak | `data/` ve `assets/templates/` |
| Ne kazanıldığını görmek | terminal (her saldırı satırı ve koşu sonu tablosu); özet `notlar/` |
| Gece ne olduğunu, hangi hesaba geçildiğini görmek | `notlar/YYYY-MM-DD.md` |
| Bir hesapta neler yapıldığını grafiklerle görmek | `hesap_verileri/index.html`, `hesap_verileri/hesapN/rapor.html` |
| Bir şeyin neden olduğunu anlamak | terminal; gerekirse `cocganimetbotu -v farm` |

### 4.2 `src/cocganimetbotu/` — kaynak kod

Kod katmanlara ayrılmıştır (bkz. [5. Mimari](#5-mimari)). Her klasör bir katmandır ve alttaki katman üsttekini
bilmez.

```
src/cocganimetbotu/
├── __main__.py             KOMUT SATIRI. `cocganimetbotu farm`, `cocganimetbotu doctor` ... burada tanımlı (typer).
│                           `farm` ayarları yükler, cihaza bağlanır, FarmBot'u kurar ve çalıştırır.
├── __init__.py             paket sürümü
├── config.py               AYAR ŞEMASI. default.yaml + local.yaml okunur, birleştirilir ve doğrulanır
│                           (pydantic). Bilinmeyen ya da yanlış yazılmış anahtar hata verir.
├── geometry.py             Çözünürlükten bağımsız geometri. Bütün noktalar 0..1 aralığında normalize tutulur,
│                           piksele yalnızca dokunurken çevrilir. Rect, nokta, yol enterpolasyonu.
├── imageio.py              Türkçe karakterli yollarda güvenli görüntü okuma/yazma (cv2.imread bunu yapamaz).
├── logging_setup.py        Terminal günlüğü: saat, renkli seviye işareti (│ ✔ ▲ ✖), mesaj. Dosyaya yazılmaz.
├── console.py              TERMİNAL TASARIMI (rich): başlangıç paneli, sayı biçimi (1.234.567), koşu sonu tablosu.
├── deps.py                 scrcpy sunucusunu indirme ve SHA-256 doğrulama (`cocganimetbotu fetch-deps`).
│
├── device/                 L0 · CİHAZ: "ekranı al, dokun". Oyunun ne olduğunu bilmez.
│   ├── base.py             Device sözleşmesi: capture(), tap(), key(), start_app() ...
│   ├── adb.py              adb.exe'yi ve emülatörün seri numarasını bulur (LDPlayer'ın kendi adb'si)
│   ├── adb_device.py       Gerçek cihaz: scrcpy ile görüntü + dokunma, adb ile uygulama yönetimi
│   ├── scrcpy.py           scrcpy v5 protokolü: H.264 video akışını çözer (59 FPS), dokunma olaylarını gönderir
│   ├── capture.py          Yedek ekran yakalama (`adb screencap`, ~2 FPS)
│   ├── touch.py            Dokunma, sürükleme, kıstırma jestleri (scrcpy) ve yedek `adb input`
│   ├── ldplayer.py         LDPlayer yönetimi (`ldconsole.exe`): aç, kapat, çözünürlük, durum
│   └── fake_device.py      SAHTE CİHAZ: testlerde emülatör yerine kayıtlı ekran görüntülerini oynatır
│
├── perception/             L1 · ALGI: "karede ne var?" Ne yapılacağını bilmez.
│   ├── templates.py        Şablon eşleme: bir düğme şablonunu kendi arama bölgesinde arar (TM_CCOEFF_NORMED)
│   ├── screen_classifier.py Hangi ekrandayız? data/screens.yaml kurallarını uygular (~31 ms/kare)
│   ├── digits.py           RAKAM OKUYUCU: oyunun yazı tipine özel, etiketli örneklerle en yakın komşu
│   ├── hud.py              Ekrandaki sayıların yerleri: keşif ganimeti, köy kaynakları, sonuç ekranı kazancı
│   └── deploy_zone.py      KIRMIZI SINIR: keşif karesindeki ince kırmızı çizgiden 180 yönde sınır uzaklığı
│
├── model/                  L2 · OYUN MODELİ: oyunun kavramları
│   ├── screens.py          Ekran listesi (home, scouting, battle ...) ve ekran kuralı şeması
│   └── ui_registry.py      UI kayıt defteri: her düğmenin şablonu, arama bölgesi, eşiği
│
├── brain/                  L3 · KARAR
│   └── deploy.py           SİNSİ GOBLİN KONUŞLANDIRMA: dört kenara rastgele, sınırın hemen dışına.
│                           Birlik bırakılıp bırakılmadığını kart sayacından anlar.
│
├── orchestration/          L4 · ORKESTRASYON: akışı yürütür, doğrular, hatadan kurtarır
│   ├── context.py          BotContext: cihaz + algı + ayarlar. observe(), wait_for(), izinli dokunma.
│   │                       İzin listesinde olmayan düğme → TapNotAllowed. Video akışı donarsa yeniden başlatır.
│   ├── navigator.py        Ekranlar arası gezinme: en kısa yol, her adımı doğrulama, 3 deneme
│   ├── recovery.py         Kurtarma merdiveni: tanımsız ekran, reklam, bağlantı kopması, donma
│   ├── attack.py           BİR SALDIRI: ara → keşfet/değerlendir → İleri ya da saldır → izle → teslim ol →
│   │                       sonucu oku → kazancı topla (yalnızca bellekte)
│   └── farm.py             ANA DÖNGÜ (FarmBot): BOOT → HOME → ATTACK → ... Hata, soğuma ve durma kuralları
│
└── tools/
    └── template_capture.py Etkileşimli şablon kırpma penceresi (`cocganimetbotu template`)
```

En çok bakılacak dosyalar:

| Merak ettiğiniz şey | Dosya |
|---|---|
| Goblinler nereye, nasıl bırakılıyor? | `brain/deploy.py` |
| Ne zaman saldırıyor, ne zaman teslim oluyor? | `orchestration/attack.py` + `config/default.yaml` (`attack:` bölümü) |
| Bot neden durdu? | `orchestration/farm.py` + terminaldeki kırmızı `✖` satırı |
| Ganimet nasıl okunuyor? | `perception/digits.py`, `perception/hud.py` |
| Hangi ekranda olduğunu nasıl anlıyor? | `perception/screen_classifier.py` + `data/screens.yaml` |
| Terminal nasıl görünüyor? | `console.py`, `logging_setup.py` |

### 4.3 `config/` — ayarlar

```
config/
├── default.yaml     bütün varsayılan ayarlar (git'te). Her satırın yanında açıklaması var.
└── local.yaml       SİZİN makinenize özel değişiklikler (git dışı). default.yaml'ın üstüne birleştirilir.
```

Bir ayarı değiştirmek için `default.yaml`'ı değil `local.yaml`'ı düzenleyin. Örnek:

```yaml
# config/local.yaml
attack:
  min_gold_elixir: 1500000     # yalnızca 1,5 milyon üstü üslere saldır
ldplayer:
  install_dir: D:\LDPlayer\LDPlayer9
```

Bütün ayarların listesi: [8. Ayarlar](#8-ayarlar).

### 4.4 `data/` — oyun bilgisi

```
data/
├── screens.yaml       EKRAN TANIMA KURALLARI: her ekran hangi düğmeler görününce tanınır ve öncelikleri.
│                      Ör. "scouting = İleri düğmesi + Savaşı Bitir düğmesi görünüyor".
└── ui_registry.yaml   UI KAYIT DEFTERİ (30 çapa). Her düğme ya da yazı için: şablon dosyası, ekranda nerede
                       aranacağı (arama bölgesi), eşleşme eşiği, dokunulacak nokta.
```

Oyun güncellenip bir düğmenin görünüşü ya da yeri değişirse düzenlenecek yerler yalnızca bu iki dosya ve
`assets/templates/`'tir. Kod değişmez.

### 4.5 `assets/` — görseller

```
assets/
├── templates/default/   30 DÜĞME ŞABLONU (.png), Türkçe arayüzden kırpıldı. Dosya adı = ui_registry'deki çapa adı.
│                        "default" bir settir; oyun sürümüne göre başka setler eklenebilir (--set).
├── digits/0 … digits/9/ RAKAM ÖRNEKLERİ (~150 adet, 16×16). OCR okunan her rakamı bunlarla karşılaştırır.
└── bin/                 scrcpy-server-v5.0.1 (cocganimetbotu fetch-deps indirir; git dışı)
```

Şablonlardan bazıları:

| Dosya | Ekrandaki karşılığı |
|---|---|
| `home.attack_button.png` | Savaş |
| `attack.find_match.png` | Eşleşme Bul |
| `army.start_attack_button.png` | Saldır! |
| `scout.next_button.png` | İleri |
| `battle.surrender_button.png` | Teslim Ol |
| `result.return_home.png` | Eve Dön |
| `dialog.retry_button.png` | TEKRAR DENE |
| `play.update_title.png` | Güncelleme var |

### 4.6 `runs/` — elle alınan görüntüler

Bot çalışırken **hiçbir dosya yazmaz**: günlük dosyası, saldırı kaydı, ganimet defteri, yerleşim görseli ya da
teşhis karesi yoktur. Her şey terminalde görünür; kalıcı bir kayıt istenirse terminal çıktısı yönlendirilebilir
(`cocganimetbotu farm 2>&1 | Tee-Object kosu.txt`).

`runs/` yalnızca elle çalıştırılan araçlar kullanılınca oluşur:

```
runs/
├── screenshots/      `cocganimetbotu screenshot` çıktıları
└── recordings/       `cocganimetbotu record` çıktıları (yeni şablon ve test verisi toplamak için)
```

Tamamen silinebilir.

### 4.7 `tests/` — otomatik testler

```
tests/
├── conftest.py                 ortak test ayarları; --device seçeneği
├── fixtures/
│   ├── screens/<ekran>/*.jpg   ~50 GERÇEK EKRAN GÖRÜNTÜSÜ, ekran adına göre klasörlenmiş
│   │                           (home, scouting, battle, battle_result, reward_chest, connection_lost, unknown ...)
│   └── zone/scout_png_1.png    kayıpsız keşif karesi (kırmızı çizgi testi; JPEG çizgiyi siler)
├── test_screen_classifier.py   her gerçek ekran doğru ve en az 0,2 farkla tanınıyor mu
├── test_hud.py                 ganimet, kaynak ve sonuç sayıları doğru okunuyor mu (gerçek ekranlar)
├── test_deploy.py              kart durumu, dört kenara rastgele bırakma, sınır dışında kalma (sahte harita)
├── test_deploy_zone.py         kırmızı çizgiden sınır çıkarma
├── test_attack.py              uçtan uca saldırı + FarmBot (sahte cihaz)
├── test_navigation.py          gezinme, kurtarma merdiveni, hata sayaçları
├── test_device_live.py         gerçek emülatör gerektirir (yalnızca --device ile)
└── test_config.py, test_geometry.py, test_gestures.py, test_scrcpy_protocol.py, test_ldplayer.py,
    test_screencap.py, test_templates.py, test_ui_registry.py, test_fake_device.py, test_gui_tools.py
```

### 4.8 Git'e girmeyenler

`.gitignore` aşağıdakileri dışarıda tutar, çünkü makineye özeldir ya da yeniden üretilebilir:
- `.venv/`: Python ortamı;
- `config/local.yaml`: kişisel ayarlar;
- `runs/`: elle alınan ekran görüntüleri ve kayıtlar;
- `assets/bin/`: indirilen scrcpy sunucusu;
- `notlar/`, `hesaplar/`, `hesap_verileri/`: koşu notları, hesap adı görüntüleri ve hesap başına davranış kaydı
  (kişisel);
- `__pycache__/`, `.pytest_cache/`: önbellekler.

---

## 5. Mimari

### 5.1 Katmanlar

Veri aşağıdan yukarı akar (kare → gözlem → karar), eylemler yukarıdan aşağı iner (karar → dokunma). Her katman
yalnızca altındakini kullanır. Bu sayede ör. konuşlandırma mantığı emülatörsüz, sahte bir kareyle test edilebilir.

```mermaid
flowchart TB
    EMU[["LDPlayer 9 + Clash of Clans"]]

    subgraph L0["L0 · Cihaz (device/)"]
        CAP["Ekran yakalama<br/>scrcpy H.264 akışı, 59 FPS"]
        INP["Dokunma<br/>scrcpy kontrol kanalı"]
        APP["Uygulama / emülatör<br/>adb am, ldconsole"]
    end

    subgraph L1["L1 · Algı (perception/)"]
        SC["Ekran sınıflandırıcı"]
        TM["Şablon eşleme"]
        OCR["Rakam okuyucu"]
        DZ["Kırmızı sınır çizgisi"]
    end

    subgraph L2["L2 · Oyun modeli (model/, data/)"]
        SCR["Ekranlar ve kuralları"]
        UIR["UI kayıt defteri"]
    end

    subgraph L3["L3 · Karar (brain/)"]
        DEP["Sinsi Goblin konuşlandırma"]
    end

    subgraph L4["L4 · Orkestrasyon (orchestration/)"]
        FARM["FarmBot durum makinesi"]
        ATT["Saldırı akışı"]
        NAV["Gezinme"]
        REC["Kurtarma merdiveni"]
    end

    OUT[("terminal: renkli günlük + koşu sonu tablosu")]

    EMU -- kare --> CAP --> L1
    L1 -- gözlem --> L4
    L2 -. kurallar, şablonlar .-> L1
    ATT --> DEP
    L4 -- dokunma --> INP --> EMU
    APP --- EMU
    ATT --> OUT
```

| Katman | Sorumluluk | Bilmediği şey |
|---|---|---|
| **L0 Cihaz** | Kare almak, dokunmak, uygulamayı başlatmak | Oyunun ne olduğu |
| **L1 Algı** | Kareden bilgi çıkarmak: hangi ekran, hangi sayı, sınır nerede | Bu bilgiyle ne yapılacağı |
| **L2 Oyun modeli** | Oyunun kavramları: ekranlar, düğmeler | Piksel işleme, dokunma |
| **L3 Karar** | Goblinlerin nereye bırakılacağı | Düğmelerin nerede olduğu |
| **L4 Orkestrasyon** | Akışı yürütmek, her adımı doğrulamak, yeniden denemek, kurtarmak, kazancı toplamak | Piksel ayrıntıları |

### 5.2 Eşzamanlılık

- **Ana iş parçacığı** botun bütün mantığını tek başına, sırayla yürütür. Davranış öngörülebilir ve hata ayıklaması
  kolaydır.
- **Video iş parçacığı** scrcpy akışını sürekli çözer ve yalnızca en son kareyi tutar. Bot "şu andan sonraki kareyi
  ver" diyebilir; böylece dokunuşun etkisini görmeden karar vermez.
- Akış donarsa bot onu yeniden başlatır.

### 5.3 Durum makinesi (`orchestration/farm.py`)

```mermaid
stateDiagram-v2
    [*] --> BOOT
    BOOT --> HOME: oyun açıldı, köy göründü
    HOME --> ATTACK
    ATTACK --> HOME: saldırı bitti, kazanç yazıldı
    ATTACK --> RECOVER: hata (tanımsız ekran, zaman aşımı)
    HOME --> RECOVER: hata
    RECOVER --> HOME: kurtarıldı
    RECOVER --> COOLDOWN: kurtarılamadı / bağlantı koptu / art arda 5 hata
    COOLDOWN --> BOOT: oyun kapatıldı, 10 dk beklendi
    HOME --> STOP: hedefe ulaşıldı / depolar dolu / altın az
    COOLDOWN --> STOP: 4 soğumadan sonra hâlâ sorun
    ATTACK --> STOP: Play güncellemesi / izinsiz düğme / 3 kez goblin bırakılamadı
    STOP --> [*]
```

| Durum | Ne yapar |
|---|---|
| `BOOT` | Oyun kapalıysa açar. Logo, yükleme, sandık ve reklam ekranlarını geçip köyü bekler |
| `HOME` | Köydedir. Durma koşullarını denetler: hedef sayı ya da süre, depolar, altın rezervi |
| `ATTACK` | Bir saldırının tamamı (bkz. [6](#6-bir-saldırının-adım-adım-akışı)) |
| `RECOVER` | Kurtarma merdiveni (bkz. [7.3](#73-kurtarma-merdiveni)) |
| `COOLDOWN` | Sunucu bakımı, uzun bağlantı kopması gibi geçici durumlar için: oyunu kapat, 10 dk bekle, baştan aç |
| `SWITCH` | Sıradaki hesaba geçer (bkz. [7.11](#711-hesap-değiştirme)); hepsi tükendiyse not bırakıp durur |
| `STOP` | Durma nedenini ve özeti yazar |

Başarılı her saldırı hata ve soğuma sayaçlarını sıfırlar.

Ordu eğitimi için bir durum yoktur: güncel sürümde ordu sınırsız ve saldırıdan sonra anında doluyor.

---

## 6. Bir saldırının adım adım akışı

```
home ─Savaş─▶ attack_menu ─Eşleşme Bul─▶ army_attack ─Saldır!─▶ searching ─▶ scouting ◀──────┐
                                                                               │             │ altın+iksir < eşik:
                                                                               │             └─ İleri (1.700 altın)
                                                                               ▼
                         Sinsi Goblinleri dört kenara bırak ─▶ battle ─(ganimet 6 sn değişmedi)─▶ Teslim Ol
                         ─▶ surrender_confirm ─Tamam─▶ battle_result ─Eve Dön─▶ home ─▶ (tekrar)
```

| # | Ekran | Bot neye bakıyor | Ne yapıyor |
|---|---|---|---|
| 1 | `home` | Köydeki altın/iksir/kara (önce) | **Savaş** |
| 2 | `attack_menu` | — | **Eşleşme Bul** |
| 3 | `army_attack` | Yeşil "Saldır!" düğmesi | **Saldır!** |
| 4 | `searching` | "Rakip aranıyor..." bulutları | Bekler |
| 5 | `scouting` | Sol üstteki ganimet (iki karede aynı okunmalı) | Eşiğin altındaysa **İleri**, üstündeyse 6. adım |
| 6 | `scouting` | İnce kırmızı sınır çizgisi, birlik çubuğundaki kartlar (şablonla) | Goblin kartını seçer, dört kenara rastgele bırakır; sonra kahramanları aynı yere bırakıp özelliklerini kullanır |
| 7 | `battle` | — | Her şey bırakıldıktan 7–10 sn sonra (rastgele) **Teslim Ol** |
| 8 | `surrender_confirm` | "Teslim olalım mı?" | **Tamam** |
| 9 | `battle_result` | "Kazancın" (3 kare aynı okununca karar; en fazla 6 kare) | **Eve Dön** |
| 10 | `reward_chest` / `reward_item` / `reward_choice` | (bazen) ödül sandığı ya da ödül seçme kartları | **Dokun!** / **Devam et** / başparmaklı kart |
| 10b | `star_bonus` | (günde bir kez, ilk 5 yıldızdan sonra) "Yıldız Bonusu alındı!" | **Al**, sonra sandık ve **Devam et** |
| 11 | `home` | Köydeki kaynaklar (sonra): gerçekten ne eklendi | Kazancı terminale yazar (✔ satırı), başa döner |

Bot her dokunuştan sonra beklenen ekranın **gerçekten açıldığını görür**. Görmezse aynı adımı en fazla 3 kez dener,
sonra kurtarma merdivenine geçer.

---

## 7. Ayrıntılar

### 7.1 Ekran tanıma

Her ekran, üzerinde görünmesi gereken 1-3 "çapa" (düğme ya da yazı şablonu) ile tanınır. Kurallar
`data/screens.yaml`'dadır:
- `all_of`: hepsi görünmeli;
- `any_of`: en az biri görünmeli;
- `priority`: birden fazla ekran tutarsa büyük olan kazanır, çünkü pencereler birbirinin üstüne açılır.

| Ekran | Çapalar | Öncelik | Botun tepkisi |
|---|---|---|---|
| `home` | Savaş + İnşa Et | 0 | Gezinme başlangıcı |
| `attack_menu` | "Çok Oyunculu" sekmesi + Orduyu Düzenle | 10 | Eşleşme Bul (ya da BACK) |
| `army_panel` | X + ("Ordum" ya da "Kaydedilen Setler") | 20 | X |
| `army_attack` | X + yeşil "Saldır!" | 25 | Saldır! |
| `searching` | "Rakip aranıyor..." | 5 | Bekle |
| `scouting` | İleri + Savaşı Bitir | 10 | Ganimeti oku → İleri ya da saldır |
| `battle` | "Toplam Hasar" + (Savaşı Bitir ya da Teslim Ol) | 10 | Kalan ganimeti izle |
| `surrender_confirm` | Tamam + ("Teslim olalım mı?" ya da "Savaşı bitirelim mi?") | 30 | Tamam |
| `battle_result` | Eve Dön + "Kazancın" | 20 | Kazancı oku → Eve Dön |
| `reward_chest` | "Dokun!" ya da sandık görseli | 15 | Sandığa dokun (4 kez; sandık şablonla bulunur, bulunamazsa "Dokun!" yazısına göre) |
| `reward_item` | Devam et | 20 | Devam et |
| `reward_choice` | "Bir ödül seç!" yazısı (savaşta da açılır) | 16 | Başparmaklı karta dokun; birden fazlaysa rastgele biri |
| `connection_lost` | "Bağlantı koptu" | 35 | TEKRAR DENE (kurtarma başına bir kez); düzelmezse soğuma |
| `supercell_logo`, `loading` | Logo, "Yükleniyor" | 0 | Bekle |
| `play_downloading` | Google Play indirme logosu | 30 | Bekle |
| `play_update` | "Güncelleme var" | 30 | **Dur**, haber ver (dokunmaz) |
| `ld_ad` | LDPlayer "Top Up" reklamı | 40 | Yalnızca BACK (reklama asla dokunmaz) |
| `unknown` | Hiçbir kural tutmadı | — | Kurtarma merdiveni |

**Doğruluk ve hız:**
- `tests/fixtures/screens/` altındaki gerçek ekranların hepsi doğru tanınıyor.
- Doğru ekranın çapaları 0,91–1,00 skor alıyor, yanlış kuralların çapaları en fazla 0,50'de kalıyor. Eşikler 0,75 ile
  0,85 arasında.
- Bir kare ~31 ms'de sınıflandırılıyor.

### 7.2 Gezinme

Ekranlar bir grafın düğümleri, düğmeler kenarlarıdır (`orchestration/navigator.py`). `goto(hedef)`:
- en kısa yolu bulur;
- her adımdan sonra hedef ekranın açıldığını doğrular;
- tutmazsa en fazla 3 kez dener.

Savaş ekranlarının herhangi birinden köye dönebilir:
- birlik bırakılmışsa teslim olur (çalınan ganimet korunur);
- bırakılmamışsa "Savaşı Bitir" ile kalkanı bozmadan çıkar.

"İleri"den sonra keşif ekranı bulut geçişinde bir an tanımsız görünüp eski üs gibi geri gelebilir. Eski üssü yeni
sanmamak için bot, arama bulutlarını ya da art arda 3 farklı kareyi bekler.

### 7.3 Kurtarma merdiveni

`orchestration/recovery.py`. Beklenmeyen bir ekranda sırayla:

1. Bilinen bir oyun ekranındaysak bitti.
2. Logo, yükleme ya da Play indirmesi: bekle. `bot.boot_timeout_s` (120 sn) aşılırsa oyunu yeniden başlat.
3. Play "Güncelleme var": **dokunmadan dur** ve haber ver. Oyunu elle güncelleyip botu yeniden başlatın.
4. LDPlayer reklamı: BACK (en fazla `max_back_presses`; tanımsız ekran BACK'lerinden ayrı sayılır). Kapanmazsa dur.
5. Ödül sandığı, ödül seçme kartları ya da "Bağlantı koptu": izinli düğmeye dokun. Ödül seçiminde köşesinde
   başparmak olan (önerilen) karta dokunulur; birden fazla başparmak varsa biri rastgele seçilir.
   - Ekran üstteki "Bir ödül seç!" yazısından tanınır. Bu ekran savaşın ortasında da (Teslim Ol'dan sonra)
     açılabilir; savaş döngüsü de aynı şekilde karta dokunur.
   - Şablon yalnızca başparmaktır; ödüller (kil, altın, birlik ...) her seferinde değişebilir ve şablonda yoktur.
     Kartların yeri ve sayısı da sabit değildir: başparmak ekranın her yerinde aranır, dokunulan nokta bulunduğu
     kartın ortasıdır.
   - Kartlar sırayla açılır: ekran görüldükten sonra 0,8–1,2 sn beklenir, sonra bütün başparmaklar aranır.
   - Başparmak büyüyüp küçülerek oynar; bu yüzden %88–%112 arası 9 boyutta aranır.
   - 3 dokunuşta ekran kapanmazsa ya da başparmak ~15 sn bulunamazsa bot soğumaya geçer (savaşta ise ekranın
     süresinin dolmasını bekler).
   - "Yıldız Bonusu alındı!" (günün ilk 5 yıldızından sonra köyde açılır): başlığından tanınır, yeşil **Al**'a
     dokunulur; ardından gelen sandık ve "Devam et" yukarıdaki gibi geçer. Pencere köyün ortasında durur, soldaki
     Savaş düğmesi arkada görünür kalır: bu yüzden ekran köyden önce gelir (öncelik 34), yoksa Savaş'a boşuna
     dokunulur. 3 dokunuşta kapanmazsa soğuma.
   - TEKRAR DENE kurtarma başına yalnızca bir kez denenir;
   düzelmezse bot durmaz, `COOLDOWN`'a geçer (oyunu kapatır, 10 dk bekler, yeniden dener).
6. Tanımsız ekran:
   - oyun ön planda değilse başlat;
   - önce `unknown_grace_s` (4 sn) bekle, çünkü menü animasyonları kısa süre tanımsız görünür;
   - BACK dene (en fazla 2), sonra oyunu yeniden başlat (en fazla 2).
7. Hâlâ olmuyorsa `COOLDOWN`: oyunu kapat, 10 dk bekle, baştan aç. 4 soğumadan sonra da sürüyorsa dur.

### 7.4 Ganimet okuma (OCR)

Tesseract kullanılmaz. Oyunun kalın, kenarlıklı yazı tipine özel küçük bir okuyucu var (`perception/digits.py`):

1. Sayının bulunduğu bölge (`perception/hud.py`) renk maskesiyle ayrılır: rakamlar arka plandan.
2. Maske bağlı bileşenlere, yani tek tek rakamlara bölünür.
3. Her rakam 16×16'ya küçültülür.
4. `assets/digits/<rakam>/` içindeki etiketli örneklerle karşılaştırılır ve en benzeyen rakam seçilir (en yakın
   komşu).

Ganimet rakamlarının rengi duruma göre değişiyor: etkinlikte hepsi sarı, normalde altın sarımsı, iksir pembemsi. Bu
yüzden iki maske (sarı, soluk) denenir ve en çok rakam okuyan güvenli sonuç seçilir.

| Nerede | Nasıl güvence altına alınır |
|---|---|
| Keşif ekranı | Değer ardışık iki karede aynı okunmalı. Güven `min_read_confidence` (0,75) altındaysa saldırılmaz |
| Sonuç ekranı | Parıltı animasyonu bazı kareleri bozar. Aynı sayı 3 karede okununca karar verilir, olmazsa 6 karenin oylaması |
| Köy | Saldırıdan önce ve sonra okunur. Aradaki fark "depoya giren" ganimettir |

Okunan kazanç, köydeki kaynak farkıyla (arama ücretleri düşülünce) birebir tutuyor.

### 7.5 Saldırı kararı

- **Saldırı:** keşifte altın + iksir ≥ `attack.min_gold_elixir` (1.000.000) ise saldırılır. Kara iksir karara girmez
  (`min_dark: 0`).
- **İleri:** eşiğin altındaysa İleri denir. Her biri 1.700 altın tutar.
- **Arama sınırı:** `max_next` (60) aramada uygun üs çıkmazsa köye dönülür ve yeniden aranır.
- **Altın rezervi:** kendi altını `min_gold_reserve` (100.000) altına düşerse bot durur.

Pratikte saldırı başına ortalama 1,5-2 arama yetiyor.

### 7.6 Konuşlandırma: dört kenara rastgele

Kod: `brain/deploy.py`, `perception/deploy_zone.py`.

Keşif ekranı (1280×720). ▓ bölgeler, botun dokunmadığı arayüz alanlarıdır:

```
┌──────────────────────────────────────────────────────────────────────────────────┐
│ ▓ rakip adı + ganimet ▓            ▓ sayaç ▓                ▓ kendi kaynaklarımız ▓│
│                                      ╱╲                                          │
│                      SOL ÜST       ╱    ╲       SAĞ ÜST                          │
│                    kenarı ·  ·  ·╱        ╲·  ·  ·  kenarı                       │
│                               ╱    ÜS      ╲         (· = rastgele bırakma       │
│                              ╲  (kırmızı    ╱            noktaları, kırmızı      │
│                    SOL ALT  ·  ╲  sınırın  ╱ ·  SAĞ ALT  çizginin hemen dışında) │
│                    kenarı       ╲ içi)   ╱      kenarı                           │
│ ▓ Savaşı Bitir ▓ Orduyu G. ▓ Kahramanı G.▓╲╱                    ▓▓ İleri ▓▓      │
│ ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓ birlik çubuğu (goblin kartı ilk sırada) ▓▓▓▓▓▓▓▓▓▓▓▓▓ │
└──────────────────────────────────────────────────────────────────────────────────┘
```

**1. Sayıyı okuma ve kartı seçme**
- Goblin kartındaki sayı (ör. x100) kart **seçilmeden** okunur. Seçili kartın çerçevesi rakamların üstünü keser.
- Sonra kart seçilir ve kalkma animasyonunun bitmesi beklenir.

**2. Kırmızı sınır çizgisi**

Oyun, birlik bırakılamayan bölgenin dış sınırını ince kırmızı bir çizgiyle çizer.
- `DeployZone` bu çizgiyi keşif karesinde bulur ve haritanın merkezinden 180 yönün her birinde sınırın uzaklığını
  çıkarır.
- Çizginin göründüğü yönlerde hata medyanı +1 px.
- Çizgi her yönde görünmez; Aralık güncellemesinden önce tipik olarak yönlerin %30-60'ında görünüyordu.
- **Üssün içinde kalan "çizgi" yok sayılır.** Kaba eşkenar dörtgenin 0,9 katından içeride görülen çizgi gerçek
  sınır değildir: yüksek seviye kırmızımsı/turuncu surlar da ince ve izometrik olduğu için çizgi sanılabiliyor.
  2026-12-11'de boş dokunuşların çoğu buydu. Gerçek sınır, sorunsuz saldırıların %99'unda 0,92 katın
  dışındaydı.
- Çizgi yönlerin %20'sinden azında görünürse yok sayılır ve kaba bir eşkenar dörtgen sınır kullanılır. 2026-12-11
  canlı koşusunda zayıf çizgiyle (%10-17) atılan saldırılar kaba sınırdan kötü çıktı (5-12 boş grup).
- Aralık 2026 güncellemesinden sonra çizgi soluk, turuncu ve kesik kesik çiziliyor. Çoğu üste artık bulunamıyor;
  bot o zaman kaba sınırla çalışıyor (genelde 1 boş grup, 10-12 sn).

**3. Dört kenar ve paylar**
- Haritanın dört kenarı vardır: sağ üst, sağ alt, sol alt, sol üst.
- Her kenar goblinlerin **dörtte birini** alır. Kenarların sırası her saldırıda rastgele karışır.
- Alt kenarların bir kısmı arayüzün altında kalır; yalnızca görünen kısım kullanılır.
- Bir kenarın hiç dokunulabilir yeri yoksa goblinler kalan kenarlara bölünür.

**4. Her dokunuşun yeri**

Kenarın açı aralığında rastgele bir açı seçilir. O yöndeki uzaklık şöyle hesaplanır:

| Durum | Uzaklık |
|---|---|
| Çizgi o yönde görünüyor | çizgi + 12 px |
| Çizgi görünmüyor | tahmin + 40 px, ama en az eşkenar dörtgenin 1,22 katı (2026-12-11'de boş dokunuşlar 1,10-1,24 katındaydı) |
| Her durumda | üstüne 0-24 px rastgele derinlik |

Nokta şu durumlarda yeniden çekilir:
- arayüze ya da ekran dışına düşerse (şekildeki ▓ bölgeler);
- **kenarda çizgi yeterince görünüyorsa** (açıların %10'u) ve nokta çizginin görünmediği bir yöndeyse. Köşelerde
  tahmin sınırın içinde kalabiliyordu;
- **görülen çizgilerin dış zarfının 20 px'ten fazla içine düşerse.** Üssün içindeki kırmızımsı bir bina çizgi
  sanılırsa nokta içeri düşüyordu.

**5. Dokunma ve kontrol**
- Dokunuşlar gruplar hâlinde yapılır. Süreler ve grup boyu sabit değildir; her dokunuşta ya da grupta aralıktan
  rastgele seçilir:
  - grup boyu 8–12 goblin (`deploy_chunk`);
  - iki dokunuş arası 0,03–0,06 sn (`deploy_tap_gap_s`);
  - her gruptan sonra 0,2–0,35 sn (`deploy_group_s`);
  - basılı tutma 20–35 ms (`deploy_press_ms`); menü düğmelerinde bu 40–90 ms'dir.
- Birlik çubuğundaki karta (goblin ya da kahraman) her dokunuş, kartın ortasının ±10 px çevresinde rastgele bir
  noktaya yapılır (`card_spread_px`).
- Her gruptan sonra karttaki sayacın **görüntüsünün değişip değişmediğine** bakılır. Maske farkı değişimde ~200 px,
  değişim yokken 0-2 px'tir. Küçük sayaç rakamlarını OCR ile okumak güvenilir değildi.
- Grup **hiç** birlik bırakmadıysa o kenar yasak bölgeye dokunuyordur. Kenar 30 px dışarı kayar ve payını geri alır.
- Ayrıca başka kenarlarda birlik çıkan derinliğe (eşkenar dörtgen oranı olarak) atlar; üs kabaca simetrik olduğu
  için 30 px'lik adımlarla sürünmek gerekmez.
- Birlik çıkana kadar o kenarda daha küçük, 3–5'lik deneme gruplarıyla dokunulur (`deploy_probe_chunk`); böylece
  boşa giden dokunuş azalır. Paylar bitip kart hâlâ boşalmadıysa kalanlar 2–4'lük gruplarla bırakılır
  (`deploy_tail_chunk`).
- Karta dokunduktan sonra 0,2–0,3 sn beklenir, seçim oturana kadar 0,1–0,15 sn aralıklarla bakılır.
- 5 kez üst üste boş kalan kenar bırakılır; kalan payı diğer kenarlara geçer.
- Hiçbir nokta eşkenar dörtgenin 1,5 katından dışarı çıkmaz: orası haritanın dışıdır, dokunuş boşa gider.

**6. Ek turlar**

Bir grubun yalnızca bir kısmı yasak bölgeye düştüyse bu fark edilemez. Paylar bitip kart hâlâ boşalmadıysa:
- her ek turda **bütün kenarlar** 30 px dışarı kayar;
- her kenara üçer dokunulur. Böylece kart boşaldıktan sonra sıradaki karta (kuşatma makinesi, kahraman, büyü)
  fazladan dokunulmaz.

**7. Bitiş**
- Kart griye dönünce bitti: ortalama doygunluk < 18 (dolu kartta ~110).
- Toplam dokunuş, goblin sayısının iki katını geçmez.

**8. Kahramanlar**
- Kartlar birlik çubuğunda **şablonla** bulunur (`perception/troop_bar.py`): `troop.sneaky_goblin` ve `hero.*`
  şablonları kartın yüzünden kesildi; seviye, ekipman simgesi ve sayaç hesaba göre değiştiği için dışarıda kaldı.
  Seçili kart ~%8 büyüdüğü için her şablon iki ölçekte aranır. Kart sırası ve yeri sabit değildir.
- Goblinler bitince kahramanlar **aynı yere** bırakılır: goblinlerin çıkabildiği noktalardan rastgele biri seçilir,
  her kahraman onun **±10 px** çevresinde rastgele bir noktaya konur.
- Kahraman kartına dokunulunca kart seçili görünene (ince beyaz çerçeve, sol ve sağ kenarda) ve animasyon bitene
  kadar beklenir. Bırakıldığı, seçimin kalkması **ve** kart görüntüsünün belirgin değişmesinden anlaşılır (canlıda
  bırakılınca fark 110-137, yalnızca seçim animasyonu ~35). Tutmazsa yeni rastgele bir yer seçilir, kalan
  kahramanlar da oraya bırakılır; kahraman başına en fazla 3 deneme.
- Teşhis için `COCGANIMETBOTU_SNAPSHOTS=<klasör>` verilirse kahraman seçme/bırakma anlarının ve ödül seçim ekranının kareleri o klasöre
  yazılır. Karelerde rakip adı görünür: proje dışında bir klasör verin.
- Hepsi bırakılınca 0,8–1,4 sn (rastgele) sonra her kahramanın kartına **bir kez** dokunulur: özelliği kullanılır.
- Kahraman bulunamazsa ya da bırakılamazsa yalnızca uyarı verilir, saldırı sürer. Şablonlar şu an Minyon Prensi,
  Ejder Dük, Büyük Muhafız ve Kraliyet Şampiyonu için var; başka bir kahraman ya da kostüm için kartın yüzünden
  `hero.<ad>` adıyla şablon eklemek yeter (`cocganimetbotu template`).

**Tipik sonuç:**

| | Çizgi iyi görünürken (6 Aralık) | Çizgi görünmezken (11 Aralık, kaba sınır) |
|---|---|---|
| Dokunuş | ~110, dört kenara 25-29'ar | ~145 |
| Boş grup | 0-2 | 1-3 |
| Süre | 12-15 sn | 11-15 sn |

Sabit nokta ya da sabit açı yoktur; her saldırıda bütün noktalar farklıdır. Zamanlama ise rastgele değildir:
goblinler oyunun kabul ettiği en hızlı şekilde bırakılır.

### 7.7 Savaşı bitirme

Bütün goblinler ve kahramanlar bırakılıp özellikler kullanıldıktan sonra **7–10 sn arası rastgele** bir süre
beklenir ve savaş bitirilir (`end_after_deploy_s: [7, 10]`); süre her saldırıda yeniden seçilir. Savaş bir şekilde 185 sn'yi bulursa
(`max_battle_s`) beklemeden bitirilir.

Bitirmek için Teslim Ol → Tamam yapılır. Teslim olmak çalınan ganimeti korur. Eskiden kalan ganimet izlenip
6 sn değişmeyince bitiriliyordu; o eşiğin geçmişi [10.4](#104-savaş-bitirme-eşiği-20-sn--8-sn--6-sn)'te.

### 7.8 Depolar dolu, altın rezervi

- **Depolar dolu:** depo doluysa çalınan ganimet köye eklenmez, fazlası kaybolur. Bot bunu sonuç ekranındaki kazancı
  köydeki gerçek artışla karşılaştırarak anlar. Altın ve iksir art arda `stop_when_full_attacks` (2) saldırıda
  eklenmezse "depolar dolu" deyip durur.
- **Altın rezervi:** her arama ve İleri altın harcar. Altın `min_gold_reserve` altına inerse bot durur.
- **Goblin bırakılamadı:** kart boşsa ya da hiçbir dokunuş birlik bırakmadıysa saldırı sayılmaz. Art arda 3 kez olursa
  bot durur; yoksa her denemede boşuna arama ücreti öderdi.

### 7.9 Video akışı ve dokunma

- **Görüntü:** scrcpy sunucusu emülatörde çalışır ve ekranı H.264 olarak akıtır (59 FPS). Bot en son kareyi her an
  hazır tutar.
- **Dokunma:** aynı bağlantının kontrol kanalından gönderilir (13,7 dokunuş/sn, 0 px sapma).
- **Yedekler:** `adb screencap` (~2 FPS) ve `adb input` (~7 dokunuş/sn) var, ama yavaşlar.
- **Kopma:** scrcpy sunucusu bazen kapanıyor (11 Aralık'ta 3 kez). Kare alma ve goblin bırakma `BotContext` üzerinden
  gider; akış koparsa bir kez yeniden başlatılıp aynı işlem tekrarlanır. Eskiden konuşlandırma sırasındaki kopma
  saldırıyı hataya düşürüyordu.

### 7.10 İzinli dokunuşlar

Bot düğme olarak **yalnızca** `bot.tap_allowlist` listesindekilere dokunabilir. Listede olmayan bir düğmeye dokunma
girişimi `TapNotAllowed` hatasıyla botu durdurur.

| Ne | Düğmeler (çapa adı) |
|---|---|
| Menüler | Savaş (`home.attack_button`), Orduyu Düzenle (`attack.army_button`), X (`common.close_x`) |
| Arama | Eşleşme Bul (`attack.find_match`), Saldır! (`army.start_attack_button`), İleri (`scout.next_button`, 1.700 altın) |
| Savaş | Savaşı Bitir (`battle.end_button`), Teslim Ol (`battle.surrender_button`), Tamam (`dialog.ok_button`), Eve Dön (`result.return_home`) |
| Ödül | Sandık "Dokun!" (`reward.chest`), "Devam et" (`reward.continue_button`), ödül seçiminde başparmaklı kart (`reward.recommended`), "Yıldız Bonusu alındı!" penceresinde **Al** (`popup.star_bonus_claim`) |
| Bağlantı | "Bağlantı koptu" penceresinde TEKRAR DENE (`dialog.retry_button`, kurtarma başına bir kez) |
| Hesap değiştirme | Profil (`home.profile_button_a/_b/_c`: bilinen her köy görünümünün kendi şablonu, seviye yıldızı ve bildirim rozetinin çıktığı köşe maskeli; hiçbiri tutmazsa yalnızca çerçeveye bakan `home.profile_button`), Ayarlar sekmesi (`profile.settings_tab`, yazısıyla), değiştir (`settings.switch_button`), listeyi kaydırma (`account_list.scroll`, liste bölgesinde her seferinde rastgele hat ve süre), hesap satırı (`account.*`, yalnızca bot'un listede bulduğu hesaplar) |
| Pencere kapatma | Kırmızı X (`popup.close_x`, `popup.close_x_info`, `profile.close_x`), liste X'i (`account_list.close_x`), "Tekrar hoş geldin" Tamam (`popup.welcome_ok`) |

Bunlara ek olarak:
- BACK tuşu kullanılır;
- savaş alanına goblin bırakma dokunuşları yapılır;
- birlik çubuğunda şablonla bulunan Sinsi Goblin ve kahraman kartlarına dokunulur.

Saldırmak kalkanı bozar; bu kullanıcı onayıyla kabul edildi.

**Bilerek listede olmayanlar:**
- satın alma ve elmaslı her düğme;
- "Kaydol!" (kupalı savaş);
- kaynak toplama ve yükseltme;
- "Orduyu/Kahramanı Güçlendir";
- tekrar oynatma kaydı;
- LDPlayer reklamı (yalnızca BACK);
- Google Play güncellemesi (bot durur, haber verir).

**Ordu:** yalnızca Sinsi Goblin. Kahraman, büyü, kuşatma makinesi ve klan kalesi kullanılmaz.

### 7.11 Hesap değiştirme

Aynı oyunda birden fazla hesap (Supercell ID) varsa bot, dolan hesaptan sıradakine kendisi geçer
(`accounts` ayarları, `orchestration/accounts.py`).

**Kural:**
- Köyde sağ üstteki **altın VEYA iksir ≥ 20M** (`accounts.switch_at`) ise sıradaki hesaba geçilir. Değer her
  saldırıdan önce, iki karede aynı okununca karara bağlanır; okunamazsa hesap değiştirilmez.
- Girilen hesap da 20M'nin üstündeyse yine geçilir.
- Depolar dolu (çalınan ganimet köye eklenmiyor), altın rezervi bitti ya da goblin bırakılamıyorsa o hesap da
  "tükendi" sayılır ve geçilir (`switch_on_storage_full: false` ise depolar dolunca eskisi gibi durulur).
- **Bütün hesaplar tükenince** `notlar/`'a hangi hesabın neden tükendiği yazılır ve bot kapanır.

**Yol:** köy → sol üstteki profil → (pencere başka sekmede açılırsa) **Ayarlar** → mavi **değiştir** düğmesi →
**ID DEĞİŞTİR** listesi → hesap adı (görünmüyorsa liste sonuna kadar aşağı, bulunamazsa en üste kadar yukarı kaydırılır; hesap sayısı sınırı yok) → Supercell logosu ve yükleme → "Tekrar hoş
geldin" (Tamam) ve duyuru pencereleri (X) → köy.

- **Hesaplar hiçbir dosyaya elle yazılmaz.** Bot listeyi gezerek satırları herkeste aynı olan "Belediye Binası:"
  yazısından bulur, her satırın ad yazısını görüntü olarak keser ve hesapları bu görüntülerle tanır. Görüntüler
  `hesaplar/` klasörüne (`accounts.store`, **git'e girmez**) `hesap1.png`, `hesap2.png`... olarak yazılır; loglarda
  ve `notlar/`'da hesaplar yalnızca bu sıra adlarıyla anılır. "DİĞER KİMLİKLER" bölümünün altındaki satırlar
  alınmaz. Listede ikiden az hesap bulunursa hesap değiştirme kapanır ve bot tek hesapla devam eder.
- **Açılış soruları** (`cocganimetbotu farm`):
  1. *"Kayıtlı N hesap var. Hesap listesi yeniden okunsun mu?"* (varsayılan **hayır**). Hayır: `hesaplar/`'daki
     kayıtlı hesaplar kullanılır, liste boşuna gezilmez. Hesap ekleyip çıkardıysan **evet** de. Kayıt yoksa
     sorulmaz, liste okunur. Kayıtlı bir hesap listede artık yoksa bot onu atlar ve notlara "hesaplar yeniden
     okunmalı" yazar.
  2. *"Şu an oyunda açık olan hesap, ID DEĞİŞTİR listesinde kaçıncı?"* (0: bilmiyorum). Oyun, listede açık olan
     hesabı işaretlemez; bot hangi hesapta olduğunu bu cevaptan ve kendi geçişlerinden bilir. Bilinmiyorsa ilk
     geçiş listedeki ilk hesaba yapılır (o zaten açıksa boşuna yeniden yüklenir, zararı yok).

  Sorular seçenekle de cevaplanabilir, o zaman sorulmaz: `--tara` / `--tarama` ve `--aktif 3`. Terminal
  etkileşimli değilse (zamanlanmış görev) sorulmaz: kayıtlı hesaplar kullanılır, açık hesap bilinmiyor sayılır.
- Her hesabın ordusunda **Sinsi Goblin** olmalı (kartın yeri önemli değil); birlik çubuğunda bulunamazsa bot köye
  döner, hata notu yazar ve o hesabı tükenmiş sayıp sıradakine geçer.

**Bilinen sınır:** bir hesaba ilk kez girildiğinde oyun bazen konuşan karakterli bir **öğretici** açar (örneğin
yeni etkinlik tanıtımı). Bot bu ekranları tanımaz: BACK ve yeniden başlatmayı dener, olmazsa soğumaya geçer ve
sonunda durur. Yeni bir etkinlik başladığında her hesaba bir kez elle girip öğreticiyi geçmek bunu önler.

### 7.12 Hesap verileri (`hesap_verileri/`)

`farm` her hesap için ayrı bir klasöre, oyunun sunucusunun o hesap hakkında görebileceği her şeyi yazar:

```
hesap_verileri/
├── index.html                 hesapların karşılaştırması (saldırı, aktif süre, ganimet)
├── hesap1/
│   ├── olaylar/2026-12-23.jsonl   her satır bir olay (aşağıda)
│   └── rapor.html                 grafikli rapor
└── hesap2/ ...
```

| Olay (`k`) | Ne zaman | İçinde |
|---|---|---|
| `oturum_basladi` / `oturum_bitti` | Oyun bu hesapta açıldı / hesap değişti, soğuma, bot durdu | neden, süre |
| `dokunus` | Her dokunuş | tür (`dugme`, `nokta`, `kart`, `goblin`, `kahraman`), ad, x, y (1280×720), basılı tutma ms |
| `surukleme`, `tus` | Liste kaydırma, BACK | başlangıç/bitiş noktası, süre |
| `ekran` | Ekran değişti | yeni ve önceki ekran |
| `saldiri` | Her saldırı (sayılmayanlar da) | arama sayısı ve süresi, konuşlandırma/savaş/toplam süre, goblin sayısı, kenarlara dokunuş, boş grup, kahramanlar (bulunan/bırakılan/bırakılamayan/özellik), ganimet, bitiş nedeni |
| `koy` | Her köye dönüşte (hesap değiştirme açıkken) | altın, iksir, kara iksir, okuma güveni |
| `hesap_tukendi`, `hesap_degisimi` | 20M / depo dolu / altın bitti; geçiş | neden, kaynaklar; eski → yeni hesap, süre |
| `hata`, `soguma`, `akis_koptu`, `oyun_acildi` | Sorunlar | mesaj |

Rapor (`rapor.html`, tarayıcıda açılır; `index.html` bütün hesapların toplamı) grafiklerle gösterir:

- **Haftalık (son 7 gün):** günlük kazanılan altın+iksir (gruplu sütun) ve kara iksir, oyunun açık kaldığı süre,
  gün × saat ısı haritası (hangi saatte kaç dakika açık), günlük saldırı, saatte altın+iksir (verim), günlük
  dokunuş ve hata; haftalara göre toplam tablosu.
- **Goblin haritası:** oyun ekranı boyutunda (1280×720) dikdörtgen; her goblin dokunuşu kendi pikselinde
  (koyu = aynı yere çok dokunuş), kahramanların bırakıldığı yerler, haritanın kaba sınırı ve dokunulmayan arayüz
  bölgeleri. Yanında kenarlara göre dağılım, kahramanların bırakılma oranı, saldırı başına goblin.
- **Düğmeler ve kartlar şablonun üstünde:** her düğmenin / birlik kartının şablon resmi büyütülür, dokunulan her
  nokta üstüne işaretlenir (ortası ve ±10 px alan çizili); ortadan ortalama ve en çok kayma.
- **Kaydırmalar:** ekran üstünde her kaydırmanın başlangıcı ve oku.
- **Zamanlama:** basılı tutma süreleri, iki goblin / iki düğme dokunuşu arası, saatlere göre dokunuş.
- **Saldırılar:** aşama süreleri tablosu, saldırı başına süre, iki saldırı arası, arama sayısı, saldırı başına
  ganimet, köydeki kaynakların değişimi, savaşın bitme nedeni.
- **Oturumlar, ekranlarda geçen süre, hesap değişimleri, hatalar.**

Her grafiğin altında sayıların tablosu vardır; fare grafiğin üstüne gelince değerler görünür.

- Raporlar koşu bitince (Ctrl+C dahil) koşuda kullanılan hesaplar için yeniden yazılır; istendiğinde
  `cocganimetbotu report` (hepsi) ya da `cocganimetbotu report hesap3`.
- Açılışta açık hesap bilinmiyorsa (`--aktif 0`) ilk olaylar `bilinmeyen_hesap/` klasörüne gider.
- Kapatmak için: `telemetry.enabled: false` (`config/local.yaml`).
- Klasör git'e girmez; hesaplar yalnızca bot'un verdiği `hesapN` adlarıyla anılır.

---

## 8. Ayarlar

Dosya: `config/default.yaml`. Değiştirmek için aynı anahtarları `config/local.yaml`'a yazın (bkz. 4.3). Yanlış
yazılmış bir anahtar başlangıçta hata verir, sessizce yok sayılmaz.

**`attack:` — saldırı kararları**

| Anahtar | Varsayılan | Anlamı |
|---|---|---|
| `min_gold_elixir` | 1000000 | Keşifte altın+iksir en az bu kadarsa saldırılır (`--threshold` ile de verilir) |
| `min_dark` | 0 | Kara iksir için alt sınır (0: bakılmaz) |
| `max_next` | 60 | Bir aramada en fazla kaç kez İleri denir; aşılırsa köye dönülür |
| `min_gold_reserve` | 100000 | Kendi altın bunun altına inerse bot durur (her arama ve İleri altın harcar) |
| `min_read_confidence` | 0.75 | Keşif ganimeti bu güvenden düşük okunursa saldırılmaz |
| `end_after_deploy_s` | [7, 10] | Bütün goblinler ve kahramanlar bırakıldıktan sonra bu aralıktan rastgele bir süre (sn) beklenip teslim olunur |
| `max_battle_s` | 185 | Savaş en fazla bu kadar sürer |
| `stop_when_full_attacks` | 2 | Altın ve iksir art arda bu kadar saldırıda köye eklenmezse (depolar dolu) durulur; 0: kapalı |
| `deploy_press_ms` | [20, 35] | Goblin bırakma dokunuşunun basılı kalma süresi (ms), her dokunuşta rastgele |
| `deploy_tap_gap_s` | [0.03, 0.06] | İki goblin dokunuşu arası (sn) |
| `deploy_group_s` | [0.2, 0.35] | Her goblin grubundan sonra bekleme (sn) |
| `deploy_chunk` | [8, 12] | Bir gruptaki goblin dokunuşu |
| `deploy_probe_chunk` | [3, 5] | Kenarda birlik çıkmazken deneme grubu |
| `deploy_tail_chunk` | [2, 4] | Paylar bitip kart boşalmadıysa kalan gruplar |
| `hero_settle_s` | [0.5, 0.8] | Kahraman bırakıldıktan sonra kontrol öncesi bekleme (sn) |
| `ability_delay_s` | [0.8, 1.4] | Kahramanlar bırakıldıktan sonra özellikler kullanılmadan önce (sn) |
| `card_spread_px` | 10 | Birlik kartına dokunurken ortadan en fazla kayma (x ve y, px) |

**`bot:` — davranış ve güvenlik**

| Anahtar | Varsayılan | Anlamı |
|---|---|---|
| `tap_allowlist` | (13 düğme) | Dokunulabilecek düğmeler (bkz. 7.10) |
| `poll_interval_s` | 0.25 | Ekran bekleme döngüsünün aralığı |
| `transition_timeout_s` | 6 | Dokunuştan sonra beklenen ekranın gelmesi için en fazla süre |
| `boot_timeout_s` | 120 | Logo/yükleme ekranında en fazla bekleme; aşılırsa oyun yeniden başlatılır |
| `unknown_grace_s` | 4 | Tanımsız ekranda müdahale etmeden önce bekleme |
| `max_back_presses` | 2 | Kurtarmada en fazla BACK |
| `max_app_restarts` | 2 | Kurtarmada en fazla oyun yeniden başlatma |
| `tap_spread_px` | 10 | Düğmeye dokunurken ortadan en fazla kayma (x ve y, px); her dokunuşta rastgele |
| `wait_jitter` | 0.3 | Her bekleme %100–%130 arası rastgele uzar (kısalmaz: animasyonlar bitsin) |

**`device:`, `ldplayer:`, `scrcpy:` — bağlantı**

| Anahtar | Varsayılan | Anlamı |
|---|---|---|
| `device.serial` | auto | Emülatör seri no; auto: LDPlayer indeksinden bulunur |
| `device.adb_path` | auto | auto: LDPlayer'ın kendi adb.exe'si |
| `device.reference_resolution` | [1280, 720] | Bütün koordinatların ölçüldüğü çözünürlük |
| `device.capture` / `device.input` | scrcpy | Yedekleri: `screencap` / `adb` (yavaş) |
| `device.tap_jitter` | 0.004 | Cihaz düzeyindeki küçük sapma; bot düğmelerde bunun yerine `bot.tap_spread_px` kullanır, goblin noktalarına ~±2,5 px ekler |
| `ldplayer.install_dir` | C:\LDPlayer\LDPlayer9 | LDPlayer kurulum klasörü |
| `ldplayer.index` | 0 | Kaçıncı LDPlayer örneği |
| `scrcpy.max_fps` | 60 | Video akışı kare hızı |
| `scrcpy.sha256` | (sabit) | İndirilen sunucunun doğrulama özeti |

**`paths:` — klasör yerleri**

| Anahtar | Varsayılan |
|---|---|
| `runs_dir` | `runs` (yalnızca `screenshot` ve `record` yazar) |
| `templates_dir` | `assets/templates` |
| `ui_registry` | `data/ui_registry.yaml` |
| `screens` | `data/screens.yaml` |

Konuşlandırmanın iç ayarları `brain/deploy.py` içinde `GoblinDeployer`'ın parametreleridir:
- çizgi payı 12 px;
- kör pay 40 px;
- derinlik 24 px;
- grup 10 dokunuş;
- dışarı kayma 30 px.

---

## 9. Sorun giderme

| Belirti | Ne oluyor | Ne yapmalı |
|---|---|---|
| "Play güncellemesi" deyip durdu | Oyun zorunlu güncelleme istiyor; bot güncelleme düğmesine dokunmaz | Oyunu elle güncelleyin, `farm`'ı yeniden başlatın |
| "depolar dolu" deyip durdu | İki saldırıdır ganimet köye eklenmiyor | Hesabı değiştirin ya da ganimeti harcayın, sonra yeniden başlatın |
| "altın rezervi" deyip durdu | Altın 100.000'in altında; arama yapılamaz | Altın biriktirin ya da `min_gold_reserve`'ü düşürün |
| Terminalde sürekli "tanimsiz ekran, BACK deneniyor" | Oyun güncellenmiş, bir düğme değişmiş olabilir | Aşağıdaki adımlar |
| `doctor`: "scrcpy sunucusu eksik ya da bozuk" | `assets/bin/` boş | `cocganimetbotu fetch-deps` |
| `doctor`: çözünürlük uyarısı | Emülatör 1280×720 değil | Emülatörü kapatıp `cocganimetbotu emulator resolution 1280 720` |
| Günlükte sık sık `Capture/encoding error` | LDPlayer'da scrcpy'nin bilinen, zararsız uyarısı | Bir şey yapmayın; akış kendini düzeltir |
| "Bağlantı koptu" sonrası soğumaya geçti ya da durdu | TEKRAR DENE düzeltmedi; 4 soğumadan sonra da sürerse bot durur | İnternet bağlantısına bakın, yeniden başlatın |
| Yerleştirme uzun (20 sn üstü) | Sınır tahmini içeride kaldı; dokunuşların bir kısmı yasak bölgeye düştü | Bot kendini dışarı kaydırarak düzeltir. Sürekli oluyorsa `cocganimetbotu -v farm` ile boş grup ve kapsama satırlarına bakın, `cocganimetbotu screenshot` ile keşif ekranını kaydedin; oyun çizginin görünüşünü değiştirmiş olabilir |
| "hic birlik birakilamadi" (sarı ▲) | Goblin kartı boş ya da hiçbir dokunuş birlik bırakmadı. Bu saldırı sayılmaz; art arda 3 kez olursa bot durur | Ordunun Sinsi Goblin ile dolu ve ilk kartın goblin olduğunu kontrol edin |

Sürekli tanımsız ekran görülüyorsa:
1. `cocganimetbotu classify --watch 30` ile hangi ekranın tanınmadığına bakın.
2. `cocganimetbotu template AD` ile yeni şablon kırpın.
3. `pytest tests/test_screen_classifier.py` ile doğrulayın.

Ayrıntı için botu `-v` ile başlatın: `cocganimetbotu -v farm`. Her ekran skoru ve dokunuş terminalde görünür.

---

## 10. Ölçümler ve geçmiş

### 10.1 Cihaz (LDPlayer 9, Android 9, 1280×720)

| Ölçüm | Sonuç |
|---|---|
| Kare hızı (scrcpy, hareketli ekran) | 59 FPS |
| Dokunma hızı (scrcpy kontrol kanalı) | 13,7 /sn |
| Dokunma koordinat doğruluğu | 0 px sapma |
| Yedekler: `adb input` / `screencap` | 7,1 /sn / 1,8 FPS |

### 10.2 Dayanıklılık

2026-11-30 02:16-03:25 koşusu:
- 60 saldırı, 87 arama, **0 hata**.
- Depolar dolunca (31M / 31M) bot kurala göre kendisi durdu.
- OCR doğrulaması: depo dolmadan önceki 46 saldırının 42'sinde sonuç ekranı köydeki kaynak farkıyla birebir tuttu.

### 10.3 Konuşlandırma yöntemleri

| Yöntem | Saldırı | Ganimet payı (ort./medyan) | Saldırı süresi | Yerleştirme | Altın+iksir/saat |
|---|---|---|---|---|---|
| **Dört kenara rastgele (şu anki)** | 20 | %43 / %43 | **45,5 sn** | **15,6 sn** (sorunsuzlarda 14 sn) | 60,5 M |
| Sabit yönlerde 40° yay ("yayma") | 14 | %55 / %50 | 50,6 sn | 22,5 sn | 68,7 M |
| Sabit yönlerde tek nokta ("zone") | 14 | %48 / %47 | 55,6 sn | 20,2 sn | 67,0 M |

Ganimet payı, sonuç ekranındaki kazancın keşifte görülen ganimete oranıdır. Saldırı başına pay %14 ile %87 arasında
değiştiğinden 20 saldırılık farklar kesin değildir.

İlk rastgele koşuda çizgi 2 saldırıda çok az göründü (kapsama < %30). O saldırılarda yerleştirme 27-28 sn sürdü ve
kart boşalmadı. Bunun üzerine 7.6'daki korumalar ve ek turlar eklendi.

### 10.4 Savaş bitirme eşiği: 20 sn → 8 sn → 6 sn

40 saldırı 20 sn eşikle kaydedildi. Sonuç ekranı okunan 36 saldırının savaş izi (`loot_trace`) her eşik için yeniden
oynatıldı:

| Eşik | Kaçan ganimet | Saldırı süresi | Altın+iksir/saat |
|---|---|---|---|
| 4 sn | %0,6 | 44,1 sn | 61,2 M |
| 6 sn | %0 | 46,6 sn | 58,3 M |
| **8 sn** | **%0** | **48,6 sn** | **55,8 M** |
| 20 sn (eski) | – | 60,0 sn | 45,2 M |

Ganimetin yeniden aktığı en uzun anlamlı durgunluk 5,4 sn idi. Okumalar ~1,1 sn arayla yapıldığından 6 sn sınırda
kalıyordu; pay bırakmak için 8 sn seçildi. 8 sn ile yapılan sonraki canlı koşularda saatte 60-69 M altın+iksir
ölçüldü.

2026-12-11'de 8 sn ile kaydedilen 84 savaş izi yeniden oynatıldı:

| Eşik | Kaçan ganimet | Saldırı başına kazanılan süre (8 sn'ye göre) |
|---|---|---|
| 5 sn | %0,55 | ~3,4 sn |
| **6 sn** | **%0** | **~2,3 sn** |
| 7 sn | %0 | ~1,1 sn |

İki ölçümde de (36 + 84 savaş) 6 sn hiç ganimet kaçırmadı; eşik 6 sn'ye indi.

### 10.4b Saldırı eşiği: 1M kalıyor

322 keşif ve 338 saldırıdan, "eşik X olsaydı saatte ne kazanılırdı" hesaplandı. Zengin üslerde alınan pay düşüyor
(1-1,5M: %57, 1,5-2M: %45, 2M+: %36). Bu yüzden eşiği yükseltmek ek aramayı karşılamıyor: 1,0-1,4M arası aynı
(~52M/saat), 1,6M ve üstü daha kötü (2M: ~46M/saat). Eşik 1.000.000 kaldı.

### 10.4c 2026-12-11 konuşlandırma sorunu

| Koşu | Saldırı | Yerleştirme | Saldırı süresi | Boş grup | Pay | Altın+iksir/saat | Hata |
|---|---|---|---|---|---|---|---|
| Düzeltmeden önce | 46 | 30,3 sn | 72,3 sn | 6,0 | %43 | 39,0 M | 3 |
| Koşu 1 (filtre, derinliğe atlama, 25 ms) | 20 | 13,0 sn | 48,5 sn | 2,8 | %39 | 45,9 M | 0 |
| Koşu 2 (+ harita sınırı 1,5, kapsama ≥ %20) | 20 | 13,9 sn | 52,0 sn | 2,5 | %43 | 58,8 M | 0 |

Koşu 2'den sonra çizgisiz başlangıç 1,22 katına çekildi (canlıda denenmedi).

6 Aralık'ta yerleştirme 13 sn ve boş grup 0-2 idi. 11 Aralık'ta 63 saldırıda yerleştirme 25 sn'ye, saldırı
64,9 sn'ye çıktı; saldırı başına 4,4 boş grup vardı. Yerleşim görsellerinde boş dokunuşların (kırmızı X) üssün
içinde, kırmızımsı/turuncu sur çizgileri boyunca olduğu görüldü. Bot bu surları sınır çizgisi sanıyordu. Bunun
üzerine üs içi çizgi filtresi, başka kenarın derinliğine atlama, küçük deneme grupları, 25 ms dokunuş ve teşhis
kareleri eklendi.

### 10.5 Gelişim sırası

1. Cihaz katmanı: scrcpy görüntü ve dokunma, sahte cihaz.
2. Ekran tanıma, gezinme, kurtarma merdiveni.
3. Otonom ganimet döngüsü ve OCR. İlk konuşlandırma 11 sabit yönde deneme dokunuşuyla sınır buluyordu. 60 saldırılık
   dayanıklılık koşusu bu sürümle yapıldı.
4. Kırmızı sınır çizgisi okuması ("zone"). YOLO ile bina tespiti ve hedefli konuşlandırma denendi, bırakıldı (10.6).
5. CoC defteri (`coc_notlar/`, sonradan kaldırıldı). Savaş bitirme eşiği 20 sn'den 8 sn'ye indi. Kod temizliği (`dc18c0d`).
6. Sabit yönler bırakıldı. Yerine **dört kenara rastgele konuşlandırma** ve yerleşim görselleri geldi (`v1`, `v2`).
7. Ayrıntılı README. Üs içi yanlış çizgi filtresi, derinliğe atlama, 25 ms dokunuş, akış kopmasına dayanıklılık,
   savaş bitirme 6 sn (2026-12-11).
8. Sadeleştirme: bot artık hiçbir dosya yazmıyor. Günlük dosyaları, `attacks.jsonl`, CoC defteri (`coc_notlar/`),
   HTML rapor, yerleşim görselleri, teşhis kareleri ve tanımsız ekran kayıtları kaldırıldı. Yerine renkli terminal
   görünümü (başlangıç paneli, işaretli satırlar, koşu sonu tablosu) geldi.
9. Proje adı `otonom` → **CocGanimetBotu**: Python paketi `cocganimetbotu`, komut `cocganimetbotu` (2026-12-12).
   Bağlantı kopması artık botu durdurmuyor, soğumaya geçiyor. Reklamın ayrı BACK hakkı var. Goblin bırakılamayan
   saldırı sayılmıyor. README'ye videolar ve ekran görüntüleri eklendi (`docs/media/`).

### 10.6 Denenen ve bırakılanlar

Kodları git geçmişinde duruyor:
- YOLO ve hedefleme: `911b0a3`;
- sabit yönler ("zone"): `dc18c0d`.

"yayma" ve sürükleme hiç commit'lenmedi.

- **YOLO ile ganimet binası tespiti.**
  - Keşifte binalara dokunup ad etiketlerini okuyan bir "etiketleme kâhini" ile 112 üs etiketlendi ve yolo11s
    eğitildi.
  - Kesinlik 0,96, duyarlılık 0,59 çıktı; toplayıcılar ve sondajlar zayıf kaldı.
- **Hedefli konuşlandırma:** grupları depolara en yakın sınıra yöneltmek. Canlı A/B'de (20/20) sabit yönler %64,
  hedefli %59 aldı.
- **Bina başı küçük gruplar:** toplayıcı başına 3, depo başına 6 goblin. Canlı A/B'de (6/5) sabit yönler %68, küçük
  gruplar %43 aldı.
- **Sabit yönler (tek nokta / yay) ve sürükleme:**
  - Yöntem 11 sabit yöne ışın çekiyor, sınırı deneme dokunuşlarıyla buluyor ve 6 grubu oraya bırakıyordu.
  - Desen her saldırıda aynıydı ve sağa kayıktı: grupların ~%59'u sağa gidiyordu, sol alt ve sol üst neredeyse hiç
    almıyordu.
  - Yerine dört kenara rastgele bırakma geldi. Sürükleme hiç canlı denenmedi.
- **Diğerleri:**
  - ordu panelini açıp kapatan ilk döngü;
  - izometrik ızgara kalibrasyonu;
  - ölçüm (`bench`) ve `stats` komutları;
  - savaş bitirme simülasyon aracı.

  Bunların yerini ganimet döngüsü ve defter aldı.

---

## 11. Oyunla ilgili bulgular

**Menüler ve akış**
- Ayrı bir ordu düğmesi yok. "Savaş" düğmesi birleşik bir menü açar:
  - Çok Oyunculu sekmesi;
  - "Eşleşme Bul";
  - "Orduyu Düzenle".
- "Eşleşme Bul" önce yeşil "Saldır!" düğmeli ordu panelini açar. Ardından bulutlar ve 30 sn sayaçlı keşif ekranı
  gelir.
- **Ordu eğitimi gerekmiyor:** güncel sürümde ordu sınırsız ve saldırıdan sonra anında doluyor.
- BACK pencereleri birer katman kapatır. Bot köydeyken BACK'e basmaz.
- Menü animasyonları ~300 ms tanımsız kare üretir.

**Savaş ve sonuç ekranı**
- İlk birlik bırakılınca "Savaşı Bitir" düğmesi "Teslim Ol" olur ve onay ister ("Teslim olalım mı?").
- Yıldız alınmışsa "Savaşı Bitir" kalır ve "Savaşı bitirelim mi?" onayı çıkar.
- Teslim olmak çalınan ganimeti korur.
- Seçili birlik kartı beyaz çerçeve alır; boşalan kart griye döner.
- Birlik çubuğunda goblinden sonra kuşatma makinesi, kahramanlar ve büyüler var. Kart boşaldıktan sonra fazladan
  dokunmamak bu yüzden önemli.
- Keşif ekranında binaya dokunmak kırmızı alanı göstermez, bina bilgisini açar.
- Saldırıdan sonra bazen tam ekran bir ödül sandığı çıkar. 4 dokunuşta açılır, sonra "Devam et" gelir.
- Etkinlikteki "x2" pasta etiketi gösterilen ganimeti ikiye katlamaz.

**Aralık 2026 güncellemesi**
- Birlik bırakma sınırı artık soluk, turuncumsu ve **kesik kesik** çiziliyor. Çoğu üste sabit renk eşiğiyle
  bulunamıyor.
- Yüksek seviye surlar kırmızımsı/turuncu ve izometrik; eski dedektör bunları sınır çizgisi sanıp üssün içine
  dokunuyordu. 0,9 filtresi bunun için.
- Kış teması (kar, çam ağaçları) ve karanlık temalı haritalar var. Harita kenarı eşkenar dörtgenin yaklaşık 1,5
  katında; ötesine dokunmak birlik bırakmaz.
- Goblin kartı 108'den 113'e çıktı (kamp kapasitesi).

**Ekran yakalama**
- İnce kırmızı sınır çizgisi yalnızca kayıpsız ya da canlı karede görünür; JPEG renk alt örneklemesi onu siler. Bu
  yüzden çizgi testi PNG kullanır.
- LDPlayer'da scrcpy sunucusu ~10 sn'de bir `Capture/encoding error` yazar ve kendini düzeltir.

**Açılış**
- Oyun açılışında Google Play zorunlu güncelleme penceresi ve LDPlayer "Top Up" reklamı çıkabilir.

---

## 12. Testler

```powershell
.\.venv\Scripts\python.exe -m pytest                        # 253 test; 3'ü emülatör ister ve atlanır
.\.venv\Scripts\python.exe -m pytest --device               # açık emülatör gerektiren 3 test dahil
.\.venv\Scripts\python.exe -m pytest tests/test_deploy.py   # yalnızca konuşlandırma
```

- **Sahte cihaz (`FakeDevice`):** emülatör olmadan, senaryo dosyalarıyla gerçek ekran görüntülerini ve ekranlar arası
  geçişleri oynatır. Böylece emülatörsüz test edilenler:
  - uçtan uca saldırı;
  - kurtarma merdiveni;
  - soğuma.
- **Gerçek ekran görüntüleri:** algı testleri (ekran tanıma, OCR, kart durumu, kırmızı çizgi)
  `tests/fixtures/screens/` ve `tests/fixtures/zone/` üzerinde çalışır.
- **Sahte harita:** konuşlandırma testleri, merkezden belli bir uzaklığın dışının "bırakılabilir" olduğu bir harita
  kullanır. Bu haritayla doğrulananlar:
  - dört kenara dağılım;
  - sınır dışında kalma;
  - yanlış çizgide dışarı kayma;
  - ek turlar.
- **Oyun güncellenince** ilk iş `pytest tests/test_screen_classifier.py tests/test_hud.py` çalıştırmaktır. Kırılan
  şablonlar burada görünür.

---

> [!CAUTION]
> Bu bot kodsal olarak iyi bir yazıma sahiptir **AMA** sunucu tarafındaki açığı kapatamaz. Botun uzun süreli çalıştırması durumunda banlanma ihtimali yüksektir.

---

**Veysel KUŞ**