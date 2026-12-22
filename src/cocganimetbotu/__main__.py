"""Komut satiri arayuzu: `cocganimetbotu --help`."""

from __future__ import annotations

import datetime as dt
import platform
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

import typer

from cocganimetbotu.config import PROJECT_ROOT, AppConfig, load_config
from cocganimetbotu.logging_setup import setup_logging

app = typer.Typer(add_completion=False, no_args_is_help=True, help="CocGanimetBotu: Sinsi Goblin ile otonom ganimet sistemi.")
emulator_app = typer.Typer(no_args_is_help=True, help="LDPlayer yönetimi.")
app.add_typer(emulator_app, name="emulator")
game_app = typer.Typer(no_args_is_help=True, help="Oyun uygulamasını başlatma/durdurma.")
app.add_typer(game_app, name="app")

_state: dict[str, AppConfig] = {}


@app.callback()
def _main(
    config: Optional[Path] = typer.Option(None, "--config", "-c", help="Varsayılan yerine kullanılacak YAML."),
    profile: Optional[str] = typer.Option(None, "--profile", "-p", help="config/profiles/<ad>.yaml"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Ayrıntılı log."),
) -> None:
    cfg = load_config(config, profile)
    setup_logging(verbose)
    _state["cfg"] = cfg


def _cfg() -> AppConfig:
    return _state["cfg"]


def _with_backends(cfg: AppConfig, capture: str | None, input_: str | None) -> AppConfig:
    update = {k: v for k, v in (("capture", capture), ("input", input_)) if v}
    if not update:
        return cfg
    device = cfg.device.model_validate(cfg.device.model_dump() | update)
    return cfg.model_copy(update={"device": device})


@contextmanager
def _device(capture: str | None = None, input_: str | None = None) -> Iterator:
    from cocganimetbotu.device import open_device

    dev = open_device(_with_backends(_cfg(), capture, input_))
    try:
        yield dev
    finally:
        dev.close()


def _stamp() -> str:
    return dt.datetime.now().strftime("%Y%m%d_%H%M%S")


def _ldplayer():
    from cocganimetbotu.device.ldplayer import LDPlayer

    cfg = _cfg()
    return LDPlayer(cfg.ldplayer.install_dir, cfg.ldplayer.index)


def _is_booted() -> bool:
    from cocganimetbotu.device.adb import prepare_adb, resolve_serial

    cfg = _cfg()
    client, _ = prepare_adb(cfg)
    serial = resolve_serial(cfg, client)
    return client.device(serial).getprop("sys.boot_completed").strip() == "1"


# -- doctor ---------------------------------------------------------------


@app.command()
def doctor() -> None:
    """Ortamı kontrol eder: LDPlayer, adb, scrcpy sunucusu, cihaz, oyun."""
    from cocganimetbotu.deps import scrcpy_server_ok
    from cocganimetbotu.device.adb import prepare_adb, resolve_adb_path, resolve_serial

    cfg = _cfg()
    ref = tuple(cfg.device.reference_resolution)
    errors = 0

    colors = {"OK": "green", "UYARI": "yellow", "HATA": "red"}

    def report(level: str, title: str, detail: str = "") -> None:
        nonlocal errors
        errors += level == "HATA"
        tag = typer.style(f"[{level:^5}]", fg=colors[level], bold=True)
        typer.echo(f"{tag} {typer.style(title, bold=True)}" + (f": {detail}" if detail else ""))

    report("OK", "Python", f"{platform.python_version()} ({platform.architecture()[0]})")

    running = cfg.device.emulator != "ldplayer"
    if cfg.device.emulator == "ldplayer":
        ld = _ldplayer()
        if not ld.available():
            report("HATA", "LDPlayer", f"ldconsole bulunamadı: {ld.console}")
        else:
            inst = ld.instance()
            if inst is None:
                report("HATA", "LDPlayer", f"#{cfg.ldplayer.index} numaralı örnek yok")
            else:
                running = inst.android_started
                durum = "açık" if running else "kapalı"
                report("OK", "LDPlayer", f"#{inst.index} '{inst.title}', {inst.width}x{inst.height} dpi {inst.dpi}, Android {durum}")
                if (inst.width, inst.height) != ref:
                    report("UYARI", "Çözünürlük", f"emülatör {inst.width}x{inst.height}, referans {ref[0]}x{ref[1]}")

    try:
        adb_path = resolve_adb_path(cfg)
        out = subprocess.run([str(adb_path), "version"], capture_output=True, text=True, timeout=15).stdout
        version = next((ln for ln in out.splitlines() if ln.startswith("Version")), out.splitlines()[0] if out else "?")
        report("OK", "adb", f"{adb_path} ({version.strip()})")
    except Exception as e:
        report("HATA", "adb", str(e))

    if scrcpy_server_ok(cfg):
        report("OK", "scrcpy sunucusu", f"v{cfg.scrcpy.version}, SHA-256 doğrulandı")
    else:
        report("HATA", "scrcpy sunucusu", "eksik ya da bozuk: `cocganimetbotu fetch-deps` çalıştırın")

    if not running:
        report("UYARI", "Cihaz", "emülatör kapalı: `cocganimetbotu emulator start`")
    else:
        try:
            client, _ = prepare_adb(cfg)
            serial = resolve_serial(cfg, client)
            d = client.device(serial)
            release = d.getprop("ro.build.version.release")
            sdk = d.getprop("ro.build.version.sdk")
            ws = d.window_size()
            report("OK", "Cihaz", f"{serial}, Android {release} (API {sdk}), ekran {ws.width}x{ws.height}")
            if (ws.width, ws.height) != ref:
                report("UYARI", "Ekran", f"{ws.width}x{ws.height} referans {ref[0]}x{ref[1]} değil; kareler ölçeklenecek")
            pkgs = d.shell(f"pm list packages {cfg.game.package}", timeout=15)
            if f"package:{cfg.game.package}" in pkgs.split():
                report("OK", "Clash of Clans", "yüklü")
            else:
                report("UYARI", "Clash of Clans", f"{cfg.game.package} yüklü değil")
        except Exception as e:
            report("HATA", "Cihaz", str(e))

    raise typer.Exit(1 if errors else 0)


# -- emulator -------------------------------------------------------------


@emulator_app.command("status")
def emulator_status() -> None:
    """LDPlayer örneklerini listeler."""
    for inst in _ldplayer().instances():
        durum = "açık" if inst.android_started else "kapalı"
        typer.echo(f"#{inst.index} {inst.title}: {inst.width}x{inst.height} dpi {inst.dpi}, {durum}, adb {inst.adb_serial}")


@emulator_app.command("start")
def emulator_start() -> None:
    """Emülatörü başlatır ve Android açılana kadar bekler."""
    ld = _ldplayer()
    if not ld.is_running():
        ld.launch()
    ld.wait_booted(_is_booted, _cfg().ldplayer.boot_timeout_s)
    typer.echo("emülatör hazır")


@emulator_app.command("stop")
def emulator_stop() -> None:
    """Emülatörü kapatır."""
    _ldplayer().quit()


@emulator_app.command("restart")
def emulator_restart() -> None:
    """Emülatörü yeniden başlatır (kurtarma merdiveninin 4. basamağı)."""
    _ldplayer().restart(_is_booted, _cfg().ldplayer.boot_timeout_s)
    typer.echo("emülatör hazır")


@emulator_app.command("resolution")
def emulator_resolution(width: int, height: int, dpi: int = typer.Option(240)) -> None:
    """Emülatör çözünürlüğünü değiştirir (emülatör kapalıyken)."""
    _ldplayer().set_resolution(width, height, dpi)
    typer.echo(f"çözünürlük {width}x{height} dpi {dpi} olarak ayarlandı")


# -- oyun uygulamasi --------------------------------------------------------


def _adb_only():
    """Ekran akisi acmadan yalnizca adb baglantisi (uygulama komutlari icin)."""
    from cocganimetbotu.device.adb import prepare_adb, resolve_serial

    cfg = _cfg()
    client, _ = prepare_adb(cfg)
    return client.device(resolve_serial(cfg, client))


@game_app.command("start")
def app_start() -> None:
    """Clash of Clans'ı başlatır."""
    _adb_only().app_start(_cfg().game.package)
    typer.echo("başlatıldı")


@game_app.command("stop")
def app_stop() -> None:
    """Clash of Clans'ı kapatır (force-stop)."""
    _adb_only().app_stop(_cfg().game.package)
    typer.echo("durduruldu")


@game_app.command("status")
def app_status() -> None:
    """Ön plandaki uygulamayı gösterir."""
    cur = _adb_only().app_current()
    typer.echo(f"ön planda: {cur.package}/{cur.activity}")


@app.command()
def record(
    seconds: float = typer.Option(60.0, help="Kayıt süresi."),
    interval: float = typer.Option(2.0, help="Kareler arası süre."),
    out: Optional[Path] = typer.Option(None, "--out", "-o", help="Çıktı klasörü."),
    changed_only: bool = typer.Option(True, help="Yalnızca belirgin biçimde değişen kareleri kaydet."),
) -> None:
    """Ekranı belirli aralıklarla kaydeder (şablon ve test verisi toplamak için). Dokunma yapmaz."""
    import time

    import cv2

    from cocganimetbotu.imageio import imwrite

    cfg = _cfg()
    out_dir = out or cfg.resolve(cfg.paths.runs_dir) / "recordings" / _stamp()
    saved = 0
    last = None
    with _device() as dev:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            img = dev.capture(after=time.monotonic(), timeout=1.0).image
            small = cv2.resize(img, (160, 90), interpolation=cv2.INTER_AREA).astype("int16")
            if not changed_only or last is None or abs(small - last).mean() > 2.0:
                imwrite(out_dir / f"frame_{saved:04d}.png", img)
                saved += 1
                last = small
            time.sleep(interval)
    typer.echo(f"{saved} kare kaydedildi: {out_dir}")


# -- bagimliliklar ve araclar ----------------------------------------------


@app.command("fetch-deps")
def fetch_deps(force: bool = typer.Option(False, help="Var olsa da yeniden indir.")) -> None:
    """scrcpy sunucusunu indirir ve SHA-256 ile doğrular."""
    from cocganimetbotu.deps import ensure_scrcpy_server

    path = ensure_scrcpy_server(_cfg(), force=force)
    typer.echo(f"hazır: {path}")


@app.command()
def screenshot(
    out: Optional[Path] = typer.Option(None, "--out", "-o", help="Çıktı dosyası (.png)."),
    capture: Optional[str] = typer.Option(None, help="scrcpy | screencap"),
) -> None:
    """Referans çözünürlükte bir ekran görüntüsü kaydeder."""
    from cocganimetbotu.imageio import imwrite

    cfg = _cfg()
    path = out or cfg.resolve(cfg.paths.runs_dir) / "screenshots" / f"{_stamp()}.png"
    with _device(capture=capture) as dev:
        frame = dev.capture()
    imwrite(path, frame.image)
    typer.echo(f"kaydedildi: {path} ({frame.image.shape[1]}x{frame.image.shape[0]})")


def _frame_source(image: Optional[Path]):
    """GUI araçları için kare kaynağı: dosya ya da canlı cihaz."""
    if image is not None:
        from cocganimetbotu.imageio import imread

        img = imread(image)
        return (lambda: img.copy()), None
    from cocganimetbotu.device import open_device

    dev = open_device(_cfg())
    return (lambda: dev.capture().image.copy()), dev


@app.command()
def template(
    name: str = typer.Argument(..., help="Şablon adı, ör. home.attack_button"),
    image: Optional[Path] = typer.Option(None, help="Canlı cihaz yerine bu görüntüyü kullan."),
    template_set: str = typer.Option("default", "--set", help="Şablon seti (oyun sürümüne göre klasör)."),
    threshold: float = typer.Option(0.85, help="Eşleşme eşiği."),
    margin: float = typer.Option(0.03, help="Arama bölgesi payı (normalize)."),
) -> None:
    """Ekrandan bir şablon kırpar ve UI kayıt defterine ekler."""
    from cocganimetbotu.model.ui_registry import save_template
    from cocganimetbotu.tools.template_capture import run_template_capture

    cfg = _cfg()

    def save(frame, rect):
        return save_template(
            name=name,
            frame=frame,
            rect=rect,
            project_root=PROJECT_ROOT,
            templates_dir=cfg.resolve(cfg.paths.templates_dir),
            registry_path=cfg.resolve(cfg.paths.ui_registry),
            template_set=template_set,
            roi_margin=margin,
            threshold=threshold,
        )

    get_frame, dev = _frame_source(image)
    try:
        entry = run_template_capture(get_frame, name, save)
    finally:
        if dev is not None:
            dev.close()
    typer.echo(f"kaydedildi: {entry.file}, arama bölgesi {list(entry.roi)}" if entry else "kaydedilmedi")


# -- Faz 1: algi ve gezinme ------------------------------------------------


def _classifier(reference_size):
    from cocganimetbotu.model.screens import ScreenDefs
    from cocganimetbotu.perception.screen_classifier import ScreenClassifier
    from cocganimetbotu.perception.templates import TemplateMatcher

    cfg = _cfg()
    matcher = TemplateMatcher.load(cfg.resolve(cfg.paths.ui_registry), PROJECT_ROOT, reference_size)
    return ScreenClassifier(matcher, ScreenDefs.load(cfg.resolve(cfg.paths.screens)))


@app.command()
def classify(
    images: Optional[list[Path]] = typer.Argument(None, help="Görüntü dosyaları; verilmezse canlı ekran."),
    watch: float = typer.Option(0.0, help="Canlı ekranı bu kadar saniye izle ve ekran değişimlerini yaz."),
) -> None:
    """Hangi ekranda olduğunu ve çapa skorlarını gösterir (cihaza dokunmaz)."""
    import time

    from cocganimetbotu.imageio import imread

    cfg = _cfg()
    size = tuple(cfg.device.reference_resolution)
    clf = _classifier(size)
    if images:
        import cv2

        for path in images:
            img = imread(path)
            if img.shape[1::-1] != size:
                img = cv2.resize(img, size, interpolation=cv2.INTER_AREA)
            typer.echo(f"{path}: {clf.classify(img).describe()}")
        return
    with _device() as dev:
        last = None
        end = time.monotonic() + watch
        while True:
            t0 = time.perf_counter()
            r = clf.classify(dev.capture(after=time.monotonic()).image)
            ms = (time.perf_counter() - t0) * 1000
            if r.screen != last or not watch:
                typer.echo(f"{dt.datetime.now():%H:%M:%S} {r.describe()} ({ms:.0f} ms)")
                last = r.screen
            if time.monotonic() >= end:
                break
            time.sleep(0.2)


def _bot_context(dev):
    from cocganimetbotu.orchestration import BotContext

    return BotContext.from_config(_cfg(), dev)


@app.command()
def goto(
    screen: str = typer.Argument(..., help="home | attack_menu | army_panel"),
) -> None:
    """Oyunu verilen ekrana götürür. Yalnızca bot.tap_allowlist'teki düğmelere dokunur."""
    from cocganimetbotu.model.screens import GAME_SCREENS, Screen
    from cocganimetbotu.orchestration import Navigator, NavigationError, OperatorNeeded

    try:
        target = Screen(screen)
    except ValueError:
        raise typer.BadParameter(f"geçerli hedefler: {', '.join(sorted(s.value for s in GAME_SCREENS))}") from None
    with _device() as dev:
        ctx = _bot_context(dev)
        try:
            obs = Navigator(ctx).goto(target)
        except (NavigationError, OperatorNeeded) as exc:
            typer.echo(f"başarısız: {exc}", err=True)
            raise typer.Exit(1) from None
    typer.echo(f"ulaşıldı: {obs.cls.describe()}  istatistik: {ctx.stats}")


YES = {"e", "evet", "y", "yes"}
NO = {"h", "hayir", "hayır", "n", "no"}


def _yes_no(text: str, default: bool = False) -> bool:
    """Turkce evet/hayir sorusu (e/evet, h/hayir; y/n de olur). Bos cevap: varsayilan."""
    hint = "[E/h]" if default else "[e/H]"
    while True:
        answer = typer.prompt(f"{text} {hint}", default="", show_default=False).strip().casefold()
        if not answer:
            return default
        if answer in YES:
            return True
        if answer in NO:
            return False
        typer.echo("Lütfen e (evet) ya da h (hayır) yazın.")


def _account_questions(
    store: Path, rescan: Optional[bool], active: Optional[int], interactive: Optional[bool] = None
) -> tuple[bool, Optional[int]]:
    """Acilis sorulari: hesap listesi yeniden okunsun mu, su an acik hesap kacinci?

    Secenekle verilen cevap sorulmaz. Terminal etkilesimli degilse (zamanlanmis gorev) sorulmaz:
    kayitli hesaplar kullanilir, acik hesap bilinmiyor sayilir.
    """
    from cocganimetbotu.orchestration.accounts import saved_accounts

    interactive = sys.stdin.isatty() if interactive is None else interactive
    saved = len(saved_accounts(store))
    if rescan is None:
        if saved == 0:
            typer.echo("Kayıtlı hesap yok: hesap listesi okunacak.")
            rescan = True
        elif interactive:
            rescan = _yes_no(
                f"Kayıtlı {saved} hesap var. Hesap listesi yeniden okunsun mu? (hesap ekleyip çıkardıysan evet)",
                default=False,
            )
        else:
            rescan = False
    if active is None and interactive:
        known = None if rescan else saved
        text = (f"Şu an oyunda açık olan hesap, ID DEĞİŞTİR listesinde kaçıncı? "
                f"({f'1-{known}' if known else 'sırası'}, 0: bilmiyorum)")
        while True:
            active = typer.prompt(text, default=0, type=int)
            if 0 <= active <= (known or 99):
                break
            typer.echo(f"Geçersiz sıra: {active}")
    return rescan, (active or None)


@app.command()
def switch(
    number: int = typer.Argument(..., min=1, help="Listedeki sırası (1: en üstteki hesap)."),
    rescan: bool = typer.Option(False, "--tara", help="Kayıtlı hesaplar olsa da hesap listesini yeniden oku."),
) -> None:
    """Saldırmadan yalnızca hesap değiştirir. Kayıtlı hesap yoksa (ya da --tara) önce listeyi okur."""
    from cocganimetbotu.orchestration import NavigationError, OperatorNeeded
    from cocganimetbotu.orchestration.accounts import ACCOUNT_PREFIX, AccountSwitcher
    from cocganimetbotu.orchestration.navigator import Navigator

    cfg = _cfg()
    with _device() as dev:
        ctx = _bot_context(dev)
        nav = Navigator(ctx)
        sw = AccountSwitcher(ctx, nav, nav.recovery, cfg.accounts, store=cfg.resolve(cfg.accounts.store))
        try:
            names = [] if rescan else sw.load()
            if names:
                typer.echo(f"kayıtlı {len(names)} hesap kullanılıyor ({cfg.accounts.store}/)")
            else:
                names = sw.discover()
                typer.echo(f"listede {len(names)} hesap bulundu (ad görüntüleri: {cfg.accounts.store}/)")
            name = f"{ACCOUNT_PREFIX}{number}"
            if name not in names:
                typer.echo(f"listede {number}. hesap yok", err=True)
                raise typer.Exit(1)
            obs = sw.switch_to(name)
        except (NavigationError, OperatorNeeded) as exc:
            typer.echo(f"başarısız: {exc}", err=True)
            raise typer.Exit(1) from None
    typer.echo(f"{name} hesabına geçildi: {obs.cls.screen.value}  istatistik: {ctx.stats}")


@app.command()
def farm(
    attacks: int = typer.Option(0, help="Bu kadar saldırıdan sonra dur (0: sınırsız)."),
    hours: float = typer.Option(0.0, help="Bu kadar saat sonra dur (0: sınırsız)."),
    threshold: Optional[int] = typer.Option(None, help="Altın+iksir eşiği; varsayılan attack.min_gold_elixir."),
    rescan: Optional[bool] = typer.Option(
        None, "--tara/--tarama", help="Hesap listesi yeniden okunsun mu (verilirse sorulmaz)."),
    active: Optional[int] = typer.Option(
        None, "--aktif", min=0, help="Şu an açık hesabın listedeki sırası, 0: bilinmiyor (verilirse sorulmaz)."),
) -> None:
    """Otonom ganimet döngüsü (ara → değerlendir → Sinsi Goblin saldırısı → köy). Ctrl+C ile durur."""
    import threading
    import time

    from cocganimetbotu import console
    from cocganimetbotu.notes import note, section, setup_notes
    from cocganimetbotu.orchestration import BotContext
    from cocganimetbotu.orchestration.farm import FarmBot
    from cocganimetbotu.perception.digits import DigitReader

    cfg = _cfg()
    if threshold is not None:
        cfg = cfg.model_copy(update={"attack": cfg.attack.model_copy(update={"min_gold_elixir": threshold})})
    limits = [f"{attacks} saldırı" if attacks else "", f"{hours:g} saat" if hours else ""]
    target = " ya da ".join(x for x in limits if x) or "sınırsız (Ctrl+C ile durur)"
    device = f"LDPlayer #{cfg.ldplayer.index} · {cfg.device.capture} {cfg.scrcpy.max_fps} FPS"
    acc = cfg.accounts
    accounts = (f"açık (hesaplar `hesaplar/` kaydından ya da listeden), altın ya da iksir {console.num(acc.switch_at)} "
                "olunca değişir" if acc.enabled else "kapalı (tek hesap)")
    console.banner(target, cfg.attack.min_gold_elixir, device, accounts)
    if acc.enabled:
        rescan, active = _account_questions(cfg.resolve(acc.store), rescan, active)
    setup_notes()
    section("koşu başladı")
    note("hedef: {} · eşik: {} altın+iksir · hesap değiştirme: {} · cihaz: {}", target,
         console.num(cfg.attack.min_gold_elixir), accounts, device)
    reader = DigitReader.load(PROJECT_ROOT / "assets" / "digits")
    stop = threading.Event()
    t0 = time.monotonic()
    from cocganimetbotu.telemetry import Telemetry

    telemetry = Telemetry(cfg.resolve(cfg.telemetry.dir)) if cfg.telemetry.enabled else Telemetry.disabled()
    with _device() as dev:
        ctx = BotContext.from_config(cfg, dev)
        ctx.telemetry = telemetry
        bot = FarmBot(ctx, reader, cfg.attack, max_attacks=attacks or None, max_seconds=hours * 3600 or None,
                      stop_event=stop, accounts=cfg.accounts, accounts_store=cfg.resolve(acc.store),
                      rescan_accounts=bool(rescan), current_account=active)
        try:
            result = bot.run()
        except KeyboardInterrupt:
            stop.set()
            result = bot.result
            result.stop_reason = "Ctrl+C"
        finally:
            telemetry.close(bot.result.stop_reason or "bot durdu")
    elapsed = time.monotonic() - t0
    console.summary(result, ctx.stats, elapsed)
    st = result.stats
    note("koşu bitti: {} · {} saldırı · +{} altın · +{} iksir · {} hesap değişimi · {} hata · süre {}",
         result.stop_reason, st.attacks, console.num(st.gold), console.num(st.elixir), result.account_switches,
         result.errors, console.duration(elapsed))
    if bot.switcher is not None and bot.switcher.rotation.exhausted:
        note("hesap durumu: {}", bot.switcher.rotation.summary())
    if telemetry.enabled and telemetry.touched:
        _write_reports(telemetry.root, telemetry.touched)


def _write_reports(root: Path, accounts=None) -> None:
    from cocganimetbotu.telemetry_report import build

    try:
        written = build(root, accounts)
    except Exception as exc:     # rapor yazilamamasi kosuyu bozmasin
        typer.echo(f"hesap raporu yazılamadı: {exc}", err=True)
        return
    if written:
        typer.echo(f"hesap verileri: {root / 'index.html'} ({len(written) - 1} hesap raporu güncellendi)")


@app.command()
def report(
    account: Optional[str] = typer.Argument(None, help="Yalnızca bu hesabın raporu (ör. hesap3); boş: hepsi."),
) -> None:
    """Hesap verilerinden raporları yeniden yazar: hesap_verileri/<hesap>/rapor.html ve index.html."""
    cfg = _cfg()
    root = cfg.resolve(cfg.telemetry.dir)
    if not root.exists():
        typer.echo(f"{root} yok: önce bot çalışmalı (farm).")
        raise typer.Exit(1)
    _write_reports(root, [account] if account else None)


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except AttributeError:
            pass
    app()


if __name__ == "__main__":
    main()
