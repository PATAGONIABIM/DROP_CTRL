"""Observadores nativos de bajo consumo (Win32 / WinRT) para CTRL-Studio."""

from src.monitors.window_monitor import (
    DEFAULT_PROFILES_FILENAME,
    ForegroundWindowInfo,
    WindowMonitor,
    WindowRule,
    default_window_rules,
    enumerate_open_windows_win32,
    get_foreground_window_win32,
    load_window_profiles_store,
    save_window_profiles_store,
    select_matching_rule,
)

__all__ = [
    "DEFAULT_PROFILES_FILENAME",
    "ForegroundWindowInfo",
    "WindowMonitor",
    "WindowRule",
    "default_window_rules",
    "enumerate_open_windows_win32",
    "get_foreground_window_win32",
    "load_window_profiles_store",
    "save_window_profiles_store",
    "select_matching_rule",
]

