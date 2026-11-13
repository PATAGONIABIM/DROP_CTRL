"""Configuracion central compartida y constantes de hardware Drop CTRL v2."""

from dataclasses import dataclass
from pathlib import Path
import os

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Identificadores USB HID del teclado Drop CTRL v2
DROP_VID = 0x359B
DROP_PID_RUNTIME = 0x0009
DROP_PID_BOOTLOADER = 0x0008
XAP_USAGE_PAGE = 0xFF51
XAP_USAGE = 0x0058
XAP_HID_REPORT_BYTES = 65  # 1 byte Report ID (0x00 en Windows) + 64 bytes XAP
UF2_VOLUME_LABEL = "CTRL_V2"

DEFAULT_STOCK_1_1_0_UF2 = Path(
    r"C:\Users\chris\AppData\Local\Programs\drop-keyboard-configurator"
    r"\resources\extraResources\firmware\drop_ctrl_v2_stock_xap_enabled_1_1_0.uf2"
)
DEFAULT_STOCK_1_1_0_SHA256 = (
    "ec2a7318c6228dcc65519558b2c41d26b4566be302af5841eecbf75cf040ed06"
)
DEFAULT_WHATSAPP_AUMID = "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"


@dataclass(frozen=True)
class AppConfig:
    """Configuracion tipada cargada desde variables de entorno / .env."""

    host: str
    port: int
    drop_vid: int
    drop_pid: int
    drop_boot_pid: int
    uf2_volume: str
    stock_uf2_path: Path
    stock_uf2_sha256: str
    brightness_mode: str
    max_power_budget_pct: int
    whatsapp_aumid: str
    whatsapp_poll_seconds: float
    local_notify_token_set: bool


def parse_env_file(env_path: Path) -> dict[str, str]:
    """Lee un archivo .env plano sin inyectar secretos globales al proceso."""
    values: dict[str, str] = {}
    if not env_path.is_file():
        return values
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        values[key.strip()] = val.strip().strip('"').strip("'")
    return values


def _parse_int(raw: str, default: int) -> int:
    if not raw:
        return default
    return int(raw, 0)


def load_config(env_path: Path | None = None) -> AppConfig:
    """Combina .env local y variables de entorno con validacion basica."""
    target = env_path or (PROJECT_ROOT / ".env")
    merged = parse_env_file(target)
    for key in (
        "CTRL_STUDIO_HOST",
        "CTRL_STUDIO_PORT",
        "DROP_VID",
        "DROP_PID",
        "DROP_BOOT_PID",
        "DROP_UF2_VOLUME",
        "DROP_STOCK_1_1_0_UF2",
        "DROP_STOCK_1_1_0_SHA256",
        "BRIGHTNESS_MODE",
        "MAX_POWER_BUDGET_PCT",
        "WHATSAPP_AUMID",
        "WHATSAPP_POLL_SECONDS",
        "LOCAL_NOTIFY_TOKEN",
    ):
        if key in os.environ and os.environ[key] != "":
            merged[key] = os.environ[key]

    brightness = merged.get("BRIGHTNESS_MODE", "ESTANDAR").upper()
    if brightness not in {"ESTANDAR", "BOOST"}:
        raise ValueError(f"BRIGHTNESS_MODE invalido: {brightness}")

    budget = _parse_int(merged.get("MAX_POWER_BUDGET_PCT", "75"), 75)
    if not 10 <= budget <= 100:
        raise ValueError(f"MAX_POWER_BUDGET_PCT fuera de rango [10..100]: {budget}")

    poll_s = float(merged.get("WHATSAPP_POLL_SECONDS", "1.5") or "1.5")
    if poll_s < 0.25:
        raise ValueError(f"WHATSAPP_POLL_SECONDS demasiado bajo (<0.25s): {poll_s}")

    return AppConfig(
        host=merged.get("CTRL_STUDIO_HOST", "127.0.0.1"),
        port=_parse_int(merged.get("CTRL_STUDIO_PORT", "18432"), 18432),
        drop_vid=_parse_int(merged.get("DROP_VID", hex(DROP_VID)), DROP_VID),
        drop_pid=_parse_int(merged.get("DROP_PID", hex(DROP_PID_RUNTIME)), DROP_PID_RUNTIME),
        drop_boot_pid=_parse_int(
            merged.get("DROP_BOOT_PID", hex(DROP_PID_BOOTLOADER)), DROP_PID_BOOTLOADER
        ),
        uf2_volume=merged.get("DROP_UF2_VOLUME", UF2_VOLUME_LABEL),
        stock_uf2_path=Path(
            merged.get("DROP_STOCK_1_1_0_UF2", str(DEFAULT_STOCK_1_1_0_UF2))
        ),
        stock_uf2_sha256=merged.get(
            "DROP_STOCK_1_1_0_SHA256", DEFAULT_STOCK_1_1_0_SHA256
        ).lower(),
        brightness_mode=brightness,
        max_power_budget_pct=budget,
        whatsapp_aumid=merged.get("WHATSAPP_AUMID", DEFAULT_WHATSAPP_AUMID),
        whatsapp_poll_seconds=poll_s,
        local_notify_token_set=bool(merged.get("LOCAL_NOTIFY_TOKEN", "")),
    )

