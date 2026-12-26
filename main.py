import re
import shutil
import sys
import zipfile
from pathlib import Path, PurePosixPath

DEFAULT_STEAM = r"C:\Program Files (x86)\Steam"
ENTRY = re.compile(r'^\s*([\w\-]+)\s*=\s*"(\*?res://[^"]+)"')


def autoload_entries(text):
    entries, inside = {}, False
    for line in text.splitlines():
        if line.strip().startswith("["):
            inside = line.strip() == "[autoload]"
        elif inside and (m := ENTRY.match(line)):
            entries[m[1]] = m[2]
    return entries


def merge_cfg(old, new):
    lines = old.splitlines()
    if "[autoload]" not in [l.strip() for l in lines]:
        lines += ["", "[autoload]"]
    start = next(i for i, l in enumerate(lines) if l.strip() == "[autoload]") + 1
    end = next((i for i in range(start, len(lines)) if lines[i].strip().startswith("[")), len(lines))
    for name, path in new.items():
        line = f'{name}="{path}"'
        for i in range(start, end):
            m = ENTRY.match(lines[i])
            if m and m[1] == name:
                lines[i] = line
                break
        else:
            lines.insert(end, line)
            end += 1
    return "\n".join(lines) + "\n"


def install(zip_path, game, backup=True):
    if not (game / "Standard_Procedures.exe").is_file():
        sys.exit(f"Game not found in: {game}")
    with zipfile.ZipFile(zip_path) as z:
        files = [PurePosixPath(n) for n in z.namelist() if not n.endswith("/")]
        if any(f.is_absolute() or ".." in f.parts or ":" in str(f) or "\\" in str(f) for f in files):
            sys.exit("Unsafe path in archive, nothing installed.")
        roots = {f.parts[:f.parts.index("mods")] for f in files if "mods" in f.parts[:-1]}
        if len(roots) != 1:
            sys.exit("Unknown layout: expected one 'mods' folder.")
        root = roots.pop()
        inside = {PurePosixPath(*f.parts[len(root):]).as_posix(): f.as_posix()
                  for f in files if f.parts[:len(root)] == root}
        mod_files = {k: v for k, v in inside.items() if k.startswith("mods/")}

        wanted = {}
        if "override.cfg" in inside:
            text = z.read(inside["override.cfg"]).decode("utf-8-sig")
            wanted = {n: p for n, p in autoload_entries(text).items()
                      if p.split("res://", 1)[1] in mod_files}
        if not wanted:
            wanted = {p.split("/")[1]: f"*res://{p}" for p in mod_files
                      if re.fullmatch(r"mods/[\w\-]+/mod\.gd", p)}
        if not wanted:
            sys.exit("Couldn't tell which script to load, nothing installed.")

        for rel, member in mod_files.items():
            target = game / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(member))

    cfg = game / "override.cfg"
    old = ""
    if cfg.exists():
        if backup:
            shutil.copy2(cfg, game / "override.cfg.bak")
        old = cfg.read_text(encoding="utf-8-sig")
    cfg.write_text(merge_cfg(old, wanted), encoding="utf-8")
    print("Installed:", ", ".join(wanted))


def find_game():
    steam_dirs = [Path(DEFAULT_STEAM)]
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            steam_dirs.insert(0, Path(winreg.QueryValueEx(key, "SteamPath")[0]))
    except (ImportError, OSError):
        pass
    libraries = list(steam_dirs)
    for steam in steam_dirs:
        vdf = steam / "steamapps" / "libraryfolders.vdf"
        if vdf.is_file():
            found = re.findall(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="ignore"))
            libraries += [Path(p.replace("\\\\", "\\")) for p in found]
    for library in libraries:
        game = library / "steamapps" / "common" / "Standard Procedures"
        if (game / "Standard_Procedures.exe").is_file():
            return game
    return None


def main():
    source = Path(__file__).resolve().parent / "mods"
    source.mkdir(exist_ok=True)
    zips = sorted(source.glob("*.zip"))
    if not zips:
        print(f"Put your mod zips in: {source}")
        return
    game = find_game()
    if game is None:
        game = Path(input("Game not found. Paste the game folder path: ").strip().strip('"'))
    if not (game / "Standard_Procedures.exe").is_file():
        print(f"Game not found in: {game}")
        return
    print(f"Installing into: {game}")
    backup = True
    for z in zips:
        try:
            install(z, game, backup)
            backup = False
        except (SystemExit, Exception) as e:
            print(f"Failed: {z.name}: {e}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"Error: {e}")
    input("Press Enter to close...")
