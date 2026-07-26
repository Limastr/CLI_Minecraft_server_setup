#!/usr/bin/env python3
"""Minecraft Server Setup CLI — автоматизация создания Minecraft сервера."""

import subprocess
import sys
import os
import urllib.request
import json
import zipfile
from pathlib import Path

CORES = {
    "1": {"name": "Purpur", "api_type": "purpur", "desc": "Производительный, плагины, тонкая настройка",
           "info": "Purpur — форк Paper. Поддержка всех плагинов Spigot/Paper. Уникальные опции: поведение мобов, FPS, рендеринг. Автоматическое скачивание через API.", "auto": True},
     "2": {"name": "Paper", "api_type": "papermc", "desc": "Производительный, плагины (Spigot API)",
           "info": "Paper — популярное производительное ядро. Оптимизации: многопоточность, кэширование. Совместимость со Spigot плагинами. Скачивание через API v3 с выбором версии.", "auto": True},
     "3": {"name": "Folia", "api_type": "papermc", "desc": "Мультипоточный",
           "info": "Folia — экспериментальное ядро от Paper. Настоящая многопоточность chunk-ов. Идеально для 100+ игроков. Версии: 1.19.4+. Скачивание через API v3.", "auto": True},
     "4": {"name": "Vanilla", "api_type": "vanilla", "desc": "Официальный сервер от Mojang",
           "info": "Vanilla — оригинальный сервер. Без оптимизаций. Максимальная совместимость. Нет плагинов. Скачивание через Mojang API.", "auto": True},
     "5": {"name": "Spigot", "api_type": "spigot", "desc": "Классическое ядро с плагинами",
           "info": "Spigot — классическое ядро. Поддержка плагинов Spigot API. Оптимизации. Скачивание через getbukkit.org.", "auto": True},
}

# ─── Core handlers (unified API for each core type) ─────────────────────────

CORE_HANDLERS = {
    "purpur": {
        "fetch": lambda _: fetch_purpur_versions(),
        "download": lambda _, v: (get_purpur_download_url(v), f"purpur-{v}.jar"),
        "grouped": False,
        "fallback": "https://purpurmc.org/downloads/",
    },
    "papermc": {
        "fetch": lambda project: fetch_papermc_versions(project),
        "download": lambda project, v: get_papermc_download(project, v),
        "grouped": True,
        "fallback": "https://papermc.io/downloads",
    },
    "vanilla": {
        "fetch": lambda _: fetch_vanilla_versions(),
        "download": lambda _, v: (get_vanilla_download_url(v), f"vanilla-{v}.jar"),
        "grouped": False,
        "fallback": "https://www.minecraft.net/en-us/download/server",
    },
    "spigot": {
        "fetch": lambda _: fetch_spigot_versions_list(),
        "download": lambda _, v: get_spigot_download(_, v),
        "grouped": False,
        "fallback": "https://getbukkit.org/download/spigot",
    },
}

_spigot_versions_cache: list[tuple[str, str]] = []

def flush():
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except:
        pass

def clear_screen():
    os.system("cls" if os.name == "nt" else "clear")

def print_header():
    clear_screen()
    print("=" * 55)
    print("        MC Server Setup — CLI утилита")
    print("=" * 55)
    print()

def _safe_input(prompt: str = "") -> str:
    """Безопасный input через msvcrt — обходит повреждённый stdin после subprocess."""
    if os.name != "nt":
        return input(prompt)
    try:
        import msvcrt
        if prompt:
            sys.stdout.write(prompt)
            sys.stdout.flush()
        line = ""
        while True:
            ch = msvcrt.getwch()
            if ch in ("\r", "\n"):
                sys.stdout.write("\n")
                sys.stdout.flush()
                return line
            elif ch == "\b":
                if line:
                    line = line[:-1]
                    sys.stdout.write("\b \b")
                    sys.stdout.flush()
            elif ch == "\x03":
                raise KeyboardInterrupt
            else:
                line += ch
                sys.stdout.write(ch)
                sys.stdout.flush()
    except ImportError:
        return input(prompt)

def _api_get(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "MCServerSetup/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())

def download_file(url: str, filepath: Path, label: str) -> bool:
    print(f"\n  Скачивание {label}...")
    flush()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "MCServerSetup/1.0"})
        with urllib.request.urlopen(req, timeout=300) as resp:
            total = resp.headers.get("Content-Length")
            total = int(total) if total else None
            with open(filepath, "wb") as f:
                downloaded = 0
                while True:
                    chunk = resp.read(8192)
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total:
                        pct = (downloaded / total) * 100
                        print(f"\r  Прогресс: {pct:.1f}%", end="", flush=True)
                    else:
                        print(f"\r  Скачано: {downloaded // 1024} KB", end="", flush=True)
        print("\n  Готово!")
        flush()
        return True
    except Exception as e:
        print(f"\n  Ошибка скачивания: {e}")
        flush()
        return False

# ─── Выбор директории ────────────────────────────────────────────────────────

def select_directory() -> Path | None:
    print("Выберите папку для сервера:\n")
    print("  [1] Текущая папка (где находится скрипт)")
    print("  [2] Указать свою папку")
    print()
    flush()
    while True:
        choice = input("Ваш выбор (1/2): ").strip()
        if choice == "1":
            return Path.cwd()
        if choice == "2":
            path_str = input("\n  Введите полный путь к папке: ").strip().strip('"').strip("'")
            if not path_str:
                print("  Путь не может быть пустым.")
                continue
            path = Path(path_str)
            if path.exists() and not path.is_dir():
                print(f"  {path} — это файл, а не папка.")
                continue
            if not path.exists():
                answer = input(f"  Папка {path} не существует. Создать? (да/нет): ").strip().lower()
                if answer not in ("да", "yes", "y", "д"):
                    continue
                try:
                    path.mkdir(parents=True, exist_ok=True)
                    print(f"  Папка создана: {path}")
                except Exception as e:
                    print(f"  Ошибка создания папки: {e}")
                    continue
            return path
        print("  Неверный выбор. Введите 1 или 2.")

# ─── Выбор ядра ──────────────────────────────────────────────────────────────

def show_core_info(core_key: str):
    core = CORES[core_key]
    print(f"\n{'=' * 55}")
    print(f"  {core['name']}")
    print(f"{'=' * 55}")
    print(f"\n  {core['info']}")
    print()
    flush()
    input("  Нажмите Enter для возврата к выбору ядер...")

def select_core() -> tuple[str, str] | None:
    while True:
        print("Выберите ядро сервера:\n")
        for key, core in CORES.items():
            auto_tag = " [авто]" if core["auto"] else " [вручную]"
            print(f"  [{key}] {core['name']} — {core['desc']}{auto_tag}")
        print(f"  [6] Своё ядро (.jar файл)")
        print()
        print("  [0] Назад к выбору директории")
        print("  [i] Информация о ядре (введите номер, затем 'i')")
        print()
        flush()
        choice = input("Ваш выбор: ").strip().lower()
        if choice == "0":
            return None
        if choice.endswith("i") and choice[:-1] in CORES:
            show_core_info(choice[:-1])
            continue
        if choice in CORES:
            return (choice, None)
        if choice == "6":
            result = select_custom_core()
            if result is not None:
                return result
            continue
        print("  Неверный выбор.\n")

def select_custom_core() -> tuple[str, str] | None:
    while True:
        print("  Поиск .jar файлов...")
        flush()
        try:
            jar_files = sorted(
                Path(p) for p in os.listdir(".")
                if p.lower().endswith(".jar") and Path(p).is_file()
            )
        except Exception:
            jar_files = []
        if not jar_files:
            print("  .jar файлы не найдены.")
            print("  Положите .jar файл ядра в папку сервера.")
            flush()
            c = input("  Enter = повторить поиск, 0 = назад: ").strip()
            if c == "0":
                return None
            continue
        print("\n  Найденные .jar файлы:\n")
        for i, jar in enumerate(jar_files, 1):
            try:
                size_mb = jar.stat().st_size / (1024 * 1024)
                print(f"    [{i}] {jar.name} ({size_mb:.1f} MB)")
            except OSError:
                print(f"    [{i}] {jar.name} (недоступен)")
        print()
        print("  [0] Назад к выбору ядер")
        print()
        flush()
        while True:
            choice = input("  Выберите файл: ").strip()
            if choice == "0":
                return None
            try:
                idx = int(choice) - 1
                if 0 <= idx < len(jar_files):
                    selected = jar_files[idx]
                    return ("custom", selected.name)
            except ValueError:
                pass
            print("  Неверный выбор.")

# ─── Выбор версии ────────────────────────────────────────────────────────────

def detect_version_from_jar(jar_name: str) -> str | None:
    """Пытается извлечь версию Minecraft из имени .jar файла."""
    import re
    m = re.search(r"forge[_-](\d+\.\d+(?:\.\d+)?)", jar_name, re.IGNORECASE)
    if m:
        return m.group(1)
    m = re.search(r"(?:paper|purpur|pufferfish)[_-](\d+\.\d+(?:\.\d+)?)", jar_name, re.IGNORECASE)
    if m:
        return m.group(1)
    m = re.search(r"mc[_-]?(\d+\.\d+(?:\.\d+)?)", jar_name, re.IGNORECASE)
    if m:
        return m.group(1)
    m = re.search(r"(\d+\.\d+(?:\.\d+)?)", jar_name)
    if m:
        return m.group(1)
    return None

def select_version() -> str | None:
    import re
    print("  Введите '0' для возврата к выбору ядра.\n")
    flush()
    while True:
        version = input("Версия Minecraft (например 1.20.4): ").strip()
        if version == "0":
            return None
        parts = version.split(".")
        if all(re.match(r"^\d+$", p) for p in parts):
            return version
        print("  Неверный формат. Используйте X.Y.Z (например 1.20.4)")
        continue

def pick_version(versions, grouped: bool, core_name: str) -> str | None:
    if grouped:
        while True:
            family_list = sorted(versions.keys(), reverse=True)
            print(f"\n  {core_name} — выбор версии:\n")
            for i, fam in enumerate(family_list, 1):
                print(f"    [{i}] {fam} ({len(versions[fam])} сборок)")
            print("    [0] Назад\n")
            flush()
            c = input("  Выберите семейство: ").strip()
            if c == "0":
                return None
            try:
                fidx = int(c) - 1
                if 0 <= fidx < len(family_list):
                    family = family_list[fidx]
                    ver_list = versions[family]
                    while True:
                        print(f"\n  Версии {family}:\n")
                        for i, v in enumerate(ver_list, 1):
                            print(f"    [{i}] {v}")
                        print("    [0] Назад к семействам\n")
                        flush()
                        vc = input("  Выберите версию: ").strip()
                        if vc == "0":
                            break
                        try:
                            vidx = int(vc) - 1
                            if 0 <= vidx < len(ver_list):
                                return ver_list[vidx]
                        except ValueError:
                            pass
                        print("  Неверный выбор.")
            except ValueError:
                pass
            print("  Неверный выбор.")
    else:
        print(f"\n  {core_name} — доступные версии:\n")
        for i, v in enumerate(versions, 1):
            print(f"    [{i}] {v}")
        print("    [0] Назад\n")
        flush()
        while True:
            c = input("  Выберите версию: ").strip()
            if c == "0":
                return None
            try:
                idx = int(c) - 1
                if 0 <= idx < len(versions):
                    return versions[idx]
            except ValueError:
                pass
            print("  Неверный выбор.")

# ─── Java ─────────────────────────────────────────────────────────────────────

_JAVA_RULES_CACHE: list[tuple[str, int]] | None = None

def _version_key(v: str) -> tuple[int, ...]:
    import re
    parts = v.strip().split(".")
    key: list[int] = []
    for p in parts:
        p = p.strip()
        if p in ("x", "X"):
            key.append(999999)
        else:
            m = re.match(r"(\d+)", p)
            key.append(int(m.group(1)) if m else 0)
    return tuple(key)

def _version_in_range(version: str, rule_range: str) -> bool:
    rule_range = rule_range.strip()
    if "и новее" in rule_range:
        lo = _version_key(rule_range.replace("и новее", "").strip())
        return _version_key(version) >= lo
    if "—" in rule_range:
        parts = rule_range.split("—", 1)
        lo = _version_key(parts[0].strip())
        hi = _version_key(parts[1].strip())
        vk = _version_key(version)
        return lo <= vk <= hi
    return _version_key(version) == _version_key(rule_range)

def fetch_java_version_map() -> list[tuple[str, int]] | None:
    import re, ssl
    ctx = ssl._create_unverified_context()
    try:
        req = urllib.request.Request(
            "https://wiki.faithnode.com/resources/minecraft/recommended-java",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
            html = resp.read().decode("utf-8")
        tbody = re.search(r"<tbody>(.*?)</tbody>", html, re.DOTALL)
        if not tbody:
            return None
        rows = re.findall(r"<tr>(.*?)</tr>", tbody.group(1), re.DOTALL)
        result: list[tuple[str, int]] = []
        for row in rows:
            tds = re.findall(r"<td[^>]*>(.*?)</td>", row, re.DOTALL)
            if len(tds) >= 3:
                mc_text = re.sub(r"<[^>]+>", "", tds[0]).strip()
                java_text = re.sub(r"<[^>]+>", "", tds[2]).strip()
                m = re.search(r"Java\s+(\d+)", java_text)
                if m:
                    result.append((mc_text, int(m.group(1))))
        return result if result else None
    except Exception:
        return None

_HARDCODED_RULES: list[tuple[str, int]] = [
    ("26.1 и новее", 25),
    ("1.20.5 — 1.21.x", 21),
    ("1.18 — 1.20.4", 17),
    ("1.17 — 1.17.1", 16),
    ("1.12 — 1.16.5", 8),
    ("1.6.1 — 1.11.2", 8),
    ("pre-Classic — 1.5.2", 8),
]

def get_java_version_for_mc(mc_version: str) -> int:
    global _JAVA_RULES_CACHE
    rules = _JAVA_RULES_CACHE
    if rules is None:
        fetched = fetch_java_version_map()
        rules = fetched if fetched else _HARDCODED_RULES
        _JAVA_RULES_CACHE = rules
    for rule_range, java_ver in rules:
        if _version_in_range(mc_version, rule_range):
            return java_ver
    return 21

def get_installed_java_version() -> int | None:
    try:
        result = subprocess.run(["java", "-version"], capture_output=True, text=True, timeout=10)
        output = result.stderr + result.stdout
        for line in output.splitlines():
            if "version" in line.lower():
                version_str = line.split('"')[1] if '"' in line else ""
                return int(version_str.split(".")[0])
    except:
        return None
    return None

def _find_java_in_dir(java_dir: Path, required_version: int) -> str | None:
    if not java_dir.is_dir():
        return None
    import re
    for item in java_dir.iterdir():
        if not item.is_dir():
            continue
        java_exe = item / "bin" / "java.exe"
        if not java_exe.exists():
            continue
        m = re.match(r"jdk[_-]?(\d+)", item.name, re.IGNORECASE)
        if m and int(m.group(1)) == required_version:
            return str(java_exe)
    return None

def download_java(required_version: int, java_dir: Path) -> str | None:
    java_dir.mkdir(exist_ok=True)
    existing = _find_java_in_dir(java_dir, required_version)
    if existing:
        print(f"  Java {required_version} уже есть в {java_dir.name}/")
        return existing
    print(f"\n  Скачивание Java {required_version} через Adoptium...")
    flush()
    try:
        data = _api_get(
            f"https://api.adoptium.net/v3/assets/latest/{required_version}/hotspot"
            "?architecture=x64&image_type=jdk&os=windows&vendor=eclipse"
        )
    except Exception as e:
        print(f"  Ошибка Adoptium API: {e}")
        return None
    if not data:
        print("  Нет доступных сборок Java.")
        return None
    asset = data[0]["binary"]
    zip_info = asset["package"]
    zip_url = zip_info["link"]
    zip_name = zip_info["name"]
    size_mb = zip_info["size"] / (1024 * 1024)
    print(f"  Найдено: {data[0]['release_name']} ({size_mb:.0f} MB)")
    zip_path = java_dir / zip_name
    if not download_file(zip_url, zip_path, f"Java {required_version}"):
        return None
    print("  Распаковка...")
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(java_dir)
        zip_path.unlink()
        found = _find_java_in_dir(java_dir, required_version)
        if found:
            print(f"  Java установлена: {Path(found).parent.parent.name}")
            return found
        print("  java.exe не найден.")
        return None
    except Exception as e:
        print(f"  Ошибка распаковки: {e}")
        return None

def ensure_java(required_version: int, java_dir: Path) -> str | None:
    installed = get_installed_java_version()
    if installed == required_version:
        print(f"\n  Java {required_version} уже установлена в системе.")
        return "java"
    local = _find_java_in_dir(java_dir, required_version)
    if local:
        print(f"\n  Java {required_version} уже установлена в папке сервера.")
        return local
    print(f"\n  Требуется Java {required_version}, найдена: Java {installed or 'не найдена'}.")
    flush()
    answer = input("  Скачать автоматически? (да/нет): ").strip().lower()
    if answer not in ("да", "yes", "y", "д"):
        while True:
            print()
            print(f"  Ручное скачивание Java {required_version}:")
            print(f"  Adoptium: https://adoptium.net/temurin/releases/?version={required_version}")
            print(f"  Oracle: https://www.oracle.com/java/technologies/downloads/")
            print()
            print(f"  Скачайте и установите JDK {required_version}.")
            print(f"  'a' = скачать автоматически, Enter = проверить, q = отмена")
            flush()
            choice = input("  > ").strip().lower()
            if choice == "q":
                return None
            if choice == "a":
                return download_java(required_version, java_dir)
            installed = get_installed_java_version()
            if installed == required_version:
                print(f"  Java {required_version} обнаружена!")
                return "java"
            print(f"  Java {required_version} не найдена.")
            retry = input("  Попробовать снова? (a/Enter/q): ").strip().lower()
            if retry == "a":
                return download_java(required_version, java_dir)
            if retry == "q":
                return None
    return download_java(required_version, java_dir)

# ─── Скачивание сервера ──────────────────────────────────────────────────────

def get_purpur_download_url(version: str) -> str | None:
    api = "https://api.purpurmc.org/v2/purpur"
    try:
        data = _api_get(api)
        if version not in data.get("versions", []):
            print(f"  Версия {version} не найдена в Purpur.")
            return None
    except Exception as e:
        print(f"  [Purpur] {e}")
        return None
    try:
        builds_data = _api_get(f"{api}/{version}")
        return f"{api}/{version}/{builds_data['builds']['latest']}/download"
    except Exception as e:
        print(f"  [Purpur] {e}")
        return None

def get_vanilla_download_url(version: str) -> str | None:
    try:
        manifest = _api_get("https://launchermeta.mojang.com/mc/game/version_manifest.json")
        for v in manifest["versions"]:
            if v["id"] == version:
                version_data = _api_get(v["url"])
                return version_data["downloads"]["server"]["url"]
        print(f"  Версия {version} не найдена.")
        return None
    except Exception as e:
        print(f"  [Vanilla] {e}")
        return None

# ─── Version fetching (unified for all core types) ──────────────────────────

def fetch_purpur_versions() -> list[str] | None:
    try:
        data = _api_get("https://api.purpurmc.org/v2/purpur")
        versions = data.get("versions", [])
        return sorted(versions, reverse=True) if versions else None
    except Exception as e:
        print(f"  [Purpur] {e}")
        return None

def fetch_vanilla_versions() -> list[str] | None:
    try:
        manifest = _api_get("https://launchermeta.mojang.com/mc/game/version_manifest.json")
        versions = [v["id"] for v in manifest.get("versions", []) if v.get("type") == "release"]
        return sorted(versions, reverse=True) if versions else None
    except Exception as e:
        print(f"  [Vanilla] {e}")
        return None

def fetch_papermc_versions(project: str) -> dict[str, list[str]] | None:
    try:
        data = _api_get(f"https://fill.papermc.io/v3/projects/{project}")
        versions = data.get("versions")
        return versions if versions else None
    except Exception as e:
        print(f"  [{project.capitalize()}] {e}")
        return None

def get_papermc_download(project: str, version: str) -> tuple[str, str] | None:
    try:
        build = _api_get(
            f"https://fill.papermc.io/v3/projects/{project}/versions/{version}/builds/latest"
        )
        dl = build.get("downloads", {}).get("server:default", {})
        dl_url = dl.get("url")
        jar_name = dl.get("name", f"{project}-{version}.jar")
        if dl_url:
            return dl_url, jar_name
    except Exception as e:
        print(f"  [{project.capitalize()}] {e}")
        return None
    return None

def get_spigot_versions_from_web() -> list[tuple[str, str]]:
    """Скрейпит getbukkit.org для получения версий Spigot.
    Возвращает [(version, download_url), ...]."""
    try:
        import re
        import html as html_mod
        url = "https://getbukkit.org/download/spigot"
        req = urllib.request.Request(url, headers={"User-Agent": "MCServerSetup/1.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
        decoded = html_mod.unescape(raw)

        # Ищем пары: версия + ссылка на скачивание
        # Паттерн: <h2>ВЕРСИЯ</h2> ... <a href="ССЫЛКА" ... Download
        pattern = r'<h2>([\d.]+)</h2>.*?<a\s+href="(https://getbukkit\.org/get/[^"]+)"'
        matches = re.findall(pattern, decoded, re.DOTALL)

        result = []
        seen = set()
        for ver, url in matches:
            if ver not in seen:
                seen.add(ver)
                result.append((ver, url))
        return result
    except Exception as e:
        print(f"  [Spigot] {e}")
        return []

def fetch_spigot_versions_list() -> list[str]:
    global _spigot_versions_cache
    _spigot_versions_cache = get_spigot_versions_from_web()
    return [v for v, _ in _spigot_versions_cache]

def get_spigot_download(_project: str | None, version: str) -> tuple[str, str] | None:
    for v, url in _spigot_versions_cache:
        if v == version:
            return url, f"spigot-{v}.jar"
    return None

# ─── EULA ─────────────────────────────────────────────────────────────────────

def handle_eula(jar_name: str, java_path: str) -> bool:
    """Обработка EULA: первый запуск, принятие, повтор при ошибке."""
    eula_path = Path("eula.txt")
    if eula_path.exists() and "eula=true" in eula_path.read_text(encoding="utf-8"):
        print("\n  EULA уже принята.")
        return True

    while True:
        print("\n  Первый запуск для создания eula.txt...")
        print("  (Сервер запустится и остановится из-за EULA)")
        flush()
        try:
            proc = subprocess.Popen(
                [java_path, "-jar", jar_name, "nogui"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
            )
            import time
            start = time.time()
            while time.time() - start < 120:
                if proc.poll() is not None:
                    break
                try:
                    line = proc.stdout.readline()
                    if line:
                        print(f"    {line}", end="")
                        flush()
                        if "eula" in line.lower():
                            time.sleep(1)
                            break
                except:
                    time.sleep(0.1)
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except:
                    proc.kill()
        except FileNotFoundError:
            print("  Java не найдена.")
            return False
        except Exception as e:
            print(f"  Ошибка: {e}")

        if not eula_path.exists():
            print("\n  Файл eula.txt не создан.")
            print("  Возможные причины:")
            print("  — Неправильная версия Java")
            print("  — Повреждённый .jar файл")
            print("  — Нет прав на запись в папку")
            flush()
            if not ask_yes_no("Попробовать снова?"):
                return False
            continue

        print("\n  EULA Minecraft: https://aka.ms/MinecraftEULA")
        flush()
        if not ask_yes_no("Принимаете EULA?"):
            print("  EULA не принята.")
            return False
        eula_path.write_text("eula=true\n", encoding="utf-8")
        print("  EULA принята.")
        return True

# ─── Настройка сервера ───────────────────────────────────────────────────────

def read_server_properties() -> dict:
    props = {}
    path = Path("server.properties")
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                props[key.strip()] = value.strip()
    return props

def write_server_properties(props: dict):
    lines = ["#Minecraft server properties", "#Generated by MC Server Setup", ""]
    for key, value in props.items():
        lines.append(f"{key}={value}")
    Path("server.properties").write_text("\n".join(lines) + "\n", encoding="utf-8")

def ask_choice(prompt: str, options: list[str], default: str | None = None) -> str:
    print(f"\n  {prompt}")
    for i, opt in enumerate(options, 1):
        marker = " (по умолчанию)" if opt == default else ""
        print(f"    [{i}] {opt}{marker}")
    print()
    flush()
    while True:
        choice = input("  Ваш выбор: ").strip()
        if not choice and default:
            return default
        try:
            idx = int(choice) - 1
            if 0 <= idx < len(options):
                return options[idx]
        except ValueError:
            pass
        print("  Неверный выбор.")

def ask_int(prompt: str, default: int, min_val: int = 1, max_val: int = 1000) -> int:
    while True:
        flush()
        val = input(f"  {prompt} [{default}]: ").strip()
        if not val:
            return default
        try:
            num = int(val)
            if min_val <= num <= max_val:
                return num
            print(f"  Значение от {min_val} до {max_val}.")
        except ValueError:
            print("  Введите число.")

def ask_yes_no(prompt: str, default: bool = False) -> bool:
    """Вопрос да/нет. Сокращения: д=да, н=нет, y=yes. Цикл до корректного ввода."""
    if default:
        options = "[да] / нет"
    else:
        options = "да / [нет]"
    while True:
        flush()
        answer = input(f"  {prompt} {options}: ").strip().lower()
        if not answer:
            return default
        if answer in ("да", "yes", "y", "д"):
            return True
        if answer in ("нет", "no", "н"):
            return False
        print("  Введите 'да' или 'нет' (yes/no).")

def configure_ram(jar_name: str, java_path: str) -> int:
    bat_path = Path("start.bat")
    current_mb = 2048
    if bat_path.exists():
        content = bat_path.read_text(encoding="utf-8")
        for part in content.split():
            if part.startswith("-Xmx") and part.endswith("M"):
                try:
                    current_mb = int(part[4:-1])
                except ValueError:
                    pass
    print(f"\n  Текущее выделение ОЗУ: {current_mb} MB")
    print("  Рекомендации:")
    print("    — 2-4 GB (2048-4096 MB) для 1-10 игроков")
    print("    — 4-8 GB (4096-8192 MB) для 10-30 игроков")
    print("    — 8-16 GB (8192-16384 MB) для 30+ игроков")
    print()
    return ask_int("Выделить ОЗУ (MB):", current_mb, 512, 65536)

def create_start_bat(jar_name: str, java_path: str, ram_mb: int):
    java_rel = java_path
    if java_rel != "java" and Path(java_rel).exists():
        java_rel = str(Path(java_rel).relative_to(Path.cwd()))
    content = f"""@echo off
title Minecraft Server
echo Запуск сервера ({ram_mb} MB ОЗУ)...
"{java_rel}" -Xmx{ram_mb}M -Xms{ram_mb}M -jar {jar_name} nogui
echo.
echo Сервер остановлен.
pause
"""
    Path("start.bat").write_text(content, encoding="utf-8")
    print(f"  Создан start.bat ({ram_mb} MB ОЗУ)")


def ensure_start_bat(jar_name: str, java_path: str):
    if not Path("start.bat").exists():
        create_start_bat(jar_name, java_path, 2048)


def configure_server(jar_name: str, java_path: str) -> bool:
    props = read_server_properties()
    print()
    print("=" * 55)
    print("  НАСТРОЙКА СЕРВЕРА")
    print("=" * 55)
    flush()

    props["gamemode"] = ask_choice("Режим игры:", ["survival", "creative", "adventure", "spectator"], props.get("gamemode", "survival"))
    props["difficulty"] = ask_choice("Сложность:", ["peaceful", "easy", "normal", "hard"], props.get("difficulty", "normal"))
    props["hardcore"] = str(ask_yes_no("Хардкорный режим?", props.get("hardcore", "false") == "true")).lower()

    print("\n  Прорисовка чанков — как далеко игрок видит terrain (2-32).")
    props["view-distance"] = str(ask_int("View distance:", int(props.get("view-distance", "10")), 2, 32))
    print("\n  Симуляция чанков — где происходит обработка (2-32).")
    props["simulation-distance"] = str(ask_int("Simulation distance:", int(props.get("simulation-distance", "10")), 2, 32))
    props["max-players"] = str(ask_int("Максимум игроков:", int(props.get("max-players", "20")), 1, 1000))
    props["server-port"] = str(ask_int("Порт сервера:", int(props.get("server-port", "25565")), 1, 65535))
    props["white-list"] = str(ask_yes_no("Белый список?", props.get("white-list", "false") == "true")).lower()

    print("\n  online-mode = true → лицензия, false → пиратка")
    props["online-mode"] = str(ask_yes_no("Только лицензия?", props.get("online-mode", "true") == "true")).lower()

    print("\n" + "-" * 55)
    print("  НАСТРОЙКА МИРА")
    print("-" * 55)
    print()
    print("  [1] Оставить текущий")
    print("  [2] Загрузить свой мир")
    print("  [3] Обычный")
    print("  [4] Плоский (flat)")
    print("  [5] Пустой (void)")
    print()
    flush()
    wc = input("  Ваш выбор (1-5): ").strip()

    if wc == "2":
        wp = input("\n  Путь к папке мира: ").strip().strip('"').strip("'")
        if wp:
            import shutil
            src = Path(wp)
            if not src.exists():
                print(f"  Путь не существует.")
            else:
                world_src = None
                if (src / "level.dat").exists():
                    world_src = src
                else:
                    for child in src.iterdir():
                        if child.is_dir() and (child / "level.dat").exists():
                            world_src = child
                            break
                if world_src:
                    dst = Path("world")
                    if dst.exists() and dst.is_dir():
                        shutil.rmtree(dst)
                    shutil.copytree(world_src, dst)
                    props["level-name"] = "world"
                    props.pop("level-type", None)
                    props.pop("generator-settings", None)
                    print("  Мир установлен.")
                else:
                    print("  level.dat не найден.")
    elif wc in ("3", "4", "5"):
        old = Path(props.get("level-name", "world"))
        if old.exists() and old.is_dir():
            import shutil
            shutil.rmtree(old)
        props["level-name"] = "world"
        if wc == "3":
            props["level-type"] = "minecraft:normal"
        elif wc == "4":
            props["level-type"] = "minecraft:flat"
            props["generator-settings"] = json.dumps({"layers": [{"height": 1, "block": "minecraft:grass_block"}], "biome": "minecraft:plains"})
        elif wc == "5":
            props["level-type"] = "minecraft:flat"
            props["generator-settings"] = json.dumps({"layers": [], "biome": "minecraft:the_void"})

    write_server_properties(props)
    print("\n  Настройки сохранены в server.properties.")

    print("\n" + "-" * 55)
    print("  НАСТРОЙКА ОЗУ")
    print("-" * 55)
    ram_mb = configure_ram(jar_name, java_path)
    create_start_bat(jar_name, java_path, ram_mb)

    print("\n  Настройка завершена.")
    flush()
    return True

# ─── Core setup (unified) ───────────────────────────────────────────────────

def is_installer_jar(jar_path: Path) -> bool:
    name = jar_path.name.lower()
    if "-installer" in name or "-install" in name:
        return True
    try:
        with zipfile.ZipFile(jar_path) as zf:
            if "META-INF/MANIFEST.MF" in zf.namelist():
                manifest = zf.read("META-INF/MANIFEST.MF").decode("utf-8", errors="ignore")
                if "installer" in manifest.lower():
                    return True
    except Exception:
        pass
    return False

def find_new_jar(before: set[str]) -> str | None:
    after = {f.name for f in Path(".").iterdir() if f.suffix.lower() == ".jar"}
    new = after - before
    candidates = [n for n in new if "server" in n.lower()]
    if candidates:
        return sorted(candidates)[0]
    if new:
        return sorted(new)[0]
    return None

def setup_core(server_dir: Path, core_info: dict | None, custom_jar: str | None) -> tuple | None:
    if core_info is None:
        jar_name = custom_jar

        if is_installer_jar(server_dir / jar_name):
            print("\n  Данный .jar файл является установщиком.")
            flush()
            mode = input("  Выполнить установку? Enter = да, 0 = назад: ").strip()
            if mode == "0":
                return None
            before = {f.name for f in Path(".").iterdir() if f.suffix.lower() == ".jar"}
            manual_select = False
            while True:
                print("  Запуск установщика...")
                flush()
                subprocess.run(["java", "-jar", jar_name])
                print()
                new_jar = find_new_jar(before)
                if new_jar:
                    jar_name = new_jar
                    print(f"  Обнаружен сервер: {jar_name}")
                    break
                print("  Новый .jar файл не найден.")
                flush()
                ans = input("  Запустить установщик повторно? Enter = да, 0 = нет, q - Повторить поиск jar файла сервера: ").strip().lower()
                if ans == "0":
                    return None
                if ans == "q":
                    jars = sorted(Path(".").glob("*.jar"))
                    print()
                    for i, f in enumerate(jars, 1):
                        size = f.stat().st_size / (1024 * 1024)
                        print(f"    [{i}] {f.name} ({size:.1f} MB)")
                    print()
                    flush()
                    pick = input("  Выберите файл (Enter = отмена): ").strip()
                    if pick.isdigit() and 1 <= int(pick) <= len(jars):
                        jar_name = jars[int(pick) - 1].name
                        manual_select = True
                        break
                    return None
            if not manual_select and not ask_yes_no("Приступить к созданию сервера?"):
                return None

        version = detect_version_from_jar(jar_name)
        if not version:
            version = select_version()
        if version is None:
            return None
        java_version = get_java_version_for_mc(version)
        print(f"  Требуется Java {java_version}")
        java_path = ensure_java(java_version, server_dir / "java")
        if not java_path:
            return None

        return version, jar_name, java_path

    core_name = core_info["name"]
    api_type = core_info["api_type"]
    handler = CORE_HANDLERS[api_type]
    project = core_name.lower() if api_type == "papermc" else None

    version = None
    if handler["fetch"]:
        versions_data = handler["fetch"](project)
        if versions_data:
            version = pick_version(versions_data, handler["grouped"], core_name)
            if version is None:
                return None

    if version is None:
        print(f"\n  {core_name} — список версий через API недоступен.")
        print(f"  Скачайте ядро вручную: {handler['fallback']}")
        input("\n  Нажмите Enter для возврата к выбору ядра...")
        return None

    download_url = None
    jar_name = f"{core_name.lower()}-{version}.jar"

    if handler["download"]:
        dl_result = handler["download"](project, version)
        if dl_result:
            download_url, jar_name = dl_result

    jar_path = Path(jar_name)
    if download_url:
        if jar_path.exists():
            print(f"\n  {jar_name} уже существует.")
            if ask_yes_no("Скачать заново?"):
                if not download_file(download_url, jar_path, jar_name):
                    return None
        else:
            if not download_file(download_url, jar_path, jar_name):
                return None
    else:
        if not jar_path.exists():
            print(f"\n  {core_name} — нет ссылки для автоскачивания.")
            print(f"  Скачайте {jar_name} и положите в папку сервера.")
            input("  Нажмите Enter после загрузки...")
            if not jar_path.exists():
                print("  .jar не найден.")
                return None

    java_version = get_java_version_for_mc(version)
    print(f"  Требуется Java {java_version}")
    java_path = ensure_java(java_version, server_dir / "java")
    if not java_path:
        return None

    print(f"  Используем: {jar_name}")
    return version, jar_name, java_path

# ─── Запуск сервера ──────────────────────────────────────────────────────────

def start_server(jar_name: str, java_path: str) -> str:
    """Запускает сервер. Возвращает 'configure', 'exit' или 'restart'."""
    print("\n  Запуск сервера...")
    print("  Введите 'stop' чтобы продолжить настройку сервера.")
    print("=" * 55)
    flush()

    bat_path = Path("start.bat")
    ram_args = []
    if bat_path.exists():
        content = bat_path.read_text(encoding="utf-8")
        for part in content.split():
            if part.startswith("-Xmx") or part.startswith("-Xms"):
                ram_args.append(part)

    cmd = [java_path] + ram_args + ["-jar", jar_name, "nogui"]
    try:
        proc = subprocess.Popen(cmd)
        proc.wait()
    except FileNotFoundError:
        print("  Java не найдена.")
        return "exit"
    except KeyboardInterrupt:
        print("\n  Сервер остановлен.")
        return "restart"
    except Exception as e:
        print(f"  Ошибка: {e}")
        return "restart"

    # После завершения сервера stdin повреждён — подменяем input на безопасный
    import builtins
    builtins.input = _safe_input

    print("\n" + "=" * 55)
    print("  Сервер остановлен.")
    print("=" * 55)
    ensure_start_bat(jar_name, java_path)
    print()
    print("  Что дальше?")
    print("    [1] Настроить сервер")
    print("    [2] Завершить")
    print()
    flush()
    choice = input("  Ваш выбор: ").strip()
    if choice == "1":
        return "configure"
    return "exit"

# ─── Главный цикл ────────────────────────────────────────────────────────────

def main():
    while True:
        print_header()

        server_dir = select_directory()
        if server_dir is None:
            continue
        os.chdir(server_dir)
        print(f"\n  Директория: {server_dir}")

        while True:
            core_result = select_core()
            if core_result is None:
                break

            core_key, custom_jar = core_result
            core_info = CORES.get(core_key)

            setup_result = setup_core(server_dir, core_info, custom_jar)
            if setup_result is None:
                continue

            version, jar_name, java_path = setup_result

            if not handle_eula(jar_name, java_path):
                continue

            if not Path("server.properties").exists():
                print("\n  Первичная настройка сервера...")
                configure_server(jar_name, java_path)

            import builtins
            builtins.input = _safe_input

            while True:
                print()
                print("  [1] Запустить сервер")
                print("  [2] Настроить сервер")
                print("  [3] Завершить")
                print()
                flush()
                choice = input("  Ваш выбор: ").strip()

                if choice == "1":
                    result = start_server(jar_name, java_path)
                    if result == "configure":
                        configure_server(jar_name, java_path)
                    elif result == "exit":
                        sys.exit(0)
                    else:
                        continue
                elif choice == "2":
                    configure_server(jar_name, java_path)
                elif choice == "3":
                    sys.exit(0)
                else:
                    print("  Неверный выбор.")

            print()
            if ask_yes_no("Начать заново?"):
                break
            sys.exit(0)

if __name__ == "__main__":
    main()
