# Çoklu Hesap (LDMultiPlayer) Katmanı — Mimari

> **NOT (2026-12-21): Bu tasarım uygulanmamıştır, rafa kaldırıldı.** Çoklu LDPlayer örneği yerine tek örnekte
> **oyun içi hesap değiştirme** yolu seçildi (kaynaklar 20M'yi geçince sıradaki hesaba geçilir). Bu belge yalnızca başvuru için duruyor; içindeki "oyun içi hesap değiştirme kapsam dışı" kararı (§1, K1) artık geçerli değil.

## 1. Amaç

Birden fazla Clash of Clans hesabını, her biri **kendi LDPlayer örneğinde**, aynı anda ve birbirinden bağımsız
olarak çalıştırmak. Tek hesaplık bot (`cocganimetbotu farm`) olduğu gibi kalır; üstüne bir **filo (fleet)**
katmanı eklenir. Bu katman örnekleri açar, her hesap için bir bot süreci başlatır, süreçleri izler, gerekince yeniden
başlatır ve hepsinin özetini tek bir tabloda gösterir.

**Kapsam dışı:**
- **Oyunda hesap girişi ve hesap değiştirme.** Her örneğe hesap bir kez, elle (Supercell ID ile) bağlanır. Bot
  ayarlar menüsüne dokunmaz ve hiçbir şifre ya da e-posta saklamaz.
- **Örnekler arası koordinasyon.** Hesaplar birbirinin ganimetine ya da klanına karışmaz.

## 2. Temel kararlar

| # | Karar | Neden |
|---|---|---|
| K1 | **1 hesap = 1 LDPlayer örneği.** Oturum örnekte kalıcı olarak açık durur | Oyun içinde hesap değiştirmek, izin listesinde olmayan ayarlar menüsüne dokunmak demek. Kırılgan ve riskli |
| K2 | **1 örnek = 1 işçi süreci** (`python -m cocganimetbotu --account X farm`) | GIL yok, çökmeler birbirini etkilemiyor ve mevcut tek cihazlık kod **değişmeden** yeniden kullanılıyor. scrcpy video thread'i, PyAV ve OpenCV her süreçte kendi çekirdeğini kullanıyor |
| K3 | **Tek bir yönetici süreç** (`fleet start`) | `ldconsole` çağrıları tek elden ve sırayla yapılır, açılışlar kademelendirilir, yeniden başlatma kararını tek bir yer verir |
| K4 | Süreçler arası iletişim için **dosya ve çıkış kodu** kullanılır (soket ya da kuyruk yok) | Windows'ta güvenilir ve hata ayıklaması kolay. Yönetici çökse bile işçiler kendi başlarına çalışmayı sürdürür |
| K5 | Hesap ayarları `config/fleet.yaml` içinde **mevcut config yükleyicisine override olarak** verilir | Profil dosyası üretilmez. Tek gerçek kaynak bu dosyadır |
| K6 | Tüm örnekler **ortak adb sunucusunu** (LDPlayer'ın `adb.exe`'si) kullanır, cihazlar seri numarasıyla ayrılır | Farklı sürümdeki iki adb sunucusu birbirini kapatır (`device/adb.py`) |

## 3. Katmanlar

Filo, mevcut L0–L4 katmanlarının **üstüne** eklenen L5 katmanıdır. L4 ve altındaki kod filodan habersizdir. Tek
fark, işçinin dışarıya durum dosyası yazması ve anlamlı bir çıkış koduyla bitmesidir.

```mermaid
flowchart TB
    subgraph L5["L5 · Filo (fleet/) — tek yönetici süreç"]
        SUP["Supervisor<br/>zamanlama · izleme · yeniden başlatma"]
        LDM["LDMulti<br/>ldconsole: copy / launch / reboot / quit"]
        TAB["Canlı durum tablosu (rich)"]
    end

    subgraph W1["İşçi süreci · hesap1"]
        B1["FarmBot (L4) → L0"]
    end
    subgraph W2["İşçi süreci · hesap2"]
        B2["FarmBot (L4) → L0"]
    end
    subgraph WN["İşçi süreci · hesapN"]
        BN["FarmBot (L4) → L0"]
    end

    E1[["LDPlayer #1<br/>emulator-5556"]]
    E2[["LDPlayer #2<br/>emulator-5558"]]
    EN[["LDPlayer #N"]]
    FS[("runs/fleet/&lt;hesap&gt;/<br/>status.json · stop · *.log")]

    SUP -- spawn / kill --> W1 & W2 & WN
    SUP --> LDM --> E1 & E2 & EN
    B1 <-- scrcpy --> E1
    B2 <-- scrcpy --> E2
    BN <-- scrcpy --> EN
    W1 & W2 & WN -- durum, heartbeat --> FS
    SUP -- okur / stop yazar --> FS
    SUP --> TAB
```

| Katman | Sorumluluk | Bilmediği şey |
|---|---|---|
| **L5 Filo** | Hangi hesabın ne zaman, hangi örnekte çalışacağı. Örnek yaşam döngüsü, süreç izleme, toplu özet | Ekranlar, düğmeler, saldırı mantığı |
| **L4 ve altı** | Tek bir cihazda ganimet döngüsü (değişmedi) | Başka hesapların varlığı |

## 4. Klasör ve dosya değişiklikleri

```
config/fleet.yaml                 YENİ  hesaplar ve filo ayarları (git'e girer; kişisel değer içermez)
config/fleet.local.yaml           YENİ  makineye özel üstüne yazma (git'e girmez)
src/cocganimetbotu/fleet/
  __init__.py
  config.py                       YENİ  FleetConfig / AccountConfig (pydantic) + hesap → AppConfig birleştirme
  ldmulti.py                      YENİ  LDPlayer çoklu örnek yönetimi (device/ldplayer.py'yi genişletir)
  supervisor.py                   YENİ  zamanlayıcı + izleyici + yeniden başlatma politikası
  worker_io.py                    YENİ  işçi tarafı: durum dosyası, heartbeat, stop dosyası izleyicisi, çıkış kodları
  status.py                       YENİ  durum dosyası şeması + canlı tablo
  shortcuts.py                    YENİ  masaüstü kısayolları (.lnk)
src/cocganimetbotu/__main__.py    DEĞİŞİR  --account seçeneği, `fleet` alt komutları, farm çıkış kodları
src/cocganimetbotu/config.py      DEĞİŞİR  load_config(account=...) → fleet override'larını birleştirir
src/cocganimetbotu/logging_setup.py DEĞİŞİR  isteğe bağlı dosya çıkışı ve hesap öneki
src/cocganimetbotu/orchestration/context.py  DEĞİŞİR  on_tick kancası (heartbeat)
src/cocganimetbotu/orchestration/farm.py     DEĞİŞİR  on_event kancası, kimlik doğrulama (BOOT)
data/screens.yaml + model/screens.py         DEĞİŞİR  logged_elsewhere ekranı ("başka cihazda oturum açıldı")
tests/test_fleet_*.py             YENİ
runs/fleet/<hesap>/               çalışma zamanı: status.json, stop, YYYYMMDD.log (git'e girmez)
```

## 5. Ayar dosyası: `config/fleet.yaml`

```yaml
fleet:
  max_concurrent: 4          # aynı anda çalışan en fazla örnek (fazlası kuyrukta bekler, sırayla döner)
  boot_stagger_s: 25         # iki emülatör açılışı arasında bekleme (açılışta CPU tepe yapar)
  heartbeat_timeout_s: 180   # işçi bu kadar süre durum yazmazsa takılmış sayılır
  restart_backoff_s: [30, 120, 600]   # art arda çökmelerde bekleme süreleri
  max_restarts_per_hour: 4   # aşılırsa hesap FAILED olur
  stop_emulator_when_done: true       # hesap bitince örneği kapat (kaynak boşalsın, kuyruktaki sıradaki başlasın)
  rest_hours: 6              # depolar dolu / rezerv bitti (çıkış 10) sonrası hesabın yeniden kuyruğa girmesi; 0: girmez
  window_layout: sort        # sort: ldconsole sortWnd | none

defaults:                    # her hesabın AppConfig'ine eklenen override (config/default.yaml'ın üstüne)
  scrcpy: {max_fps: 30, video_bit_rate: 4000000}   # N örnekte decode yükünü yarıya indirir
  attack: {min_gold_elixir: 1000000}

accounts:
  - name: hesap1             # [a-z0-9_]; günlük, durum klasörü ve CLI'da kullanılır
    ldplayer_index: 0
    enabled: true
    hours: 0                 # 0: sınırsız (farm --hours)
    attacks: 0
    identity: account.hesap1.name   # isteğe bağlı: köydeki oyuncu adı şablonu (bkz. §9.1)
    overrides: {}            # yalnızca bu hesaba özel AppConfig override'ı
  - name: hesap2
    ldplayer_index: 1
```

Birleştirme sırası (sonraki öncekini ezer):
`default.yaml → local.yaml → fleet.defaults → account.overrides → {ldplayer.index, device.serial: auto}`.
Doğrulama sırasında bir örnek indeksinin iki hesapta kullanılması ve aynı adın iki kez geçmesi **hata** verir.

## 6. İşçi süreci (tek hesap)

İşçi, bugünkü `farm` komutunun kendisidir. Yalnızca birkaç bayrak eklenir:

```
python -m cocganimetbotu --account hesap2 farm --hours 0 --status-dir runs/fleet/hesap2
```

- `--account`: `fleet.yaml`'dan hesabı bulur ve AppConfig'i §5'teki sırayla birleştirir.
- `--status-dir` verildiğinde `worker_io` devreye girer:
  - **status.json**: atomik olarak yazılır (`.tmp` → replace), en fazla 2 sn'de bir. İçeriği: `pid`, `state`,
    `screen`, `attacks`, `gold`, `elixir`, `dark`, `errors`, `cooldowns`, `last_event`, `heartbeat_ts`,
    `started_ts`.
  - **heartbeat**: `BotContext.observe()` ve `wait()` içindeki `on_tick` kancasından güncellenir. Ayrı bir
    thread'den **değil**, bilerek ana döngüden yazılır; böylece ana döngü takılırsa heartbeat de durur. Soğuma
    sırasında da `wait()` 5 sn'de bir çağrıldığı için heartbeat sürer.
  - **stop dosyası**: küçük bir izleyici thread `runs/fleet/<hesap>/stop` dosyasını görünce `stop_event`'i
    kurar. FarmBot bunu zaten destekliyor: saldırı bitince temiz biçimde durur. Windows'ta başka bir sürecin
    Ctrl+C sinyalini güvenilir biçimde alması zor olduğu için bu yol seçildi.
  - **günlük**: konsola ek olarak `runs/fleet/<hesap>/YYYYMMDD.log`. Satırların başına `[hesap2]` eklenir.

### 6.1 Çıkış kodları (yönetici bunlara göre karar verir)

| Kod | Anlamı | Kaynak |
|---|---|---|
| `0` | Hedefe ulaşıldı (`--attacks` / `--hours`) ya da durduruldu | `FarmBot._done`, stop dosyası |
| `10` | Hesap bu turluk bitti: depolar dolu, altın rezervi bitti, goblin bırakılamıyor | `StopFarming` |
| `20` | İnsan gerekli: Play güncellemesi, reklam kapanmıyor, kimlik uyuşmuyor, başka cihazda oturum açıldı | kalıcı `OperatorNeeded`, `TapNotAllowed` |
| `30` | Cihaz ya da emülatör sorunu: adb, scrcpy açılmıyor, 4 soğumadan sonra hâlâ sorun var | `DeviceError`, soğuma sınırı |
| `1` | Beklenmeyen çökme | yakalanmamış istisna |

## 7. Yönetici (supervisor)

Tek süreçtir ve dokunma yapmaz; yalnızca `ldconsole`, alt süreçler ve dosyalarla çalışır. Ana döngü 1 sn aralıkla
döner. Zamanı ve süreç başlatmayı dışarıdan alır (test için sahte saat ve sahte süreç kullanılabilir).

### 7.1 Hesap başına durum makinesi

```mermaid
stateDiagram-v2
    [*] --> QUEUED
    QUEUED --> BOOTING: slot boş + kademeli açılış sırası geldi
    BOOTING --> RUNNING: emülatör açıldı (sys.boot_completed), işçi başlatıldı
    BOOTING --> BACKOFF: emülatör açılmadı
    RUNNING --> DONE: çıkış 0
    RUNNING --> RESTING: çıkış 10 (depolar dolu vb.)
    RUNNING --> NEEDS_OPERATOR: çıkış 20
    RUNNING --> BACKOFF: çıkış 30 / 1 / heartbeat zaman aşımı
    BACKOFF --> BOOTING: bekleme bitti (30 → emülatör reboot)
    BACKOFF --> FAILED: saatte max_restarts_per_hour aşıldı
    RESTING --> QUEUED: rest_hours sonra (depolar boşalsın; 0: bu koşuda bir daha yok)
    DONE --> [*]
    NEEDS_OPERATOR --> [*]
    FAILED --> [*]
```

| Durum | Yönetici ne yapar |
|---|---|
| `QUEUED` | Slot bekler. `max_concurrent` doluysa sırada kalır |
| `BOOTING` | `ldconsole launch --index i`, `wait_booted`, sonra işçiyi başlatır. Aynı anda yalnızca **bir** örnek açılır |
| `RUNNING` | status.json'u okur, heartbeat'i denetler, tabloyu günceller |
| `RESTING` | Örneği kapatır (`stop_emulator_when_done`) ve slotu kuyruktaki sıradakine bırakır |
| `BACKOFF` | `restart_backoff_s` kadar bekler. Çıkış 30 ise örneği `ldconsole reboot` ile yeniden başlatır |
| `NEEDS_OPERATOR` | Örneğe dokunmaz (kullanıcı ekrana bakabilsin diye açık bırakır), tabloda kırmızıyla gösterir |
| `FAILED` | Örneği kapatır, nedenini yazar |

### 7.2 Zamanlama: paralel + rotasyon

- Hesap sayısı `max_concurrent` değerinden küçük ya da ona eşitse hepsi paralel çalışır.
- Fazlaysa kuyruk oluşur. Biri `DONE` ya da `RESTING` olunca kuyruktaki sıradaki başlar. Böylece örneğin 8
  hesap 4 slotta, depoları dolan hesap çekilip sırayı başkasına vererek döner.
- Emülatör açılışları kademelidir (`boot_stagger_s`): N örneğin aynı anda açılması CPU'yu dakikalarca kilitler.

### 7.3 Takılma tespiti

- Heartbeat `heartbeat_timeout_s` süresinden eski ve süreç hâlâ çalışıyorsa önce stop dosyası yazılır. 30 sn içinde
  kapanmazsa `terminate`, sonra `kill` uygulanır. Ardından çıkış 30 gibi işlenir.
- Süreç öldüğünde cihazda yarım kalan scrcpy sunucusunu yeni işçi zaten temizler
  (`ScrcpyClient._kill_stale_servers`).

### 7.4 Yönetici kapanırsa

İşçiler çalışmayı sürdürür, çünkü ayrı süreç grubunda başlatılırlar (`CREATE_NEW_PROCESS_GROUP`).
`fleet start` yeniden çalıştırıldığında `runs/fleet/*/status.json` içindeki `pid` canlıysa o işçiyi **sahiplenir**
ve yenisini başlatmaz. `fleet stop` her durumda stop dosyalarını yazar.

## 8. LDMulti: örnek yönetimi (`fleet/ldmulti.py`)

`device/ldplayer.py` içindeki `LDPlayer` sınıfı genişletilir. Tüm `ldconsole` çağrıları yöneticide bir kilit
altında, sırayla yapılır (ldconsole eşzamanlı çağrılarda güvenilir değil).

| İşlem | ldconsole |
|---|---|
| Listele | `list2` (mevcut `parse_list2`) |
| Kopyala | `copy --name CGB-<hesap> --from <kaynak>`. Kaynak kapalı olmalı |
| Benzersiz kimlik | `modify --index i --imei auto --androidid auto --mac auto` |
| Çözünürlük ve kaynak | `modify --index i --resolution 1280,720,240 --cpu 2 --memory 2048` |
| Aç / kapat / yeniden başlat | `launch` / `quit` / `reboot` |
| Pencere düzeni | `sortWnd` |

**Kurulum akışı** (`fleet provision`):
1. Kaynak örnek (#0) kapatılır ve `copy` ile klonlanır. Klon oyunu yüklü olarak devralır, güncelleme gerekmez.
2. Klona benzersiz cihaz kimlikleri ve 1280×720 / 240 dpi verilir, `fleet.yaml`'a hesap satırı eklenir.
3. **Elle yapılacak:** klon açılır ve oyunda **farklı bir Supercell ID** ile oturum açılır. Klon, kaynağın oturumunu
   da kopyalar. Bu adım atlanırsa iki örnek aynı hesapla açılır ve birbirini oyundan atar (bkz. §9.2).
4. `fleet identify <hesap>`: köy ekranında oyuncu adı bölgesinden kimlik şablonu kırpılır (mevcut `template`
   aracıyla, `account.<hesap>.name`).

## 9. Hesap güvenliği

### 9.1 Kimlik doğrulama
`identity` tanımlıysa FarmBot `BOOT → HOME` geçişinde köy ekranında bu şablonu arar. Bulamazsa
**retryable olmayan** `OperatorNeeded("örnekte beklenen hesap yok")` fırlatır ve işçi 20 koduyla çıkar. Bu,
yanlış örneğe yanlış hesabın bağlanmasını ve iki işçinin aynı hesabı oynamasını engeller.

### 9.2 "Başka cihazda oturum açıldı"
Aynı hesap ikinci bir cihazda açılınca oyun bir pencere gösterir. Bunun için yeni bir `logged_elsewhere` ekranı
tanımlanır (şablon ve test görüntüsü canlıdan alınacak). Kurtarma merdiveni bu ekranda **Tekrar Yükle'ye
dokunmaz**: dokunsaydı iki cihaz sonsuza dek birbirini atardı. Bunun yerine kalıcı `OperatorNeeded` fırlatır ve
çıkış kodu 20 olur.

### 9.3 Örnek kilidi
Her işçi `runs/fleet/locks/ld<i>.lock` dosyasını açıp kilitler (`msvcrt.locking`). Aynı örnekte ikinci bir işçi,
filo dışından elle başlatılmış bir `farm` dahil, başlamaz.

### 9.4 Dokunma izni
Değişmez: her işçi aynı `bot.tap_allowlist`'i kullanır. Filo katmanı hiçbir şeye dokunmaz.

## 10. Kaynak bütçesi

Ölçüm makinesi: Ryzen 9 8940HX (16 çekirdek / 32 thread), 31 GB RAM.

| Kalem | Örnek başına (tahmin, ölçülecek) |
|---|---|
| LDPlayer | 2 vCPU, 2 GB RAM |
| İşçi: scrcpy H.264 decode 30 FPS + sınıflandırma | ~0,5–1 çekirdek, ~300 MB |
| Konuşlandırma anı (Hough + rakam okuma) | kısa süreli tepe |

Başlangıç önerisi `max_concurrent: 4`. Faz F3'te 1, 2, 4 ve 6 örnekle ölçülecek: saatlik altın+iksir (hesap
başına ve toplam), kare gecikmesi, boş dokunuş oranı ve CPU. Konuşlandırma doğrulaması kareye dayandığı için kare
gecikmesi artarsa `settle_s` ayarlanır. 60 FPS'ten 30 FPS'e inmek gecikmeye en fazla 33 ms ekler.
Açık soru: küçültülmüş (minimize) LDPlayer penceresi render'ı yavaşlatıyor mu? Ölçülecek; yavaşlatıyorsa
`sortWnd` ile pencereler küçük ama görünür tutulur.

## 11. Komut satırı

```
cocganimetbotu fleet list                       hesaplar, örnekler, son durumlar
cocganimetbotu fleet provision hesap2 --from 0  örneği klonla, kimlikleri ve çözünürlüğü ayarla, fleet.yaml'a ekle
cocganimetbotu fleet identify hesap2            kimlik şablonunu kırp (örnek açık, köy ekranında)
cocganimetbotu fleet start [hesap ...]          yöneticiyi başlat (varsayılan: enabled olan tüm hesaplar), canlı tablo
cocganimetbotu fleet status                     tek seferlik tablo (status.json'lardan; yönetici gerekmez)
cocganimetbotu fleet stop [hesap ...]           stop dosyası yaz (saldırı bitince durur)
cocganimetbotu fleet logs hesap2 [-f]           günlüğü göster ya da izle
cocganimetbotu fleet install-shortcuts          masaüstü kısayollarını oluştur
cocganimetbotu --account hesap2 farm ...        tek hesabı elle çalıştır (tüm mevcut komutlar --account alır)
```

Canlı tablo (`rich.live`) sütunları: **Hesap · Örnek · Durum · Ekran · Saldırı · Altın · İksir · Saatlik ·
Hata/Soğuma · Son olay · Heartbeat**. En altta filo toplamı yer alır. Ctrl+C tüm işçilere stop yazar ve
işçilerin saldırılarını bitirmesini bekler; ikinci Ctrl+C beklemeden çıkar.

## 12. Masaüstü kısayolları

`fleet install-shortcuts`, `WScript.Shell` ile `C:\Users\<kullanıcı>\Desktop` klasörüne `.lnk` dosyaları
oluşturur. Çalışma klasörü proje köküdür ve yorumlayıcı olarak `.venv\Scripts\python.exe` kullanılır.

| Kısayol | Hedef |
|---|---|
| **LDMultiPlayer** | `C:\LDPlayer\LDPlayer9\dnmultiplayer.exe` (örnekleri elle görmek, hesaba giriş yapmak için) |
| **CGB Filo Başlat** | `python -m cocganimetbotu fleet start` (terminal açık kalır, canlı tablo) |
| **CGB Filo Durum** | `python -m cocganimetbotu fleet status` (sonra `pause`) |
| **CGB Filo Durdur** | `python -m cocganimetbotu fleet stop` |

Var olan kısayolların üzerine yazılmaz (`--force` ile yazılır). Masaüstündeki mevcut `LDPlayer 9.lnk` olduğu
gibi kalır.

## 13. Uygulama fazları

| Faz | İçerik | Bitti sayılma ölçütü |
|---|---|---|
| **F1** | `fleet.yaml` şeması, `--account`, birleştirme, `farm` çıkış kodları, `worker_io` (status, heartbeat, stop, log dosyası) | Mevcut testler yeşil. Sahte cihazla işçi doğru çıkış kodlarını ve status.json'u üretiyor |
| **F2** | Supervisor (tek hesap): başlatma, izleme, backoff, takılma tespiti, sahiplenme | Sahte süreçlerle (kodla çıkan küçük betikler) ve sahte saatle durum makinesi testleri |
| **F3** | LDMulti (`provision`, kademeli açılış, reboot), paralel + rotasyon, canlı tablo | #0 + 1 klonla canlıda 1 saat koşu. 1/2/4 örnek ölçümü (§10) |
| **F4** | Kimlik doğrulama, `logged_elsewhere` ekranı, örnek kilidi | Yanlış hesap ve çift oturum senaryoları testte ve canlıda durduruluyor |
| **F5** | Masaüstü kısayolları, README bölümü, sorun giderme | Kısayollardan uçtan uca çalıştırma |

Mevcut tek hesaplık davranış her fazda bozulmadan kalır: `--account` verilmezse hiçbir şey değişmez.

## 14. Testler

- `test_fleet_config.py`: birleştirme sırası, yinelenen indeks ve ad hatası, `extra="forbid"`.
- `test_worker_io.py`: atomik status yazımı, heartbeat throttle, stop dosyasının `stop_event` kurması, istisna →
  çıkış kodu eşlemesi.
- `test_supervisor.py`: sahte saat + sahte `LDMulti` + sahte süreç fabrikası ile her geçiş (§7.1). Ayrıca
  rotasyon, kademeli açılış, saatlik yeniden başlatma sınırı, heartbeat zaman aşımı → kill ve sahiplenme.
- `test_ldmulti.py`: komut satırı üretimi (gerçek `ldconsole` çağrılmaz). `--device` ile canlı listeleme.
- Kimlik ve `logged_elsewhere`: gerçek ekran görüntüsüyle sınıflandırıcı testleri (fixture canlıdan alınacak).

## 15. Riskler ve açık sorular

1. **Hesap kapatılma riski hesap sayısıyla çarpılır.** Supercell bot kullanımını yasaklıyor. Aynı IP'den çok sayıda
   hesabın 7/24 saldırması tespit olasılığını artırabilir. `hours` ve `rest_hours` ile koşu sürelerini sınırlamak
   akıllıca olur.
2. **Klonlanan oturum (§8.3):** klonlarda oturum elle değiştirilmezse çift oturum çıkar. §9.1 ve §9.2 bunu
   yakalar, ama kurulum belgesinde de açıkça yazılmalı.
3. **Minimize pencere ve render:** ölçülecek (§10).
4. **Oyun güncellemesi:** her örnek Play'den ayrı güncellenir, yani N örnekte N kez elle onay gerekir. Hepsi
   `NEEDS_OPERATOR` durumuna düşer ve tabloda görünür.
5. **Karar bekleyen:** kaç hesap, kaçı aynı anda? Hesaplar arasında farklı eşikler isteniyor mu? Rotasyon için
   `rest_hours` varsayılanı ne olmalı (öneri: depo dolunca 6 sa)?
