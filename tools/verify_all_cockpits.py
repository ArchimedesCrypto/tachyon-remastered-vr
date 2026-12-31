"""Audit the fleet on Windows with the release mock HMD and Pillow."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import mmap
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import time

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cockpits.schema import cockpit_schema as schema
from tools.locate_remastered import SHIP_MANIFEST as SHIPS

DIST = Path("cockpits/dist")
EXE = ROOT / "build/x64-release/runtime_x64/TachyonVR.exe"
SIZE = (1280, 720)
SHM = r"Local\TachyonRemasteredVR_SHM_V1"
AUX = ("starbase_hangar", "pilot_glove_left", "pilot_glove_right")
PRESETS = ("ultra_comfort", "balanced_pod", "immersion")
COLORS = {"GalSpan": "#57d6ff", "Bora": "#ff9952", "Mercenary": "#aee682"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def asset(ship):
    return DIST / f"{ship.name.lower()}_vr.glb"


def geometry(data):
    require([s.id for s in SHIPS] == list(range(11)), "Unexpected manifest order")
    errors = []
    # Bound memory use while running the CPU-heavy triangle tests.
    with ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        reports = list(pool.map(schema.validate, [ROOT / asset(s) for s in SHIPS]))
    for ship, report in zip(SHIPS, reports):
        data[ship.name] = report
        report["file"] = asset(ship).as_posix()
        if not report["passed"] or report["errors"] or report["warnings"]:
            errors.append(f"{ship.name}: {report['errors']} {report['warnings']}")
            continue
        m = report["metrics"]
        e = m["enclosure"]
        reach = m["button_reach_m"].values()
        textures = m["textures"]
        checks = {
            "zones": all(e[z + "_tris"] > 0 for z in ("port", "starboard", "rear", "overhead")),
            "frame": e["perimeter_framed"] is True,
            "gunnery": not m["obstructions"],
            "budget": 25000 <= m["triangles"] <= 95000,
            "buttons": len(reach) == 12 and all(.32 <= r <= .68 for r in reach),
            "images": bool(textures) and all(0 < t[k] <= 2048 for t in textures for k in ("width", "height")),
        }
        errors.extend(f"{ship.name}: {k}" for k, ok in checks.items() if not ok)
        mount = "center" if abs(m["nodes"]["STICK_GRIP"][0]) < .01 else "sidestick"
        report["mount"] = mount
        print(f"{ship.id:02} {ship.name:10} {m['triangles']:5} tris  {len(textures)} maps  "
              f"{e['canopy_glazing_meshes']} glass  {min(reach):.4f}-{max(reach):.4f} m  {mount}", flush=True)
    for name in AUX:
        try:
            glb = schema.GLB(ROOT / DIST / (name + "_vr.glb"))
            data[name] = glb.doc["asset"]["version"]
        except Exception as exc:
            errors.append(f"{name}: {exc}")
    require(not errors, "; ".join(errors))


def command(path, pitch=0, preset="balanced_pod", mode="flight"):
    path.unlink(missing_ok=True)
    return [EXE, "--mock-hmd", "--width", "1280", "--height", "720", "--fov", "72",
            "--yaw", "0", "--pitch", str(pitch), "--mode", mode, "--preset", preset,
            "--screenshot", path]


def capture(path, proc, frames):
    # std::filesystem writes quoted paths with doubled backslashes.
    output = proc.stdout.strip().replace(str(path).replace("\\", "\\\\"), path.name)
    output = output.replace(str(path), path.name)
    require(proc.returncode == 0 and f"after {frames} frames" in output and
            "fallback" not in output.lower(), f"{path.name} exit {proc.returncode}: {output}")
    with Image.open(path) as im:
        require(im.format == "PNG" and im.size == SIZE, f"Invalid PNG: {path.name}")
        rgb = im.convert("RGB")
        require(rgb.resize((80, 45)).getcolors(100) is None, f"Low detail: {path.name}")
        digest = hashlib.sha256(rgb.tobytes()).hexdigest()
    return dict(file=path.name, rgb_sha256=digest, log=output)


def render(path, ship, pitch=0, preset="balanced_pod", hangar=False, laser=False):
    cmd = command(path, pitch, preset, "starbase" if hangar else "flight")
    cmd.extend(["--test-pattern", "--cockpit", asset(ship)])
    if laser:
        cmd.append("--simulate-laser")
    proc = subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, timeout=90)
    result = capture(path, proc, 2)
    require(asset(ship).name in result["log"], f"Did not load {ship.name}")
    if laser:
        require("Starbase laser active at UV" in result["log"], "Missing laser hit")
        # Sample the projected beam at the fixed mock pose (verify_wave4.ps1).
        with Image.open(path) as im:
            hits = 0
            for x in range(670, 800, 5):
                y = round(331 + (x - 598) * .66)
                if any(min(im.getpixel((x, y + dy))[1:3]) > 110 for dy in range(-8, 9)):
                    hits += 1
            result["beam_hits"] = hits
            require(hits >= 18, f"Laser beam missing ({hits}/26)")
    return result


def difference(first, second):
    with Image.open(first) as a, Image.open(second) as b:
        diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
        return max(ImageStat.Stat(diff).mean)


def distinct(out, records):
    samples = []
    for record in records:
        with Image.open(out / record["file"]) as im:
            sample = im.convert("RGB").resize((160, 90))
        for prior in samples:
            diff = ImageChops.difference(sample, prior)
            require(max(ImageStat.Stat(diff).mean) > .1, f"Near-duplicate: {record['file']}")
        samples.append(sample)


def sheet(out, view, records):
    width, height = SIZE
    stride = height + 68
    canvas = Image.new("RGB", (4 * width, 3 * stride), "#0d1824")
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype("segoeuib.ttf", 34)
    small = ImageFont.truetype("segoeuib.ttf", 25)
    for i, record in enumerate(records):
        x, y = i % 4 * width, i // 4 * stride
        ship = SHIPS[i] if i < len(SHIPS) else None
        label = f"{i:02} {ship.name.upper()}" if ship else "STARBASE HANGAR"
        tag = ship.faction if ship else ("LASER" if view == "controls" else "THEATER")
        color = COLORS.get(tag, "#d6bdff")
        draw.rectangle((x, y, x + 8, y + 67), fill=color)
        draw.text((x + 30, y + 33), label, font=font, anchor="lm", fill="#f3f7ff")
        draw.text((x + width - 28, y + 33), tag.upper(), font=small, anchor="rm", fill=color)
        with Image.open(out / record["file"]) as im:
            canvas.paste(im, (x, y + 68))
    canvas.save(out / f"fleet_11_ships_{view}.png")


def fleet(out, data):
    for view, pitch in (("forward", 0), ("controls", -36)):
        records = data[view] = []
        for ship in SHIPS:
            records.append(render(out / f"{ship.name.lower()}_{view}.png", ship, pitch))
        records.append(render(out / f"starbase_{view}.png", SHIPS[0], hangar=True, laser=bool(pitch)))
        distinct(out, records)
        sheet(out, view, records)
    distinct(out, data["forward"] + data["controls"])


def comfort(out, data):
    for preset in PRESETS:
        data[preset] = render(out / f"orion_{preset}.png", SHIPS[0], preset=preset)
    distinct(out, list(data.values()))


def publish(block, ship_id):
    # Single x64 writer. Only update aligned fields between odd/even sequence stores.
    seq = struct.unpack_from("<Q", block, 64)[0]
    struct.pack_into("<Q", block, 64, seq + 1)
    struct.pack_into("<I", block, 72, seq // 2 + 1)
    struct.pack_into("<I", block, 76, 5)  # Flight
    struct.pack_into("<i", block, 88, ship_id)
    struct.pack_into("<f", block, 120, .5)  # neutral throttle, as in the static reference
    struct.pack_into("<I", block, 148, os.getpid())
    struct.pack_into("<Q", block, 64, seq + 2)


def switch(out, block, source, target):
    # --test-pattern disables Bridge::poll. With no DXGI handle the same pattern
    # is selected automatically. --cockpit would also disable switching.
    path = out / f"ipc_{target.name.lower()}.png"
    cmd = command(path) + ["--ship", str(source.id), "--frames", "15"]
    publish(block, source.id)
    initial = struct.unpack_from("<Q", block, 320)[0]
    with subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True) as proc:
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline and proc.poll() is None:
                seq = struct.unpack_from("<Q", block, 320)[0]
                if seq > initial and not seq & 1:
                    publish(block, target.id)
                    break
                time.sleep(.001)
            output, _ = proc.communicate(timeout=60)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    result = capture(path, subprocess.CompletedProcess(cmd, proc.returncode, output), 15)
    returned = (struct.unpack_from("<Q", block, 320)[0] - initial) // 2
    pid = struct.unpack_from("<I", block, 408)[0]
    require(pid == proc.pid and returned == 16, f"Expected 15 replies + detach, got {returned}")
    switches = [line for line in output.splitlines() if "Switched cockpit to" in line]
    require(len(switches) == 1 and asset(target).name in switches[0] and
            asset(source).name in output.split("Switched cockpit to")[0], f"Bad switch: {output}")
    result.update(source=source.id, target=target.id, pid=pid, replies=returned)
    return result


def ipc(out, data, references):
    require(struct.calcsize("P") == 8, "Use x64 Python for shared memory")
    with mmap.mmap(-1, 448, tagname=SHM) as block:
        require(not any(block[:]), "Bridge mapping in use. Close the game before auditing.")
        struct.pack_into("<III", block, 0, 0x54565231, 1, 448)
        order = [0, 1, 5, 4, 10, 2, 3, 6, 7, 8, 9, 0]
        for a, b in zip(order, order[1:]):
            record = data[SHIPS[b].name] = switch(out, block, SHIPS[a], SHIPS[b])
            delta = difference(out / record["file"], out / references[b]["file"])
            record["max_channel_mae"] = delta
            require(delta <= .01,
                    f"IPC pixels differ from {SHIPS[b].name} forward render")
    distinct(out, list(data.values()))


def git(*args, cwd=ROOT):
    return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=cwd).decode("utf8")


def repository(data):
    tracked = set(git("ls-files", "-z").split("\0")) - {""}
    files = tracked.union(git("ls-files", "-oz", "--exclude-standard").split("\0")) - {""}
    private = re.compile(r"(?i)\busers[\\/]+[^\\/\s\"'<>]+")
    sources = {".h", ".cpp", ".py", ".ps1", ".cmd", ".md", ".json"}
    hits = data["private_paths"] = []
    data["sources"] = 0
    for name in sorted(files):
        path = ROOT / name
        if path.suffix.lower() in sources or path.name.lower() == "cmakelists.txt":
            raw = path.read_bytes()
            encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
            for number, line in enumerate(raw.decode(encoding).splitlines(), 1):
                if private.search(line):
                    hits.append(f"{name}:{number}")
            data["sources"] += 1
    # Include ignored files in the retail check, even when outside Git's inventory.
    retail = data["retail"] = []
    for parent, dirs, names in os.walk(ROOT):
        if ".git" in dirs:
            dirs.remove(".git")
        for name in names:
            if name.lower() == "tachyon.exe" or name.lower().endswith((".pak", ".smk", ".wav")):
                retail.append((Path(parent) / name).relative_to(ROOT).as_posix())
    scratch = data["tracked_scratch"] = sorted(
        n for n in tracked if n.lower().endswith((".blend", ".png")))
    sibling = ROOT.parent / "tachyon-remastered"
    data["sibling"] = "not a checkout"
    if (sibling / ".git").exists():
        status = git("status", "--porcelain", cwd=sibling)
        data["sibling"] = "dirty" if status else "clean"
    require(not (hits or retail or scratch) and data["sibling"] != "dirty", str(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / ".local/wave7_audit")
    parser.add_argument("--skip-ipc", action="store_true")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    report = {}
    audits = {
        "schema": geometry,
        "fleet": lambda d: fleet(out, d),
        "presets": lambda d: comfort(out, d),
        "ipc": lambda d: ipc(out, d, report["fleet"]["forward"]),
        "repository": repository,
    }
    for name, audit in audits.items():
        data = report[name] = {}
        if name == "ipc" and args.skip_ipc:
            data["status"] = "SKIP"
        else:
            try:
                audit(data)
                data["status"] = "PASS"
            except Exception as exc:
                data.update(status="FAIL", error=f"{type(exc).__name__}: {exc}")
        print(name, data["status"], data.get("error", ""), flush=True)
        (out / "audit.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    return int(any(d["status"] == "FAIL" for d in report.values()))


if __name__ == "__main__":
    sys.exit(main())
