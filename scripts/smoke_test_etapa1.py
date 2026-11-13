"""Smoke test vivo de Etapa 1 en RAM (nunca escribe EEPROM) sobre Drop CTRL v2."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.xap_hid import (  # noqa: E402
    KEY_LED_INDEX,
    LED_COUNT,
    LED_REGIONS,
    CtrlV2XapClient,
    RgbaPixel,
    XapDeviceNotFoundError,
    compute_frame_power_ratio,
    scale_pixels_for_budget,
)


def build_smoke_frame() -> list[RgbaPixel]:
    """Construye un patron de prueba nitido (ESC boost blanco, F1-F4 ambar, WASD/flechas cian, perimetro azul)."""
    frame = [RgbaPixel(0, 0, 0, 255) for _ in range(LED_COUNT)]
    frame[KEY_LED_INDEX["ESC"]] = RgbaPixel(255, 255, 255, 255)
    for key in ("F1", "F2", "F3", "F4"):
        frame[KEY_LED_INDEX[key]] = RgbaPixel(255, 165, 0, 255)
    for idx in LED_REGIONS["wasd"] + LED_REGIONS["arrows"]:
        frame[idx] = RgbaPixel(0, 240, 255, 255)
    for idx in LED_REGIONS["underglow"]:
        frame[idx] = RgbaPixel(0, 110, 255, 255)
    return frame


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke test live en RAM de Etapa 1 (XAP RGBOverlay)")
    parser.add_argument("--layer", type=int, default=0, help="Capa QMK objetivo (default: 0)")
    parser.add_argument("--hold", type=float, default=1.0, help="Segundos mostrando el patron de prueba")
    parser.add_argument("--budget", type=int, default=85, help="Presupuesto maximo de energia LED (10..100)")
    args = parser.parse_args()

    try:
        client = CtrlV2XapClient().connect()
    except XapDeviceNotFoundError as exc:
        print(f"[ERROR] {exc}")
        return 2

    with client:
        qmk_ver = client.get_qmk_version()
        xap_ver = client.get_xap_version()
        caps = client.get_keyboard_capabilities()
        if not client.supports_rgb_overlay():
            print(f"[ERROR] El firmware actual (QMK {qmk_ver}, caps=0x{caps:08x}) no soporta RGBOverlay.")
            return 3

        print(f"[OK] Conectado Drop CTRL v2 | QMK {qmk_ver} | XAP {xap_ver} | caps=0x{caps:08x}")
        snapshot = client.snapshot_overlay((args.layer,))
        print(
            f"[SNAPSHOT] overlay_enabled={snapshot.overlay_enabled} | "
            f"layer[{args.layer}].enable={snapshot.layer_enables[args.layer]}"
        )

        try:
            raw_frame = build_smoke_frame()
            scaled_frame, factor = scale_pixels_for_budget(raw_frame, args.budget)
            power_pct = compute_frame_power_ratio(scaled_frame) * 100.0
            print(
                f"[FRAME] Enviando 119 LEDs en RAM (capa {args.layer}) | "
                f"factor={factor:.3f} | potencia_est={power_pct:.1f}%"
            )

            tx_packets = client.set_overlay_frame(args.layer, scaled_frame, auto_enable=True)
            readback = client.get_all_rgb_overlay_leds(args.layer)
            ov_on = client.get_rgb_overlay_enabled()
            layer_on = client.get_rgb_overlay_layer_enable(args.layer)

            if not (ov_on and layer_on):
                raise AssertionError(f"Flags overlay inesperados tras habilitar: global={ov_on}, layer={layer_on}")
            if readback != scaled_frame:
                mismatches = [i for i, (a, b) in enumerate(zip(readback, scaled_frame)) if a != b]
                raise AssertionError(f"Mismatch de lectura en LEDs {mismatches[:5]} (total={len(mismatches)})")

            print(
                f"[VERIFICADO] Roundtrip exacto 119/119 LEDs en {tx_packets} tramas XAP (57 B) "
                f"| boost ESC=(255,255,255,255) activo."
            )

            # Verifica envio delta diff (solo indicadores SCRLK y CAPS)
            delta_frame = list(scaled_frame)
            for idx in LED_REGIONS["indicators"]:
                delta_frame[idx] = RgbaPixel(0, 255, 100, 255)
            delta_packets = client.set_overlay_frame(
                args.layer, delta_frame, previous=scaled_frame, auto_enable=False
            )
            if delta_packets != 1:
                raise AssertionError(f"Se esperaba 1 trama diff, se enviaron {delta_packets}")
            read_ind = client.get_multiple_rgb_overlay_leds(args.layer, LED_REGIONS["indicators"])
            for idx in LED_REGIONS["indicators"]:
                if read_ind[idx] != delta_frame[idx]:
                    raise AssertionError(f"Mismatch diff en LED indicador {idx}: {read_ind[idx]}")
            print("[VERIFICADO] Actualizacion diff incremental (1 trama, indicadores SCRLK/CAPS).")

            if args.hold > 0:
                time.sleep(args.hold)
        finally:
            client.restore_overlay(snapshot)

        restored = client.snapshot_overlay((args.layer,))
        if restored != snapshot:
            raise AssertionError("El estado RGBOverlay no se restauro exactamente tras el smoke test.")
        print("[RESTAURADO] Estado original en RAM restaurado 100% sin escrituras en EEPROM.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
