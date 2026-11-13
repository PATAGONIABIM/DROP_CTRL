"""Actualizador seguro TinyUF2 para flashear firmware oficial 1.1.0 con RGBOverlay."""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import hashlib
from pathlib import Path
import shutil
import sys
import time

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.probe_xap_readonly import collect_telemetry
from src.config import load_config

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def find_uf2_drive(volume_label: str) -> Path | None:
    """Busca la unidad montada por TinyUF2 verificando etiqueta de volumen e INFO_UF2.TXT."""
    buf = ctypes.create_unicode_buffer(512)
    length = _kernel32.GetLogicalDriveStringsW(len(buf), buf)
    if length == 0:
        return None
    drives = [d for d in buf[:length].split("\x00") if d]
    vol_name = ctypes.create_unicode_buffer(261)
    for root in drives:
        ok = _kernel32.GetVolumeInformationW(
            root, vol_name, len(vol_name), None, None, None, None, 0
        )
        if not ok:
            continue
        if vol_name.value.upper() == volume_label.upper():
            drive_path = Path(root)
            if (drive_path / "INFO_UF2.TXT").is_file():
                return drive_path
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Flasheador seguro TinyUF2 para Drop CTRL v2 1.1.0")
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Solo valida integridad SHA-256 del UF2 y busca la unidad TinyUF2 sin copiar archivos",
    )
    parser.add_argument(
        "--wait",
        type=int,
        default=0,
        metavar="SEGUNDOS",
        help="Espera hasta N segundos a que se monte CTRL_V2 (Fn + LCtrl + Backspace)",
    )
    args = parser.parse_args()

    cfg = load_config()
    uf2_path = cfg.stock_uf2_path
    if not uf2_path.is_file():
        print(f"[ERROR] No existe archivo UF2 en: {uf2_path}")
        return 1

    actual_hash = sha256_file(uf2_path)
    if actual_hash != cfg.stock_uf2_sha256:
        print("[ERROR] SHA-256 no coincide:")
        print(f"  Esperado : {cfg.stock_uf2_sha256}")
        print(f"  Obtenido : {actual_hash}")
        return 1
    print(f"[OK] UF2 verificado: {uf2_path.name} ({uf2_path.stat().st_size} B, SHA-256 OK)")

    drive = find_uf2_drive(cfg.uf2_volume)
    if not drive and args.wait > 0 and not args.check_only:
        print(f"[ESPERANDO] Pon el Drop CTRL v2 en TinyUF2 (Fn + LCtrl + Backspace) hasta {args.wait}s...")
        deadline = time.monotonic() + args.wait
        while time.monotonic() < deadline:
            drive = find_uf2_drive(cfg.uf2_volume)
            if drive:
                break
            time.sleep(0.5)

    if not drive:
        print(f"[PENDIENTE] No se detecto unidad TinyUF2 '{cfg.uf2_volume}' montada.")
        print("  Para entrar en bootloader: mantén/pulsa Fn + LCtrl + Backspace en el Drop CTRL v2.")
        return 0 if args.check_only else 2

    info = (drive / "INFO_UF2.TXT").read_text(encoding="utf-8", errors="replace").strip()
    print(f"[DETECTADO] Unidad TinyUF2 en {drive}:\n  {info.replace(chr(10), ' | ')}")
    if args.check_only:
        return 0

    dest = drive / uf2_path.name
    print(f"[FLASHEANDO] Copiando {uf2_path.name} -> {dest} ...")
    shutil.copyfile(uf2_path, dest)
    print("[ESPERANDO] Aguardando reinicio y re-enumeracion XAP del teclado...")
    for _ in range(30):
        time.sleep(0.5)
        try:
            tele = collect_telemetry()
        except (TimeoutError, OSError):
            # Windows puede tardar unos ciclos mientras la interfaz HID mi_02 termina de enumerarse.
            continue
        if tele.get("connected"):
            kb = tele["keyboard"]
            print(
                f"[VERIFICADO] QMK={tele['qmk']['version']} KeyboardCaps={kb['capabilities']} "
                f"RGBOverlay={'SOPORTADO' if kb['rgb_overlay_supported'] else 'NO'}"
            )
            return 0 if kb["rgb_overlay_supported"] else 1

    print("[ADVERTENCIA] El teclado tardo demasiado en volver; ejecuta scripts/probe_xap_readonly.py manualmente.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

