"""Valida .gitignore, .env.example, configuracion local y seguridad sin exponer secretos."""

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import load_config


def main() -> int:
    gitignore = PROJECT_ROOT / ".gitignore"
    env_example = PROJECT_ROOT / ".env.example"

    if not gitignore.is_file():
        print("[ERROR] Falta .gitignore")
        return 1
    gi_lines = {line.strip() for line in gitignore.read_text(encoding="utf-8").splitlines()}
    if ".env" not in gi_lines:
        print("[ERROR] .env no esta ignorado en .gitignore")
        return 1

    if not env_example.is_file():
        print("[ERROR] Falta .env.example")
        return 1

    cfg = load_config()
    print("[OK] Configuracion cargada y validada:")
    print(f"  Endpoint local   : http://{cfg.host}:{cfg.port}")
    print(f"  Hardware USB     : VID=0x{cfg.drop_vid:04X} PID=0x{cfg.drop_pid:04X} (Boot=0x{cfg.drop_boot_pid:04X})")
    print(f"  Volumen TinyUF2  : {cfg.uf2_volume}")
    print(f"  Firmware 1.1.0   : {'PRESENTE' if cfg.stock_uf2_path.is_file() else 'NO ENCONTRADO'} ({cfg.stock_uf2_path})")
    print(f"  Modo brillo      : {cfg.brightness_mode} (presupuesto USB {cfg.max_power_budget_pct}%)")
    print(f"  WhatsApp AUMID   : {cfg.whatsapp_aumid} (poll {cfg.whatsapp_poll_seconds}s)")
    print(f"  Token local set  : {'SI (enmascarado)' if cfg.local_notify_token_set else 'NO (modo loopback abierto)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

