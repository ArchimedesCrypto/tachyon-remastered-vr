"""Manage a standalone Tachyon VR companion. No game patching or DLL injection."""

import argparse
from contextlib import ExitStack, suppress
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile

sys.dont_write_bytecode = True
from locate_remastered import REPO_ROOT, SHIP_MANIFEST  # noqa: E402


BUNDLE = "vr_companion"
MANIFEST = "tachyon_vr_manifest.json"
BRIDGE = "ttf_vr_bridge.dll"
BRIDGE_LAUNCHER = "ttf_vr_launch_x86.exe"
DISABLED = BRIDGE + ".disabled"
RUNTIME = "TachyonVR.exe"
LAUNCHER = "Play-Tachyon-VR.cmd"
CONFIGS = ("config/action_map.json", "config/comfort_presets.json")
SHIPS = tuple(f"cockpits/dist/{ship.name.lower()}_vr.glb" for ship in SHIP_MANIFEST)
HANGAR = "cockpits/dist/starbase_hangar_vr.glb"
GLOVES = tuple(f"cockpits/dist/pilot_glove_{side}_vr.glb" for side in ("left", "right"))
DIRECTORIES = ("config", "cockpits", "cockpits/dist")


def steam_roots():
    if os.name == "nt":
        import winreg

        for hive, key, field in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
            (
                winreg.HKEY_LOCAL_MACHINE,
                r"Software\WOW6432Node\Valve\Steam",
                "InstallPath",
            ),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Valve\Steam", "InstallPath"),
        ):
            with suppress(OSError), winreg.OpenKey(hive, key) as handle:
                yield Path(winreg.QueryValueEx(handle, field)[0])
    for key in ("ProgramFiles(x86)", "ProgramFiles"):
        if os.environ.get(key):
            yield Path(os.environ[key]) / "Steam"
    yield Path(r"C:\Steam")


def steam_candidates():
    for root in dict.fromkeys(steam_roots()):
        libraries = [root]
        with suppress(OSError):
            vdf = (root / "steamapps/libraryfolders.vdf").read_text(
                encoding="utf-8-sig", errors="replace"
            )
            for raw in re.findall(r'"(?:path|\d+)"\s+"([^"]+)"', vdf, re.I):
                path = Path(raw.replace("\\\\", "\\"))
                if path.is_absolute():
                    libraries.append(path)
        for library in libraries:
            apps = library / "steamapps"
            with suppress(OSError):
                acf = (apps / "appmanifest_32760.acf").read_text(
                    encoding="utf-8-sig", errors="replace"
                )
                match = re.search(r'"installdir"\s+"([^"\\/:]+)"', acf, re.I)
                if match and match[1].strip(" ."):
                    yield apps / "common" / match[1]
            yield apps / "common/Tachyon The Fringe"


def sources(config):
    build = REPO_ROOT / "build"
    suffix = config.lower()
    files = {
        RUNTIME: build / f"x64-{suffix}/runtime_x64" / RUNTIME,
        BRIDGE: build / f"x86-{suffix}/bridge_x86" / BRIDGE,
        BRIDGE_LAUNCHER: build / f"x86-{suffix}/bridge_x86" / BRIDGE_LAUNCHER,
    }
    for name in (LAUNCHER, *CONFIGS, *SHIPS, HANGAR, *GLOVES):
        files[name] = REPO_ROOT / name
    for path in (REPO_ROOT / "cockpits/dist").glob("*.glb"):
        files[path.relative_to(REPO_ROOT).as_posix()] = path
    return files


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def protected(game):
    """Snapshot flat retail and Remastered components, excluding volatile logs/saves."""
    hashes = {}
    components = {"openglid.ini", "tachyon.cd", "skipanim.txt"}
    for manifest in (
        "tachyon-remastered.manifest.json",
        "tachyon_remastered_manifest.json",
    ):
        # Only match names from the flat game directory. Never follow manifest paths.
        with suppress(FileNotFoundError, ValueError):
            data = json.loads((game / manifest).read_text(encoding="utf-8-sig"))
            if isinstance(data, dict) and isinstance(data.get("files"), dict):
                components.update(name.lower() for name in data["files"])
    for path in game.iterdir():
        name = path.name.lower()
        if name.startswith(("lab", "tachyon-remastered", "tachyon_remastered")) or (
            path.suffix.lower() in {".exe", ".dll", ".pak", ".pack", ".json"}
            or name in components
        ):
            if path.is_file():
                hashes[path.name] = digest(path)
    return hashes


def check_path(path):
    """Reject symlinks, Windows junctions and shared files before any changes."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or (not stat.S_ISDIR(info.st_mode) and info.st_nlink != 1)
    ):
        raise ValueError(f"Unsafe linked path: {path}")
    return True


def validate_names(names, enabled, version=2):
    required = {
        BRIDGE if enabled else DISABLED,
        RUNTIME,
        LAUNCHER,
        *CONFIGS,
        *SHIPS,
        HANGAR,
        *GLOVES,
    }
    # Preserve verify, disable and uninstall for bundles predating the launcher.
    if version == 2:
        required.add(BRIDGE_LAUNCHER)
    if not required.issubset(names) or any(
        not re.fullmatch(r"cockpits/dist/[\w-]+\.glb", name)
        for name in set(names) - required
    ):
        raise ValueError("Unexpected or missing VR file names")


def read_state(folder):
    if not check_path(folder) or not check_path(folder / MANIFEST):
        raise ValueError("No VR manifest found")
    state = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    if (
        not isinstance(state, dict)
        or state.get("version") not in (1, 2)
        or type(state.get("enabled")) is not bool
    ):
        raise ValueError("Invalid VR manifest")
    for key in ("files", "protected"):
        hashes = state.get(key)
        if not isinstance(hashes, dict) or not all(
            isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)
            for value in hashes.values()
        ):
            raise ValueError(f"Invalid {key} hashes")
    validate_names(state["files"], state["enabled"], state["version"])
    for name in (*DIRECTORIES, *state["files"]):
        check_path(folder / name)
    return state


def install(game, files):
    folder = game / BUNDLE
    if check_path(folder):
        raise ValueError(f"{folder} already exists. Uninstall or move it first.")
    validate_names(files, True)
    missing = [str(path) for path in files.values() if not path.is_file()]
    if missing:
        raise ValueError("Missing required files: " + ", ".join(missing))
    state = {"version": 2, "enabled": True, "protected": protected(game), "files": {}}
    # Exclusive creates only. Roll back our own files if a copy or manifest write fails.
    with ExitStack() as rollback:
        for path in (folder, *(folder / name for name in DIRECTORIES)):
            path.mkdir()
            rollback.callback(path.rmdir)
        for name, source in files.items():
            target = folder / name
            with source.open("rb") as src, target.open("xb") as dst:
                rollback.callback(target.unlink)
                shutil.copyfileobj(src, dst)
            state["files"][name] = digest(target)
        manifest = folder / MANIFEST
        with manifest.open("x", encoding="utf-8") as stream:
            rollback.callback(manifest.unlink)
            json.dump(state, stream, indent=2)
        rollback.pop_all()
    print(f"Installed {len(files)} VR files in {folder.name}")


def set_enabled(folder, state, enabled):
    old, new = (DISABLED, BRIDGE) if enabled else (BRIDGE, DISABLED)
    if check_path(folder / new):
        raise ValueError(f"Refusing to replace {new}")
    if digest(folder / old) != state["files"][old]:
        raise ValueError(f"Modified bridge: {old}")
    state["enabled"] = enabled
    state["files"][new] = state["files"].pop(old)
    with ExitStack() as rollback:
        with tempfile.NamedTemporaryFile(
            mode="w", dir=folder, delete=False, encoding="utf-8"
        ) as stream:
            pending = Path(stream.name)
            rollback.callback(pending.unlink, missing_ok=True)
            json.dump(state, stream, indent=2)
        (folder / old).rename(folder / new)
        rollback.callback((folder / new).rename, folder / old)
        pending.replace(folder / MANIFEST)
        rollback.pop_all()


def manage(game, action, files=None):
    folder = game / BUNDLE
    if action == "install":
        return install(game, files)
    state = read_state(folder)
    if action in ("enable", "disable"):
        enabled = action == "enable"
        if enabled != state["enabled"]:
            set_enabled(folder, state, enabled)
        print("Bridge enabled" if enabled else "Bridge disabled")
        return
    # Preflight the entire inventory before deleting anything. Allow an interrupted
    # uninstall to resume, but never remove a modified or unlisted file.
    for name, expected in state["files"].items():
        path = folder / name
        if action == "uninstall" and not path.exists():
            continue
        if digest(path) != expected:
            raise ValueError(f"SHA-256 mismatch: {path}")
    if action == "verify":
        if check_path(folder / (DISABLED if state["enabled"] else BRIDGE)):
            raise ValueError("Both enabled and disabled bridges are present")
        current = protected(game)
        baseline = state["protected"]
        changed = [
            name
            for name in current.keys() | baseline.keys()
            if current.get(name) != baseline.get(name)
        ]
        if changed:
            raise ValueError(
                "Game or Remastered files changed: " + ", ".join(sorted(changed))
            )
        print(
            f"Verified {len(state['files'])} VR files and {len(current)} protected files (SHA-256)"
        )
        return
    if action != "uninstall":
        raise ValueError("Unknown action")
    for name in state["files"]:
        (folder / name).unlink(missing_ok=True)
    (folder / MANIFEST).unlink()
    for path in (*(folder / name for name in reversed(DIRECTORIES)), folder):
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()
    print("VR files removed" + ("; retained unlisted files" if folder.exists() else ""))


def status(game):
    def mark(path):
        return "found" if path.is_file() else "missing"

    for config in ("Release", "Debug"):
        files = sources(config)
        print(
            f"{config}: {RUNTIME} {mark(files[RUNTIME])}, {BRIDGE} {mark(files[BRIDGE])}, "
            f"{BRIDGE_LAUNCHER} {mark(files[BRIDGE_LAUNCHER])}"
        )
    print(f"Cockpits: {sum(files[name].is_file() for name in SHIPS)}/{len(SHIPS)}")
    print(f"Starbase hangar: {mark(files[HANGAR])}")
    print(
        f"Tactical gloves: left {mark(files[GLOVES[0]])}, right {mark(files[GLOVES[1]])}"
    )
    sibling = REPO_ROOT.parent / "tachyon-remastered"
    print("Sibling tachyon-remastered:", "found" if sibling.is_dir() else "missing")
    print("Game:", game or "not found (use --game-dir)")
    result = "not_installed"
    if game and check_path(game / BUNDLE):
        result = "installed" if read_state(game / BUNDLE)["enabled"] else "disabled"
        print(f"Installed {BRIDGE_LAUNCHER}: {mark(game / BUNDLE / BRIDGE_LAUNCHER)}")
    print("VR state:", result)


def self_test(config):
    root = REPO_ROOT / ".local/installer_selftest"
    check_path(root.parent)
    check_path(root)
    root.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            game = Path(tmp) / "Mock Game"
            game.mkdir()
            original = {
                "Tachyon.exe": b"retail",
                "tachyon_remastered_manifest.json": b"{}",
                "Glide2x.dll": b"remastered",
                "ship.pak": b"retail asset",
            }
            for name, data in original.items():
                (game / name).write_bytes(data)
            files = sources(config)
            if not all(path.is_file() for path in files.values()):
                print("Incomplete build; using fixture payloads")
                files = dict.fromkeys(files, Path(__file__))
            for action in (
                "install",
                "verify",
                "disable",
                "enable",
                "verify",
                "uninstall",
            ):
                manage(game, action, files)
                if any(
                    (game / name).read_bytes() != data
                    for name, data in original.items()
                ):
                    raise ValueError("Protected file changed")
                if action != "uninstall":
                    enabled = action != "disable"
                    folder = game / BUNDLE
                    if (
                        read_state(folder)["enabled"] != enabled
                        or digest(folder / BRIDGE_LAUNCHER) != digest(files[BRIDGE_LAUNCHER])
                        or (folder / BRIDGE).is_file() != enabled
                        or (folder / DISABLED).is_file() == enabled
                    ):
                        raise ValueError("Incorrect bridge state")
            if {path.name for path in game.iterdir()} != set(original):
                raise ValueError("Uninstall left residue")
    finally:
        if not any(root.iterdir()):
            root.rmdir()
    print("PASS: retail and Remastered bytes unchanged at every step, zero VR residue")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in (
        "status",
        "install",
        "verify",
        "disable",
        "enable",
        "uninstall",
        "self-test",
    ):
        group.add_argument(
            "--" + action, dest="action", action="store_const", const=action
        )
    parser.add_argument("--game-dir", type=Path, help="folder containing Tachyon.exe")
    parser.add_argument("--config", choices=("Release", "Debug"), default="Release")
    args = parser.parse_args()
    try:
        if args.action == "self-test":
            self_test(args.config)
            return 0
        candidates = (
            [args.game_dir.expanduser()] if args.game_dir else steam_candidates()
        )
        game = next(
            (path.resolve() for path in candidates if (path / "Tachyon.exe").is_file()),
            None,
        )
        if not game and (args.game_dir or args.action != "status"):
            raise ValueError(
                "Cannot find Tachyon.exe. Supply --game-dir with its containing folder."
            )
        if args.action == "status":
            status(game)
        else:
            manage(
                game,
                args.action,
                sources(args.config) if args.action == "install" else None,
            )
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
