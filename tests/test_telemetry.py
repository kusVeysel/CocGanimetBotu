"""Hesap verileri: hesap basina olay kaydi ve rapor."""

from cocganimetbotu.telemetry import UNKNOWN_ACCOUNT, Telemetry, account_dir_name, load_events
from cocganimetbotu.telemetry_report import build, summarize


class Clock:
    def __init__(self, t=1_766_400_000.0):
        self.t = t

    def __call__(self):
        return self.t


def test_disabled_writes_nothing(tmp_path):
    tel = Telemetry.disabled()
    tel.session_start("açılış")
    tel.emit("dokunus", tur="dugme")
    tel.close()
    assert not tel.enabled and list(tmp_path.iterdir()) == []


def test_events_go_to_the_open_account_folder(tmp_path):
    clock = Clock()
    tel = Telemetry(tmp_path, now=clock)
    tel.session_start("açılış")
    tel.emit("dokunus", tur="dugme", ad="home.attack_button", x=100.0, y=600.0)
    clock.t += 60
    tel.set_account("hesap3")           # acilista bilinmeyen hesap ogrenildi: oturum hesap3'te surer
    tel.emit("dokunus", tur="goblin", ad="goblin", x=400.0, y=300.0, ms=27.5)
    clock.t += 120
    tel.set_account("hesap4")           # hesap degisti: hesap3'un oturumu kapanir
    tel.emit("dokunus", tur="dugme", ad="home.attack_button", x=101.0, y=601.0)
    clock.t += 30
    tel.close("Ctrl+C")

    assert {p.name for p in tmp_path.iterdir()} == {UNKNOWN_ACCOUNT, "hesap3", "hesap4"}
    h3 = [e["k"] for e in load_events(tmp_path / "hesap3")]
    assert h3 == ["oturum_basladi", "dokunus", "oturum_bitti"]
    end = load_events(tmp_path / "hesap3")[-1]
    assert end["sure_s"] == 120.0 and end["neden"] == "hesap değişimi"
    h4 = load_events(tmp_path / "hesap4")
    assert [e["k"] for e in h4] == ["oturum_basladi", "dokunus", "oturum_bitti"] and h4[-1]["neden"] == "Ctrl+C"
    assert tel.touched == {UNKNOWN_ACCOUNT, "hesap3", "hesap4"}


def test_account_folder_names_are_safe():
    assert account_dir_name("hesap12") == "hesap12"
    assert account_dir_name(None) == UNKNOWN_ACCOUNT
    assert account_dir_name("../Hesap 1") == "hesap_1"


def test_truncated_last_line_is_skipped(tmp_path):
    folder = tmp_path / "hesap1" / "olaylar"
    folder.mkdir(parents=True)
    (folder / "2026-12-23.jsonl").write_text('{"t": 1, "k": "oturum_basladi"}\n{"t": 2, "k": "dok', encoding="utf-8")
    assert [e["k"] for e in load_events(tmp_path / "hesap1")] == ["oturum_basladi"]


def _attack(tel, clock, gold, sides, heroes=("grand warden",), failed=()):
    for i in range(6):
        tel.emit("dokunus", tur="goblin", ad="goblin", x=300.0 + i, y=200.0, ms=25.0)
        clock.t += 0.05
    tel.emit("dokunus", tur="kahraman", ad="kahraman", x=305.0, y=205.0, ms=30.0)
    clock.t += 20
    tel.emit("saldiri", sayildi=True, searches=3, seconds=45.0, search_seconds=12.0, deploy_seconds=9.0,
             battle_seconds=25.0, deployed=117, deploy_taps=120, deploy_misses=1, deploy_sides=sides,
             heroes_found=list(heroes) + list(failed), heroes=list(heroes), heroes_failed=list(failed),
             abilities=list(heroes), gained_result={"gold": gold, "elixir": gold // 2, "dark": 1000},
             end_wait_s=8.1, end_reason="bekleme bitti")


def test_summary_and_report(tmp_path):
    clock = Clock()
    tel = Telemetry(tmp_path, now=clock)
    tel.set_account("hesap1")
    tel.session_start("açılış")
    tel.emit("ekran", ad="home")
    tel.emit("dokunus", tur="dugme", ad="home.attack_button", x=60.0, y=650.0, cx=68.0, cy=655.0,
             sablon="home.attack_button")
    clock.t += 2
    tel.emit("ekran", ad="attack_menu")
    _attack(tel, clock, 500_000, {"sag ust": 30, "sol alt": 30})
    tel.emit("koy", altin=5_000_000, iksir=7_000_000, kara=100_000, guven=1.0)
    _attack(tel, clock, 700_000, {"sag ust": 25, "sag alt": 35}, failed=("royal champion",))
    tel.emit("hata", durum="switch", mesaj="'home.profile_button' ekranda gorunmuyor (skor 0.72)")
    clock.t += 600
    tel.close("bot durdu")

    s = summarize(load_events(tmp_path / "hesap1"))
    assert s["saldiri"] == 2 and s["altin"] == 1_200_000 and s["iksir"] == 600_000
    assert s["goblin"]["kenarlar"] == {"sag ust": 55, "sol alt": 30, "sag alt": 35}
    assert s["kahraman"]["royal champion"] == {"bulundu": 1, "birakildi": 0, "birakilamadi": 1, "ozellik": 0}
    assert s["kahraman"]["grand warden"]["birakildi"] == 2
    assert s["dokunus"] == {"dugme": 1, "goblin": 12, "kahraman": 2}
    assert s["dugmeler"] == {"home.attack_button": 1}
    assert len(s["oturumlar"]) == 1 and abs(s["aktif_sure_s"] - (clock.t - 1_766_400_000.0)) < 1
    assert s["sure"]["toplam_s"]["medyan"] == 45.0
    assert s["hata"] == {"'home.profile_button' ekranda gorunmuyor #": 1}

    written = build(tmp_path)
    assert tmp_path / "hesap1" / "rapor.html" in written and (tmp_path / "index.html").exists()
    page = (tmp_path / "hesap1" / "rapor.html").read_text(encoding="utf-8")
    assert "<svg" in page and "Kenarlara göre goblin dokunuşu" in page and "royal champion" in page
    # goblin piksel haritasi, haftalik ganimet, dugme sablonu ustunde dokunuslar (gomulu PNG)
    assert "Goblinlerin bırakıldığı pikseller" in page and "Kazanılan ganimet (günlük)" in page
    assert "Düğmeler (şablonun üstünde)" in page and page.count("data:image/png;base64,") >= 2
    assert "Haftalara göre toplam" in page
    assert not list(tmp_path.rglob("*.json"))


def test_report_with_no_events_still_renders(tmp_path):
    (tmp_path / "hesap2" / "olaylar").mkdir(parents=True)
    build(tmp_path)
    assert "Veri yok" in (tmp_path / "hesap2" / "rapor.html").read_text(encoding="utf-8")
