#!/usr/bin/env python3
"""Live Dear ImGui reward monitor for Rogue Legacy RL training/evaluation."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping, Sequence
from typing import Any

REWARD_ROWS: tuple[tuple[str, str, int], ...] = (
    ("damage_dealt", "Damage dealt", 0.01),
    ("damage_taken", "Damage taken", -0.05),
    ("gold", "Gold", 0.01),
    ("room", "Room", 5.0),
    ("death", "Death", -10.0),
    ("backtrack", "Backtrack", -100.0),
    ("room_loop", "Room loop", -10.0),
    ("progress", "Progress", 0.005),
    ("step_penalty", "Step penalty", -0.01),
    ("stuck", "Stuck penalty", -30.0),
)
REWARD_KEYS = tuple(key for key, _, _ in REWARD_ROWS)
SHORT_LABELS = {
    "damage_dealt": "dmg_dealt",
    "damage_taken": "dmg_taken",
    "gold": "gold",
    "room": "room",
    "death": "death",
    "backtrack": "backtrack",
    "room_loop": "room_loop",
    "progress": "progress",
    "step_penalty": "step",
    "stuck": "stuck",
}


def format_events(breakdown: Mapping[str, Any] | None) -> str:
    """Format non-step reward components for a recent-events line."""
    if not isinstance(breakdown, Mapping):
        return ""
    parts = []
    for key in REWARD_KEYS:
        if key in ("step_penalty", "progress"):
            continue
        value = float(breakdown.get(key, 0.0))
        if abs(value) > 1e-9:
            parts.append(f"{SHORT_LABELS.get(key, key)} {value:+.3f}")
    return "  ".join(parts)


def format_last_breakdown(breakdown: Mapping[str, Any] | None) -> str:
    if not isinstance(breakdown, Mapping):
        return "(none)"
    parts = []
    for key in REWARD_KEYS:
        value = float(breakdown.get(key, 0.0))
        if abs(value) > 1e-9:
            parts.append(f"{SHORT_LABELS.get(key, key)} {value:+.3f}")
    return "  ".join(parts) if parts else "(none)"


class RewardImGui:
    """Small always-on-top Dear ImGui window showing live reward breakdowns."""

    def __init__(
        self,
        title: str = "Rogue Legacy RL Rewards",
        enabled: bool = True,
        n_envs: int = 1,
        width: int = 800,
        font_scale: float = 1.8,
    ) -> None:
        self.title = title
        self.enabled = False
        self._closed = False
        self._dpg: Any = None
        self._width = int(width)
        self._font_scale = float(font_scale)
        self._n_envs = max(1, int(n_envs))
        self._height = 970 + (24 * (self._n_envs - 1) if self._n_envs > 1 else 0)

        if not enabled:
            self._closed = True
            return
        if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
            print("[reward-gui] DISPLAY is not set; ImGui reward window disabled.")
            self._closed = True
            return

        try:
            import dearpygui.dearpygui as dpg

            self._dpg = dpg
            dpg.create_context()
            dpg.set_global_font_scale(self._font_scale)
            with dpg.window(label=title, tag="rg_main", width=self._width - 16, height=self._height - 40):
                dpg.add_text("Starting...", tag="rg_header", color=(255, 220, 120))
                dpg.add_separator()
                dpg.add_text("Episode return: +0.000", tag="rg_ep_return", color=(220, 255, 220))
                dpg.add_text("Last step: +0.000 | action: - | step: - | seed: -", tag="rg_last")
                dpg.add_text("", tag="rg_status", color=(180, 200, 255))
                dpg.add_separator()
                dpg.add_text("This episode (cumulative breakdown)", color=(130, 200, 255))
                for key, label, _ in REWARD_ROWS:
                    dpg.add_text(f"{label:<14}: 0.000", tag=f"rg_cum_{key}")
                dpg.add_text("TOTAL: +0.000", tag="rg_cum_total", color=(220, 255, 220))
                dpg.add_separator()
                dpg.add_text("Last step breakdown", color=(130, 200, 255))
                dpg.add_text("(none)", tag="rg_last_breakdown", wrap=self._width - 36)
                if self._n_envs > 1:
                    dpg.add_separator()
                    dpg.add_text("Parallel environments", color=(130, 200, 255))
                    for idx in range(self._n_envs):
                        dpg.add_text("", tag=f"rg_env_{idx}")
                dpg.add_separator()
                dpg.add_text("Recent reward events", color=(130, 200, 255))
                dpg.add_text("(no events yet)", tag="rg_events", wrap=self._width - 36)

            dpg.create_viewport(title=title, width=self._width, height=self._height)
            dpg.setup_dearpygui()
            dpg.show_viewport()
            try:
                dpg.set_primary_window("rg_main", True)
            except Exception:
                pass
            try:
                dpg.set_viewport_always_top(True)
            except Exception:
                pass
            self.enabled = True
            self.render()
        except Exception as exc:
            print(f"[reward-gui] disabled: {exc}", file=sys.stderr)
            self.enabled = False
            self._closed = True
            self._safe_destroy()

    def update(
        self,
        *,
        header: str,
        episode_return: float,
        last_reward: float,
        step: int,
        action: int | str,
        seed: int | str,
        cumulative: Mapping[str, float],
        last_breakdown: Mapping[str, Any] | None,
        env_rows: Sequence[str] | None = None,
        events: Sequence[str] | None = None,
        status: str = "",
    ) -> None:
        if not self.enabled or self._dpg is None:
            return
        dpg = self._dpg
        try:
            dpg.set_value("rg_header", header)
            dpg.set_value("rg_ep_return", f"Episode return: {episode_return:+.3f}")
            dpg.set_value(
                "rg_last",
                f"Last step: {last_reward:+.3f} | action: {action} | step: {step} | seed: {seed}",
            )
            dpg.set_value("rg_status", status)
            for key, label, _ in REWARD_ROWS:
                value = float(cumulative.get(key, 0.0))
                dpg.set_value(f"rg_cum_{key}", f"{label:<14}: {value:+9.3f}")
            dpg.set_value("rg_cum_total", f"{'TOTAL':<14}: {episode_return:+9.3f}")
            dpg.set_value("rg_last_breakdown", format_last_breakdown(last_breakdown))
            if env_rows is not None and self._n_envs > 1:
                for idx in range(self._n_envs):
                    row = env_rows[idx] if idx < len(env_rows) else ""
                    dpg.set_value(f"rg_env_{idx}", row)
            event_lines = list(events or [])
            dpg.set_value("rg_events", "\n".join(event_lines[-6:]) if event_lines else "(no events yet)")
        except Exception as exc:
            print(f"[reward-gui] update failed: {exc}", file=sys.stderr)
            self.enabled = False

    def render(self) -> bool:
        if not self.enabled or self._dpg is None:
            return False
        try:
            if not self._dpg.is_dearpygui_running():
                self.enabled = False
                return False
            self._dpg.render_dearpygui_frame()
            return True
        except Exception as exc:
            print(f"[reward-gui] render failed: {exc}", file=sys.stderr)
            self.enabled = False
            return False

    def _safe_destroy(self) -> None:
        dpg = self._dpg
        self._dpg = None
        if dpg is None:
            return
        try:
            dpg.destroy_context()
        except Exception:
            pass

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        was_enabled = self.enabled
        self.enabled = False
        if was_enabled and self._dpg is not None:
            try:
                if self._dpg.is_dearpygui_running():
                    self._dpg.stop_dearpygui()
            except Exception:
                pass
        self._safe_destroy()
