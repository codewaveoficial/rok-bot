from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
import random
import threading
import time

import cv2
import numpy as np

from src.adb.device import AdbDevice
from src.vision import auto as vision_auto
from src.vision.auto import ActionKind, AutoHit
from src.vision.buildings import auto_locate_buildings
from src.vision.alliance_invite import find_invite_close, looks_like_alliance_invite
from src.vision.close_button import find_close_button, looks_like_promo_panel, point_on_panel
from src.vision.layout import LAYOUT_1280x720
from src.vision.locator import NO_LAYOUT_NAMES, Locator, Roi
from src.vision.matcher import MatchResult, TemplateMatcher
from src.vision.captcha import VerificationDetector
from src.vision.screens import screen_says_loading
from src.vision.screen_state import ScreenState, classify_screen

LogFn = Callable[[str], None]

CLOSE_POINTS: list[tuple[float, float, str]] = [
    # X de modal ABAIXO da barra de recursos (nunca y<=0.12 — gemas/VIP/pacotes)
    (0.78, 0.18, "X modal dir"),
    (0.72, 0.18, "X modal"),
    (0.69, 0.20, "X chat-info"),
]


@dataclass
class TaskContext:
    device: AdbDevice
    matcher: TemplateMatcher
    config: dict[str, Any]
    instance_cfg: dict[str, Any]
    log: LogFn
    last_screenshot: np.ndarray | None = None
    _locator: Locator | None = None
    # Preenchidos pelo worker (antes eram atributos dinâmicos com type: ignore)
    stop_event: threading.Event | None = None
    city_view_ready: bool = False
    _view_hint: str = ""
    _zoom_applied: bool = False
    _verification: VerificationDetector | None = None
    _debug_last: dict[str, float] = field(default_factory=dict)
    # Guarda de captcha: se detectado, nenhum toque novo é enviado e o worker
    # pausa mesmo que uma tarefa "engula" a exceção. O intervalo evita OCR a
    # cada toque (templates são rápidos; OCR de fallback custa ~0,5 s).
    captcha_detected: bool = False
    _captcha_guard_at: float = 0.0
    _CAPTCHA_GUARD_INTERVAL_S = 2.0
    # Setado por tasks que recentralizam a cidade (ex.: Construções via
    # mapa→cidade): o worker sabe que o zoom da cidade precisa ser reaplicado.
    zoom_lost: bool = False
    # Campos de treino sem confirmação de imagem neste ciclo (o Treino pula em
    # vez de clicar no ponto antigo). Preenchido por _apply_city_zoom.
    train_skip_fields: set[str] = field(default_factory=set)
    # Tarefas que não puderam nem ser avaliadas no ciclo (vista indisponível,
    # exceção, tela presa em carregamento). A rotação ESTRELA não avança com
    # esta lista preenchida: primeiro repete o ciclo no mesmo personagem.
    cycle_blocks: list[str] = field(default_factory=list)
    # Espera pela HUD real do mapa após o clique no botão do mapa (boot a
    # frio pode levar ~1 min); ver go_map/_wait_map_hud.
    _MAP_HUD_TIMEOUT_S = 90.0
    _MAP_HUD_RETRY_TIMEOUT_S = 60.0

    @property
    def locator(self) -> Locator:
        if self._locator is None:
            use_ocr = bool(self.config.get("use_ocr_buttons", True))
            self._locator = Locator(self.matcher, use_ocr=use_ocr)
        return self._locator

    def delay(self, scale: float = 1.0) -> None:
        low = int(self.config.get("min_delay_ms", 400))
        high = int(self.config.get("max_delay_ms", 1200))
        time.sleep(random.uniform(low, high) / 1000.0 * scale)

    @property
    def verification(self) -> VerificationDetector:
        if self._verification is None:
            self._verification = VerificationDetector(self.matcher)
        return self._verification

    def is_verification(self, screenshot: np.ndarray) -> tuple[bool, str]:
        """True se a tela parece um desafio de verificação/captcha."""
        return self.verification.check(screenshot)

    def wait(self, seconds: float) -> None:
        stop = self.stop_event
        if stop is not None:
            stop.wait(seconds)
        else:
            time.sleep(seconds)

    def ensure_not_verification(
        self,
        screenshot: np.ndarray | None = None,
        *,
        force: bool = False,
    ) -> None:
        """Bloqueia o toque se houver verificação/captcha na tela.

        Chamado pelo ``tap_xy`` (com intervalo para não rodar OCR a cada
        toque) e disponível para loops de múltiplos toques. Levanta
        ``CaptchaError`` e marca ``captcha_detected`` — o worker pausa mesmo
        que a tarefa capture a exceção.
        """
        from src.tasks.popups import CaptchaError

        if self.captcha_detected:
            raise CaptchaError("captcha")
        shot = screenshot if screenshot is not None else self.shot()
        if shot is None:
            return
        interval = self._CAPTCHA_GUARD_INTERVAL_S
        try:
            interval = float(
                self.config.get("captcha_tap_guard_interval_s", interval)
            )
        except (TypeError, ValueError):
            pass
        now = time.monotonic()
        if not force and interval > 0 and (now - self._captcha_guard_at) < interval:
            return
        self._captcha_guard_at = now
        try:
            hit, detail = self.is_verification(shot)
        except Exception:
            return
        if hit:
            self.captcha_detected = True
            self.log(
                "Verificacao detectada"
                + (f" ({detail})" if detail else "")
                + " — toque bloqueado; bot pausado nesta instância."
            )
            try:
                self.save_debug_frame(shot, "verificacao")
            except Exception:
                pass
            raise CaptchaError("captcha")

    def aborted(self) -> bool:
        return bool(self.stop_event and self.stop_event.is_set())

    def shot(self, refresh: bool = False) -> np.ndarray:
        if refresh or self.last_screenshot is None:
            self.last_screenshot = self.device.screenshot()
        return self.last_screenshot

    def size(self, screenshot: np.ndarray | None = None) -> tuple[int, int]:
        img = screenshot if screenshot is not None else self.shot()
        h, w = img.shape[:2]
        return w, h

    def tap_xy(
        self,
        x: int,
        y: int,
        label: str = "tap",
        *,
        quick: bool = False,
        ignore_hud_guard: bool = False,
    ) -> bool:
        # Screenshot fresco: ADB tap e mapeamento Win32 usam o mesmo frame
        self.shot(refresh=True)
        # Se a verificação aparecer no meio de uma tarefa (ex.: durante os
        # 12 toques de nível), não envia o toque para cima do desafio.
        self.ensure_not_verification(self.last_screenshot)
        w, h = self.size()
        if not ignore_hud_guard:
            blocked = self._hud_tap_blocked(x, y, w, h)
            if blocked:
                self.log(f"BLOQUEADO {label} em {x},{y} — zona {blocked} (evita gemas/HUD)")
                return False
        self.log(f"{label} em {x},{y}")
        result = self.device.tap(x, y)
        if result:
            self.log(str(result))
        if quick:
            self.wait(0.08)
        else:
            self.delay()
        self.last_screenshot = None
        return True

    def tap_ratio(
        self,
        nx: float,
        ny: float,
        label: str = "tap",
        *,
        quick: bool = False,
        ignore_hud_guard: bool = False,
    ) -> bool:
        w, h = self.size()
        return self.tap_xy(
            int(round(nx * w)),
            int(round(ny * h)),
            label,
            quick=quick,
            ignore_hud_guard=ignore_hud_guard,
        )

    def press_key(self, key: str, label: str | None = None, times: int = 1) -> bool:
        """Atalho de teclado Win32 na janela do jogo (ex.: B = busca)."""
        try:
            result = self.device.press_key(key, times=times)
            self.log(f"{label or f'tecla {key}'} — {result}")
            self.last_screenshot = None
            return True
        except Exception as exc:
            self.log(f"Falha tecla {key}: {exc}")
            return False

    @staticmethod
    def _hud_tap_blocked(x: int, y: int, w: int, h: int) -> str | None:
        """Nunca tocar barra de recursos/gemas nem ícones de pacotes (canto topo-direita)."""
        if w <= 0 or h <= 0:
            return None
        nx = x / float(w)
        ny = y / float(h)
        if ny < 0.12:
            return "barra de recursos/gemas"
        # Só o canto dos ícones de evento/pacote (antes 0.86x0.36 engolia grama da cidade)
        if nx > 0.92 and ny < 0.26:
            return "pacotes/eventos (direita)"
        return None

    def layout_point(self, name: str) -> tuple[float, float] | None:
        return LAYOUT_1280x720.get(name)

    def building_point(self, name: str) -> tuple[float, float] | None:
        points = self.instance_cfg.get("building_points") or {}
        if name in points:
            p = points[name]
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                return float(p[0]), float(p[1])
        return self.layout_point(name)

    def click_match(self, match: MatchResult, label: str) -> bool:
        x, y = match.center
        return self.tap_xy(x, y, f"{label} ({match.score:.2f})")

    def find_ui(
        self,
        screenshot: np.ndarray,
        names: list[str],
        *,
        near: tuple[int, int] | None = None,
        roi: Roi | None = None,
    ) -> MatchResult | None:
        """Template multi-escala (bonus). Preferir find_auto / click_auto."""
        return self.locator.find_any(screenshot, names, roi=roi, near=near)

    def find_auto(
        self,
        screenshot: np.ndarray,
        kind: str | ActionKind,
        *,
        near: tuple[int, int] | None = None,
    ) -> AutoHit | None:
        use_ocr = bool(self.config.get("use_ocr_buttons", True))
        return vision_auto.find_action(screenshot, kind, near=near, use_ocr=use_ocr)

    def _close_point_allowed(self, shot: np.ndarray, x: int, y: int) -> bool:
        """Ponto de 'fechar' na faixa superior exige um painel (ou fundo claro).

        A barra de eventos do topo tem ícones vermelhos e formas de X: sem esta
        guarda o bot "fecha" um evento e abre a loja. Um X de verdade fica na
        borda de um painel claro/colorido.
        """
        h, w = shot.shape[:2]
        if y >= h * 0.18:
            return True
        if point_on_panel(shot, x, y):
            return True
        y0, y1 = max(0, y - 18), min(h, y + 18)
        x0, x1 = max(0, x - 40), min(w, x + 10)
        neigh = shot[y0:y1, x0:x1]
        if neigh.size == 0:
            return False
        return float(neigh.mean()) > 130

    def click_auto(
        self,
        screenshot: np.ndarray,
        kind: str | ActionKind,
        label: str,
        *,
        near: tuple[int, int] | None = None,
        template_names: list[str] | None = None,
    ) -> bool:
        """Visao-first: auto/OCR → template (se houver) → nao usa layout cego."""
        hit = self.find_auto(screenshot, kind, near=near)
        if hit is not None:
            return self.tap_xy(hit.x, hit.y, f"{label} [{hit.source}]")
        # close especial via detector existente
        key = kind.value if isinstance(kind, ActionKind) else str(kind)
        if key == ActionKind.CLOSE.value:
            red = self.find_red_close_button(screenshot)
            if red is not None:
                return self.tap_xy(red[0], red[1], f"{label} [color]")
            # X cinza/branco/dourado (popups de evento/loja) — por forma, sem template.
            if self._looks_like_overlay(screenshot):
                shape = find_close_button(screenshot)
                if shape is not None:
                    if not self._close_point_allowed(screenshot, shape.x, shape.y):
                        self.log(
                            f"{label}: candidato a X em ({shape.x},{shape.y}) "
                            "ignorado — faixa de eventos sem painel detectado."
                        )
                    else:
                        return self.tap_xy(
                            shape.x,
                            shape.y,
                            f"{label} [forma {shape.color} {shape.score:.2f}]",
                            ignore_hud_guard=True,
                        )
        if template_names:
            match = self.find_ui(screenshot, template_names, near=near)
            if match:
                mx, my = match.center
                if key == ActionKind.CLOSE.value and not self._close_point_allowed(
                    screenshot, mx, my
                ):
                    self.log(
                        f"{label}: template de X em ({mx},{my}) ignorado — "
                        "faixa de eventos sem painel detectado."
                    )
                    return False
                return self.click_match(match, label)
        return False

    def click_template(self, screenshot: np.ndarray, names: list[str], label: str) -> bool:
        match = self.find_ui(screenshot, names)
        if not match:
            return False
        return self.click_match(match, label)

    def click_named(
        self,
        screenshot: np.ndarray,
        names: list[str],
        label: str,
        *,
        allow_layout: bool = False,
        near: tuple[int, int] | None = None,
    ) -> bool:
        # Mapeia nomes conhecidos para detectores automaticos primeiro
        auto_map = {
            "confirm": ActionKind.CONFIRM,
            "gather": ActionKind.GATHER,
            "attack": ActionKind.ATTACK,
            "march": ActionKind.MARCH,
            "claim": ActionKind.CLAIM,
            "collect": ActionKind.CLAIM,
            "close": ActionKind.CLOSE,
            "alliance_help": ActionKind.HELP_BADGE,
            "map_button": ActionKind.MAP_TOGGLE,
            "city_button": ActionKind.MAP_TOGGLE,
            "search": ActionKind.SEARCH_HUD,
        }
        for name in names:
            kind = auto_map.get(name)
            if kind is None:
                continue
            if self.click_auto(screenshot, kind, label, near=near, template_names=[name]):
                return True
        match = self.find_ui(screenshot, names, near=near)
        if match:
            return self.click_match(match, label)
        if not allow_layout:
            return False
        for name in names:
            if name in NO_LAYOUT_NAMES:
                continue
            point = self.layout_point(name)
            if point is not None:
                return self.tap_ratio(point[0], point[1], f"{label}/{name} [layout]")
        return False

    def screen_state(self, screenshot: np.ndarray | None = None) -> ScreenState:
        shot = screenshot if screenshot is not None else self.shot()
        return classify_screen(
            shot,
            matcher=self.matcher,
            locator=self.locator,
            is_loading=self.is_loading_screen(shot),
            is_city=self.is_in_city(shot),
            is_map=self.is_on_map(shot),
            is_overlay=self._looks_like_overlay(shot),
            is_exit=self.is_exit_dialog(shot),
        )

    def wait_for_state(
        self,
        wanted: ScreenState | set[ScreenState],
        *,
        timeout: float = 4.0,
        poll: float = 0.35,
    ) -> ScreenState | None:
        targets = wanted if isinstance(wanted, set) else {wanted}
        deadline = time.time() + timeout
        last = ScreenState.UNKNOWN
        while time.time() < deadline and not self.aborted():
            last = self.screen_state(self.shot(refresh=True))
            if last in targets:
                return last
            self.wait(poll)
        return None

    def auto_scan_buildings(self, *, overwrite: bool = False) -> int:
        """Localiza prédios por template e grava em instance_cfg['building_points']."""
        if not bool(self.config.get("auto_locate_buildings", False)):
            return 0
        shot = self.shot(refresh=True)
        if not self.is_in_city(shot):
            return 0
        existing = dict(self.instance_cfg.get("building_points") or {})
        found = auto_locate_buildings(
            shot,
            self.matcher,
            existing=existing,
            overwrite=overwrite,
        )
        if not found:
            return 0
        existing.update(found)
        self.instance_cfg["building_points"] = existing
        self.log(f"Auto-scan prédios: {', '.join(sorted(found.keys()))}")
        return len(found)

    def click_building(self, name: str, label: str | None = None) -> bool:
        point = self.building_point(name)
        if point is None:
            return False
        return self.tap_ratio(point[0], point[1], label or f"prédio {name}")

    def _is_blue_button(self, shot: np.ndarray, nx: float, ny: float, radius: int = 14) -> bool:
        h, w = shot.shape[:2]
        x, y = int(w * nx), int(h * ny)
        patch = shot[max(0, y - radius) : min(h, y + radius), max(0, x - radius) : min(w, x + radius)]
        if patch.size == 0:
            return False
        mean = patch.mean(axis=(0, 1))
        r, g, b = float(mean[0]), float(mean[1]), float(mean[2])
        return b > r + 20 and b > 110

    def find_color_blobs(
        self,
        screenshot: np.ndarray,
        mask: np.ndarray,
        *,
        min_pixels: int = 18,
        cell: int = 26,
        limit: int = 8,
        y0: int = 0,
        x0: int = 0,
    ) -> list[tuple[int, int]]:
        ys, xs = np.where(mask)
        if len(xs) < min_pixels:
            return []
        buckets: dict[tuple[int, int], list[tuple[int, int]]] = {}
        for yy, xx in zip(ys, xs):
            key = (yy // cell, xx // cell)
            buckets.setdefault(key, []).append((xx, yy))
        points: list[tuple[int, int, int]] = []
        for pts in buckets.values():
            if len(pts) < min_pixels:
                continue
            cx = int(sum(p[0] for p in pts) / len(pts)) + x0
            cy = int(sum(p[1] for p in pts) / len(pts)) + y0
            points.append((len(pts), cx, cy))
        points.sort(reverse=True)
        return [(x, y) for _, x, y in points[:limit]]

    def _city_region(self, shot: np.ndarray):
        h, w = shot.shape[:2]
        # evita HUD topo/base e barra direita
        y0, x0 = int(h * 0.18), int(w * 0.18)
        y1, x1 = int(h * 0.72), int(w * 0.78)
        return shot[y0:y1, x0:x1], x0, y0

    def find_heal_icons(self, screenshot: np.ndarray | None = None) -> list[tuple[int, int]]:
        shot = screenshot if screenshot is not None else self.shot()
        region, x0, y0 = self._city_region(shot)
        r = region[:, :, 0].astype(np.int16)
        g = region[:, :, 1].astype(np.int16)
        b = region[:, :, 2].astype(np.int16)
        # cruz vermelha do hospital — bem saturada (evita telhado)
        mask = (r > 200) & (g < 55) & (b < 55) & (r > g + 120)
        blobs = self.find_color_blobs(shot, mask, min_pixels=12, cell=16, limit=4, x0=x0, y0=y0)
        if len(blobs) >= 3:
            ys = [p[1] for p in blobs]
            if max(ys) - min(ys) < 50:
                return []
        return blobs[:2]

    def find_resource_bubbles(self, screenshot: np.ndarray | None = None) -> list[tuple[int, int]]:
        """Centros das bolhas de recurso da cidade (ícones com template)."""
        return [(b.x, b.y) for b in self.find_city_bubbles(screenshot)]

    def find_city_bubbles(self, screenshot: np.ndarray | None = None):
        """Bolhas de recurso da cidade (com tipo do recurso e score).

        Detecta os ícones de milho/madeira/pedra/ouro dentro do cartão da
        bolha — funciona tanto no cartão bege quanto no branco.
        """
        from src.vision.city_bubbles import find_city_bubbles

        shot = screenshot if screenshot is not None else self.shot()
        return find_city_bubbles(
            shot, game_language=str(self.config.get("game_language", "pt"))
        )

    def find_upgrade_arrows(self, screenshot: np.ndarray | None = None) -> list[tuple[int, int]]:
        shot = screenshot if screenshot is not None else self.shot()
        return [(h.x, h.y) for h in vision_auto.find_upgrade_arrows(shot)]

    def find_help_icons(self, screenshot: np.ndarray | None = None) -> list[tuple[int, int]]:
        """Botão de Ajuda da Aliança (aperto de mão) se houver ajuda pendente."""
        from src.vision.alliance_help import find_alliance_help

        shot = screenshot if screenshot is not None else self.shot()
        button = find_alliance_help(
            shot, game_language=str(self.config.get("game_language", "pt"))
        )
        return [(button.x, button.y)] if button is not None else []

    def _filter_bubble_row(self, points: list[tuple[int, int]]) -> list[tuple[int, int]]:
        """Remove falso positivo em fileira horizontal (muralha/UI)."""
        if len(points) < 3:
            return points
        ys = [p[1] for p in points]
        xs = [p[0] for p in points]
        if max(ys) - min(ys) < 24 and max(xs) - min(xs) > 80:
            return []
        if len(points) > 7:
            return []
        return points

    def _looks_like_reward_modal(self, shot: np.ndarray) -> bool:
        h, w = shot.shape[:2]
        # So faixa laranja típica de PARABÉNS / recompensa — evita falso positivo na cidade.
        ribbon = shot[int(h * 0.08) : int(h * 0.22), int(w * 0.30) : int(w * 0.70)]
        if ribbon.size == 0:
            return False
        rm = ribbon.mean(axis=(0, 1))
        r, g, b = float(rm[0]), float(rm[1]), float(rm[2])
        orange = r > 165 and 80 < g < 160 and b < 100 and r > b + 55 and r > g + 20
        if not orange:
            return False
        # Confirma botão azul abaixo
        return self._has_blue_confirm_blob(shot)

    def _has_blue_confirm_blob(self, shot: np.ndarray) -> bool:
        h, w = shot.shape[:2]
        y0, x0 = int(h * 0.60), int(w * 0.35)
        region = shot[y0 : int(h * 0.85), x0 : int(w * 0.65)]
        if region.size == 0:
            return False
        r = region[:, :, 0].astype(np.int16)
        g = region[:, :, 1].astype(np.int16)
        b = region[:, :, 2].astype(np.int16)
        mask = (b > 150) & (b > r + 40) & (b > g + 20) & (r < 120)
        return int(mask.sum()) > 200

    def find_confirm_button(self, screenshot: np.ndarray | None = None) -> tuple[int, int] | None:
        shot = screenshot if screenshot is not None else self.shot()
        if self._looks_like_reward_modal(shot):
            h, w = shot.shape[:2]
            y0, x0 = int(h * 0.58), int(w * 0.32)
            region = shot[y0 : int(h * 0.86), x0 : int(w * 0.68)]
            if region.size == 0:
                return None
            r = region[:, :, 0].astype(np.int16)
            g = region[:, :, 1].astype(np.int16)
            b = region[:, :, 2].astype(np.int16)
            mask = (b > 150) & (b > r + 40) & (b > g + 20) & (g > 70) & (r < 120)
            blobs = self.find_color_blobs(shot, mask, min_pixels=120, cell=28, limit=2, x0=x0, y0=y0)
            return blobs[0] if blobs else None
        return self.find_blue_action_button(shot)

    def find_blue_action_button(self, screenshot: np.ndarray | None = None) -> tuple[int, int] | None:
        """Botao azul grande (curar/treinar/confirmar) na metade inferior."""
        shot = screenshot if screenshot is not None else self.shot()
        h, w = shot.shape[:2]
        y0, x0 = int(h * 0.55), int(w * 0.28)
        region = shot[y0 : int(h * 0.88), x0 : int(w * 0.78)]
        if region.size == 0:
            return None
        r = region[:, :, 0].astype(np.int16)
        g = region[:, :, 1].astype(np.int16)
        b = region[:, :, 2].astype(np.int16)
        mask = (b > 155) & (b > r + 45) & (b > g + 25) & (r < 110)
        blobs = self.find_color_blobs(shot, mask, min_pixels=180, cell=30, limit=2, x0=x0, y0=y0)
        return blobs[0] if blobs else None

    def _looks_like_blue_panel(self, shot: np.ndarray) -> bool:
        """Painel AZUL claro cobrindo o centro. Exige azul vivo/brilhante.

        Antes bastava b>90: uma cidade escura/azulada (b≈94, brilho≈73) era
        classificada como painel azul — o overlay falso bloqueava o treino
        ("condição ainda não pronta") e o clear_ui ficava clicando à toa.
        """
        h, w = shot.shape[:2]
        center = shot[int(h * 0.20) : int(h * 0.75), int(w * 0.22) : int(w * 0.85)]
        if center.size == 0:
            return False
        mean = center.mean(axis=(0, 1))
        r, g, b = float(mean[0]), float(mean[1]), float(mean[2])
        brightness = (r + g + b) / 3.0
        green_var = float(center[:, :, 1].var())
        return bool(
            b > 120
            and b > r + 30
            and b > g + 12
            and brightness > 95
            and green_var < 2800
        )

    def find_red_close_button(self, screenshot: np.ndarray | None = None) -> tuple[int, int] | None:
        """Localiza botao X vermelho de fechar. Exige contexto de overlay (nao telhado/lanternas)."""
        shot = screenshot if screenshot is not None else self.shot()
        if not self._looks_like_overlay(shot):
            return None
        h, w = shot.shape[:2]
        r = shot[:, :, 0].astype(np.int16)
        g = shot[:, :, 1].astype(np.int16)
        b = shot[:, :, 2].astype(np.int16)
        # X vermelho saturado (evita telhado/lanterna/muralha)
        mask = (r > 155) & (g < 85) & (b < 85) & (r > g + 70) & (r > b + 70)
        mask[: int(h * 0.04), :] = False
        mask[int(h * 0.26) :, :] = False
        # Zona segura: X de modal/chat fica entre ~40% e ~82% da largura
        mask[:, : int(w * 0.42)] = False
        mask[:, int(w * 0.84) :] = False
        # Nunca na barra de recursos / ofertas do canto
        mask[: int(h * 0.11), int(w * 0.70) :] = False
        ys, xs = np.where(mask)
        if len(xs) < 18:
            return None
        cells: dict[tuple[int, int], list[tuple[int, int]]] = {}
        for x, y in zip(xs.tolist(), ys.tolist()):
            cells.setdefault((x // 10, y // 10), []).append((x, y))
        best = None
        hud_limit = int(h * 0.18)
        for pts in cells.values():
            if len(pts) < 16:
                continue
            xs_p = [p[0] for p in pts]
            ys_p = [p[1] for p in pts]
            bw = max(xs_p) - min(xs_p)
            bh = max(ys_p) - min(ys_p)
            # Botao X e compacto e quase quadrado
            if bw < 8 or bh < 8 or bw > 36 or bh > 36:
                continue
            if abs(bw - bh) > 14:
                continue
            cx, cy = int(sum(xs_p) / len(xs_p)), int(sum(ys_p) / len(ys_p))
            # Vizinhanca deve ter painel claro (pergaminho/modal), nao grama/cidade
            y0, y1 = max(0, cy - 18), min(h, cy + 18)
            x0, x1 = max(0, cx - 40), min(w, cx + 10)
            neigh = shot[y0:y1, x0:x1]
            if neigh.size == 0:
                continue
            nm = neigh.mean(axis=(0, 1))
            light = float(nm.mean()) > 130
            # Faixa superior = barra de eventos/notificações (fundo escuro).
            if cy < hud_limit and not self._close_point_allowed(shot, cx, cy):
                continue
            score = len(pts) + (40 if light else 0)
            if best is None or score > best[0]:
                best = (score, cx, cy)
        return (best[1], best[2]) if best else None

    def _looks_like_parchment_panel(self, shot: np.ndarray) -> bool:
        """Correio / pacotes / painel bege central."""
        h, w = shot.shape[:2]
        center = shot[int(h * 0.18) : int(h * 0.78), int(w * 0.22) : int(w * 0.82)]
        if center.size == 0:
            return False
        mean = center.mean(axis=(0, 1))
        r, g, b = float(mean[0]), float(mean[1]), float(mean[2])
        beige = (r + g + b) / 3.0 > 145 and r > 140 and g > 120 and b < 160 and abs(r - g) < 45
        if not beige:
            return False
        # Borda superior do painel mais escura/contraste
        top = shot[int(h * 0.12) : int(h * 0.20), int(w * 0.30) : int(w * 0.70)]
        if top.size == 0:
            return False
        return float(top.mean()) < float(center.mean()) + 5

    def is_train_panel(self, screenshot: np.ndarray | None = None) -> bool:
        """Painel TREINAMENTO DE … (não é popup — não fechar como modal genérico)."""
        shot = screenshot if screenshot is not None else self.shot()
        try:
            from src.vision.train_ui import looks_like_train_panel

            # Só sinais fortes do painel — não usar panel_primary_action sozinho
            # (evita confundir menu radial com a tela de treino).
            return looks_like_train_panel(shot)
        except Exception:
            return False

    def close_train_panel(self) -> bool:
        """Fecha o painel de treino: volta do Android primeiro, X como fallback.

        O X do painel fica na faixa superior da tela (y ≈ 68–86 px), onde a
        guarda de HUD bloqueava o toque; por isso o painel ficava residual e
        atrapalhava o campo seguinte. O back do Android fecha de forma
        confiável (validado no LDPlayer).
        """
        shot = self.shot(refresh=True)
        if not self.is_train_panel(shot):
            return False
        try:
            self.device.back()
            self.wait(0.45)
            if not self.is_train_panel(self.shot(refresh=True)):
                return True
        except Exception:
            pass
        # Fallback: X branco no canto superior-direito do painel (ignora guarda)
        for nx, ny, label in (
            (0.885, 0.105, "X treino"),
            (0.870, 0.120, "X treino 2"),
            (0.900, 0.095, "X treino 3"),
        ):
            self.tap_ratio(nx, ny, label, ignore_hud_guard=True)
            self.wait(0.35)
            if not self.is_train_panel(self.shot(refresh=True)):
                return True
        return not self.is_train_panel(self.shot(refresh=True))

    def _overlay_reason(self, shot: np.ndarray) -> str | None:
        """Qual detector enxergou overlay (para o log apontar o culpado)."""
        if self.is_train_panel(shot):
            return None  # treino não conta como popup bloqueante genérico
        checks = (
            ("exit_dialog", self.is_exit_dialog),
            ("reward_modal", self._looks_like_reward_modal),
            ("blue_panel", self._looks_like_blue_panel),
            ("alliance_chat", self._looks_like_alliance_chat),
            ("parchment", self._looks_like_parchment_panel),
            # Só é overlay de convite se o X confiável foi localizado. Um falso
            # positivo dos dois botões azuis (quadros da cidade) bloqueava
            # Aliança/Coleta/Treino e ainda podia levar a cliques no topo.
            (
                "alliance_invite",
                lambda s: looks_like_alliance_invite(s) and find_invite_close(s) is not None,
            ),
        )
        for name, check in checks:
            try:
                if check(shot):
                    return name
            except Exception:
                continue
        # Popup promocional (evento/loja): a heurística de painel colorido dava
        # falso positivo no mapa, que o bot passava a tratar como overlay. Só
        # considera promo quando NÃO há HUD forte de mapa (lupa/castelo).
        try:
            if not (
                self._find_search_lupa(shot) is not None or self._has_castle_button(shot)
            ) and looks_like_promo_panel(shot):
                return "promo"
        except Exception:
            pass
        return None

    def _looks_like_overlay(self, shot: np.ndarray) -> bool:
        return self._overlay_reason(shot) is not None

    def _looks_like_modal(self, shot: np.ndarray) -> bool:
        return self._looks_like_overlay(shot)

    def _looks_like_alliance_chat(self, shot: np.ndarray) -> bool:
        """Painel de chat da aliança cobrindo a metade esquerda (bloqueia toques na cidade)."""
        h, w = shot.shape[:2]
        panel = shot[int(h * 0.10) : int(h * 0.85), int(w * 0.10) : int(w * 0.48)]
        if panel.size == 0:
            return False
        mean = panel.mean(axis=(0, 1))
        r, g, b = float(mean[0]), float(mean[1]), float(mean[2])
        light = (r + g + b) / 3.0 > 150 and abs(r - g) < 35 and abs(g - b) < 40
        if not light:
            return False
        header = shot[int(h * 0.05) : int(h * 0.12), int(w * 0.12) : int(w * 0.45)]
        if header.size == 0:
            return False
        dark = float((header.mean(axis=2) < 70).mean())
        return dark > 0.35

    def has_blocking_overlay(self, screenshot: np.ndarray | None = None) -> bool:
        shot = screenshot if screenshot is not None else self.shot()
        return self._looks_like_overlay(shot)

    def is_loading_screen(self, screenshot: np.ndarray | None = None) -> bool:
        """Tela 'Carregando X%' / splash — nao e cidade."""
        shot = screenshot if screenshot is not None else self.shot()
        h, w = shot.shape[:2]
        # barra inferior tipica de loading
        bar = shot[int(h * 0.82) : int(h * 0.92), int(w * 0.22) : int(w * 0.78)]
        if bar.size == 0:
            return False
        r = bar[:, :, 0].astype(np.int16)
        g = bar[:, :, 1].astype(np.int16)
        b = bar[:, :, 2].astype(np.int16)
        # faixa azul da barra de progresso
        blue = (b > 140) & (b > r + 30) & (b > g + 10)
        blue_frac = float(blue.mean())
        # splash costuma ter centro bem iluminado e sem HUD de recursos tipico
        top_right = shot[int(h * 0.02) : int(h * 0.10), int(w * 0.55) : int(w * 0.95)]
        # na cidade ha icones de recurso; no loading o topo-direita e mais uniforme/escuro ou tip
        if blue_frac > 0.12:
            # A barra de loading é uma FAIXA FINA horizontal. Um popup roxo/azul
            # grande (evento/loja) também tem azul, mas preenche a região inteira.
            band_rows = float((blue.mean(axis=1) > 0.5).mean())
            if band_rows > 0.45:
                return False
            # confirma: sem globo/mapa azul no canto inferior-esquerdo
            corner = shot[int(h * 0.86) : int(h * 0.98), int(w * 0.02) : int(w * 0.12)]
            if corner.size == 0:
                return True
            cm = corner.mean(axis=(0, 1))
            looks_like_map_btn = cm[2] > cm[0] + 25 and cm[2] > 110
            return not looks_like_map_btn
        return False

    def is_loading_or_splash(self, screenshot: np.ndarray | None = None) -> bool:
        """Loading "Carregando X%" por visão OU OCR (barra quase vazia).

        O OCR só roda quando NÃO há HUD de cidade/mapa na tela — no chat da
        cidade pode aparecer a palavra "carregando" e não queremos pausar o
        bot por causa disso.
        """
        shot = screenshot if screenshot is not None else self.shot()
        if self.is_loading_screen(shot):
            return True
        try:
            if (
                self._has_builder_hammer(shot)
                or self._map_hud(shot)
                or self._has_map_city_toggle(shot)
            ):
                return False
        except Exception:
            pass
        return screen_says_loading(shot)

    def is_exit_dialog(self, screenshot: np.ndarray | None = None) -> bool:
        shot = screenshot if screenshot is not None else self.shot()
        if self.is_loading_screen(shot):
            return False
        # Painel de marcha/busca NÃO é o diálogo "Sair do jogo?": a heurística
        # de botão vermelho+azul dava falso positivo e o clear_ui tocava
        # "CANCELAR sair" (768,432) dentro do painel de marcha.
        try:
            from src.vision.gather_ui import (
                is_search_panel_really_open,
                march_button_present,
                march_panel_open,
            )

            if march_panel_open(shot) or march_button_present(shot) is not None:
                return False
            if is_search_panel_really_open(shot, getattr(self, "matcher", None)):
                return False
        except Exception:
            pass
        h, w = shot.shape[:2]
        left = shot[int(h * 0.55) : int(h * 0.66), int(w * 0.32) : int(w * 0.48)]
        right = shot[int(h * 0.55) : int(h * 0.66), int(w * 0.52) : int(w * 0.68)]
        if left.size == 0 or right.size == 0:
            return False
        lm = left.mean(axis=(0, 1))
        rm = right.mean(axis=(0, 1))
        left_red = lm[0] > lm[2] + 30 and lm[0] > 120
        right_blue = rm[2] > rm[0] + 20 and rm[2] > 110
        return bool(left_red and right_blue)

    def _has_builder_hammer(self, shot: np.ndarray, *, strict: bool = False) -> bool:
        """Martelo da cidade. strict=True exige template (evita falso positivo no mapa)."""
        from src.vision.locator import Roi

        if self.matcher.has_template("builder_hammer"):
            hit = self.find_ui(shot, ["builder_hammer"], roi=Roi(0.0, 0.60, 0.18, 0.82))
            if hit is not None and float(hit.score) >= 0.78:
                return True
        if strict:
            return False
        # Cor só se não houver sinal claro de mapa
        if self._find_search_lupa(shot) or self._has_castle_button(shot) or self._map_coord_bar(shot):
            return False
        hammer_spots = [
            (0.04, 0.72),
            (0.035, 0.70),
            (0.045, 0.75),
            (0.04, 0.68),
            (0.05, 0.73),
            (0.04, 0.71),
        ]
        return any(self._is_blue_button(shot, nx, ny, radius=16) for nx, ny in hammer_spots)

    def _has_map_city_toggle(self, shot: np.ndarray) -> bool:
        map_spots = [(0.055, 0.92), (0.055, 0.90), (0.06, 0.92), (0.05, 0.925), (0.055, 0.94)]
        return any(self._is_blue_button(shot, nx, ny) for nx, ny in map_spots)

    def _map_coord_bar(self, shot: np.ndarray) -> bool:
        """Barra escura de coordenadas no topo (típica do mapa)."""
        h, w = shot.shape[:2]
        top = shot[int(h * 0.01) : int(h * 0.09), int(w * 0.22) : int(w * 0.62)]
        if top.size == 0:
            return False
        dark = float((top.mean(axis=2) < 90).mean())
        bright = float((top.mean(axis=2) > 170).mean())
        return dark > 0.30 and bright > 0.02

    def _find_search_lupa(self, shot: np.ndarray) -> tuple[int, int] | None:
        """Lupa no mapa — faixa acima do castelo."""
        from src.vision.locator import Roi

        roi = Roi(0.0, 0.75, 0.16, 0.88)
        # Preferir template dedicado search_lupa; legado: "search"
        for name in ("search_lupa", "search"):
            if not self.matcher.has_template(name):
                continue
            match = self.find_ui(shot, [name], roi=roi)
            if match is not None and float(match.score) >= 0.75:
                cx, cy = match.center
                ny = cy / float(shot.shape[0])
                if 0.75 <= ny <= 0.88:
                    return int(cx), int(cy)

        hit = self.find_auto(shot, ActionKind.SEARCH_HUD)
        if hit is not None and hit.score >= 0.75:
            ny = hit.y / float(shot.shape[0])
            nx = hit.x / float(shot.shape[1])
            if 0.75 <= ny <= 0.88 and nx <= 0.16:
                return hit.x, hit.y
        return None

    def _has_castle_button(self, shot: np.ndarray) -> bool:
        """Botão castelo (voltar à cidade) — só no mapa."""
        from src.vision.locator import Roi

        if not self.matcher.has_template("city_button"):
            return False
        hit = self.find_ui(shot, ["city_button"], roi=Roi(0.0, 0.85, 0.18, 1.0))
        # 0.90: o botão de MAPA da cidade (círculo azul com globo) casava com
        # este template a 0.825 na conta rksA001 (leidian0), fazendo a cidade
        # inteira ser lida como mapa (Coleta cidade/go_city falhavam). No mapa
        # real o mesmo template dá ~0.997; a margem separa os dois.
        return hit is not None and float(hit.score) >= 0.90

    def _map_hud(self, shot: np.ndarray) -> bool:
        """Sinal visual FORTE de que o mapa está aberto.

        - lupa de busca à esquerda (template search_lupa/search), ou
        - botão castelo (city_button) no canto inferior esquerdo.

        Só o martelo sumir NÃO é sinal de mapa: no boot a frio a HUD some
        durante a transição e o toque no botão do mapa pode demorar dezenas
        de segundos para ser processado. Assumir o mapa nesse intervalo fazia
        a coleta clicar no layout da lupa (60,541), que na cidade cai sobre o
        botão azul do martelo.

        IMPORTANTE: usar só o match ESTRITO. O template ``search_lupa`` com
        limiar folgado (0.68) casa com o botão do martelo na cidade (medido:
        0.71–0.76) — foi o que fez o bot "confirmar" o mapa ainda na cidade e
        abrir o menu Construir. No mapa real o ``_find_search_lupa`` (>=0.75)
        ou o botão castelo confirmam.
        """
        return (
            self._find_search_lupa(shot) is not None
            or self._has_castle_button(shot)
        )

    def _wait_map_hud(self, timeout_s: float) -> tuple[bool, np.ndarray]:
        """Espera a HUD do mapa aparecer; para cedo se o martelo (cidade) surgir."""
        deadline = time.monotonic() + max(0.0, float(timeout_s))
        shot = self.shot(refresh=True)
        while True:
            if self._map_hud(shot):
                return True, shot
            if self._has_builder_hammer(shot):
                return False, shot
            if time.monotonic() >= deadline:
                return False, shot
            self.wait(0.5)
            shot = self.shot(refresh=True)

    def fix_view(self, kind: str) -> None:
        """Trava a vista após uma transição intencional (city/map)."""
        if kind not in {"city", "map"}:
            return
        self._view_hint = kind
        self.log(f"Vista fixada: {kind}")

    def _view_kind_vision(self, shot: np.ndarray) -> str:
        """Classificação só por visão (sem hint)."""
        if self.is_loading_screen(shot) or self.is_exit_dialog(shot):
            return "unknown"

        hammer = self._has_builder_hammer(shot)
        # Martelo = cidade (prioridade — evita falso “mapa” na cidade)
        if hammer:
            return "city"

        # Sinais fortes de mapa
        if self._has_castle_button(shot):
            return "map"
        if self._find_search_lupa(shot) is not None:
            return "map"

        # Bolhas de recurso = cidade
        if len(self.find_resource_bubbles(shot)) >= 1:
            return "city"

        # Barra de coords sozinha é fraca (HUD da cidade também escurece o topo)
        # Só conta como mapa se NÃO houver toggle+bolhas e houver lupa já checada
        if self._map_coord_bar(shot) and self._has_castle_button(shot):
            return "map"

        # Globo / botão inferior sem martelo detectado: assume CIDADE
        # (no mapa o castelo costuma casar com city_button acima)
        if self._has_map_city_toggle(shot):
            return "city"
        return "unknown"

    def _view_kind(self, shot: np.ndarray) -> str:
        """Hint de transição; visão forte de cidade sempre vence."""
        hint = getattr(self, "_view_hint", None)
        vision = self._view_kind_vision(shot)

        # Martelo / cidade forte sempre manda
        if vision == "city":
            self._view_hint = "city"
            return "city"

        if vision == "map":
            self._view_hint = "map"
            return "map"

        # Hint map só se não houver martelo (nem por cor)
        if hint == "map":
            if self._has_builder_hammer(shot):
                self._view_hint = "city"
                return "city"
            return "map"

        if hint == "city":
            return "city"
        return vision

    def is_in_city(self, screenshot: np.ndarray | None = None) -> bool:
        shot = screenshot if screenshot is not None else self.shot()
        return self._view_kind(shot) == "city"

    def is_on_map(self, screenshot: np.ndarray | None = None) -> bool:
        shot = screenshot if screenshot is not None else self.shot()
        if self._looks_like_modal(shot):
            return False
        return self._view_kind(shot) == "map"

    def clear_ui(self, rounds: int = 6) -> bool:
        """Fecha overlays. Nunca usa ESC. Nunca clica topo-direita (pacotes/VIP)."""
        acted = False
        for i in range(rounds):
            if self.aborted():
                break
            shot = self.shot(refresh=True)
            try:
                reason = self._overlay_reason(shot)
                if reason:
                    self.log(f"clear_ui: overlay detectado por '{reason}'.")
            except Exception:
                pass
            if self.is_loading_screen(shot):
                self.log("Tela de carregamento — aguardando.")
                self.wait(2.0)
                continue
            if self.is_verification(shot)[0]:
                break
            # Não destruir painel de treino / upgrade com cliques de "popup"
            if self.is_train_panel(shot):
                self.log("Painel de treino aberto — clear_ui não mexe.")
                break
            try:
                from src.vision.upgrade_ui import find_first_ir_button, looks_like_upgrade_panel

                if looks_like_upgrade_panel(shot) or find_first_ir_button(shot) is not None:
                    self.log("Painel de upgrade/Ir aberto — clear_ui não mexe.")
                    break
            except Exception:
                pass
            if self.is_exit_dialog(shot):
                self.tap_ratio(0.60, 0.60, "CANCELAR sair")
                acted = True
                self.wait(0.5)
                continue
            if self._looks_like_reward_modal(shot):
                confirm = self.find_confirm_button(shot)
                if confirm is not None:
                    self.tap_xy(confirm[0], confirm[1], "CONFIRMAR")
                else:
                    self.tap_ratio(0.50, 0.78, "CONFIRMAR fallback")
                acted = True
                self.wait(0.45)
                continue
            # NÃO usar confirm/claim por cor aqui: o detector de blob azul
            # clica Ir/Aprimorar do painel de upgrade e inicia obra sem querer.
            # Só templates reais de fechar / claim, ou X vermelho abaixo.
            if self.click_named(
                shot, ["close"], "popup", allow_layout=False
            ):
                acted = True
                self.wait(0.35)
                continue
            claim = self.matcher.find_any(shot, ["claim", "collect", "confirm"])
            if claim is not None and self._looks_like_reward_modal(shot):
                self.click_match(claim, "popup/claim")
                acted = True
                self.wait(0.35)
                continue

            overlay = self._looks_like_overlay(shot)
            if overlay:
                # Popups de evento/loja: o X por cor/forma erra o alvo e toca em
                # botões de compra (gemas). O back do Android fecha com segurança.
                from src.vision.close_button import looks_like_promo_panel

                if looks_like_promo_panel(shot):
                    try:
                        self.device.back()
                        acted = True
                        self.log("Popup de evento/loja — back do Android")
                        self.wait(0.5)
                        continue
                    except Exception:
                        pass
                red_x = self.find_red_close_button(shot)
                if red_x is not None:
                    if not self._close_point_allowed(shot, red_x[0], red_x[1]):
                        # X vermelho na barra de eventos (topo) não é fechar
                        # painel: clicar ali abre loja/evento ("cliques
                        # estranhos"). Só fecha se for um X de painel real.
                        self.log(
                            f"clear_ui: X vermelho em ({red_x[0]},{red_x[1]}) "
                            "ignorado — faixa de eventos/HUD sem painel; não clico."
                        )
                    else:
                        self.tap_xy(red_x[0], red_x[1], "X vermelho")
                        acted = True
                        self.wait(0.45)
                        continue
                if self._looks_like_alliance_chat(shot):
                    self.tap_ratio(0.50, 0.50, "recolher chat")
                    acted = True
                    self.wait(0.4)
                    continue
                # X por forma (cinza/branco/dourado/vermelho) — popups de evento/loja
                shape = find_close_button(shot)
                if shape is not None:
                    if not self._close_point_allowed(shot, shape.x, shape.y):
                        # Antes este ramo tocava o X mesmo depois do
                        # click_auto tê-lo ignorado como "faixa de eventos".
                        # Em teste ao vivo isso abriu "Reabastecer Recursos".
                        self.log(
                            f"clear_ui: X em ({shape.x},{shape.y}) ignorado — "
                            "faixa de eventos/HUD sem painel; não clico."
                        )
                    else:
                        self.tap_xy(
                            shape.x,
                            shape.y,
                            f"X (forma {shape.color}, {shape.score:.2f})",
                            ignore_hud_guard=True,
                        )
                        acted = True
                        self.wait(0.45)
                        continue
                # Fallback seguro: X de modal (abaixo da barra de recursos/gemas)
                nx, ny, label = CLOSE_POINTS[i % len(CLOSE_POINTS)]
                w, h = self.size(shot)
                px, py = int(round(nx * w)), int(round(ny * h))
                if (
                    not (ny < 0.14 or (ny < 0.16 and nx > 0.70))
                    and self._close_point_allowed(shot, px, py)
                    and point_on_panel(shot, px, py)
                ):
                    self.tap_xy(px, py, label)
                    acted = True
                    self.wait(0.4)
                else:
                    self.log(
                        f"clear_ui: fallback {label} em ({px},{py}) ignorado — "
                        "sem painel/HUD; não clico."
                    )

                # Último recurso: back do Android — fecha popups de evento/loja
                # empilhados (ex.: "ESPECIAIS DA FORJA" -> "Oferta Especial").
                if self._looks_like_overlay(self.shot(refresh=True)):
                    try:
                        self.device.back()
                        acted = True
                        self.log("Popup persistiu — back do Android")
                        self.wait(0.5)
                    except Exception:
                        pass
                continue

            # Cidade/mapa limpos: nao clicar nada
            if self.is_in_city(shot) or self.is_on_map(shot):
                break
            # Estado desconhecido sem overlay: para (evita abrir pacotes)
            self.log("UI desconhecida sem overlay — nao forco clique.")
            break
        if not acted:
            try:
                if self._looks_like_overlay(shot):
                    self.log(
                        "Popup detectado mas nenhum X encontrado — salvando frame "
                        "em logs/ para análise."
                    )
                    self.save_debug_frame(shot, "popup_sem_x")
            except Exception:
                pass
        return acted

    def save_debug_frame(
        self, shot: np.ndarray, label: str, *, min_interval_s: float = 60.0
    ) -> str | None:
        """Salva o frame em logs/ (com intervalo mínimo por rótulo) para depuração."""
        now = time.time()
        if now - self._debug_last.get(label, 0.0) < min_interval_s:
            return None
        self._debug_last[label] = now
        try:
            path = Path("logs") / f"{label}_{time.strftime('%Y%m%d_%H%M%S')}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(path), cv2.cvtColor(shot, cv2.COLOR_RGB2BGR))
            self.log(f"Frame de debug salvo: {path}")
            return str(path)
        except Exception as exc:
            self.log(f"Falha ao salvar frame de debug: {exc}")
            return None

    def go_city(self) -> bool:
        shot = self.shot(refresh=True)
        try:
            reason = self._overlay_reason(shot)
            if reason:
                self.log(f"go_city: overlay detectado por '{reason}' — fechando antes.")
                self.clear_ui(rounds=2)
        except Exception:
            pass
        shot = self.shot(refresh=True)
        for _ in range(8):
            if not self.is_loading_screen(shot):
                break
            self.log("Carregando — aguardando para entrar na cidade...")
            self.wait(1.2)
            shot = self.shot(refresh=True)
        if self.is_loading_screen(shot):
            self.log("Ainda carregando — nao entro na cidade ainda.")
            return False

        kind = self._view_kind(shot)
        self.log(f"Vista atual: {kind}")
        if kind == "city" or self._has_builder_hammer(shot):
            self.fix_view("city")
            self.log("Já está na cidade.")
            return True
        if kind != "map":
            if self._has_map_city_toggle(shot) and self._has_builder_hammer(shot):
                self.fix_view("city")
                self.log("Já está na cidade (martelo).")
                return True
            # Sem sinal de mapa: não clica
            if not self._has_castle_button(shot) and not self._find_search_lupa(shot):
                if self._has_map_city_toggle(shot):
                    # Ambíguo — se hint diz mapa, precisa clicar; senão assume cidade
                    if getattr(self, "_view_hint", None) != "map":
                        self.fix_view("city")
                        self.log("Já está na cidade (HUD).")
                        return True

        if kind != "map" and not self._has_castle_button(shot) and not self._find_search_lupa(shot):
            self.log("Vista indefinida — não clico no castelo às cegas.")
            return getattr(self, "_view_hint", None) == "city"

        self.log("Entrando na cidade (castelo)...")
        w, h = self.size(shot)
        for label, nx, ny, pause in (
            ("castelo cidade", 0.055, 0.92, 2.0),
            ("castelo cidade 2", 0.055, 0.90, 2.0),
        ):
            self.tap_xy(int(round(w * nx)), int(round(h * ny)), label)
            self.wait(pause)
            for _ in range(6):
                if self.is_loading_screen():
                    self.wait(1.0)
                    continue
                break
            shot = self.shot(refresh=True)
            if self._has_builder_hammer(shot) or self._view_kind_vision(shot) == "city":
                self.fix_view("city")
                self.log("Voltou para a cidade.")
                return True
        self.log("Falha: continua fora da cidade após cliques no castelo.")
        return False

    def _close_unknown_overlay(self) -> bool:
        """Fecha painel/overlay que cobre a cidade quando a visão fica indefinida.

        Caso real (leidian1, 18:32): o painel "Tropas" abriu, o detector de
        cabeçalho falhou e o bot deixou o painel aberto; a visão virou
        "unknown" e Coleta cidade/Aliança não rodaram. Aqui, se a visão não é
        cidade nem mapa e o widget de marchas não está visível, um back fecha
        o painel — sem clicar no topo/eventos.
        """
        from src.vision.gather_ui import find_march_queue_toggle, troops_panel_open
        from src.vision.screens import find_login_start

        shot = self.shot(refresh=True)
        try:
            if self.is_loading_screen(shot) or self.is_exit_dialog(shot):
                return False
        except Exception:
            # Sem matcher/OCR (testes ou ambiente quebrado): não mexe.
            return False
        try:
            if self.is_verification(shot)[0]:
                return False
        except Exception:
            pass
        try:
            if (
                find_login_start(
                    shot, game_language=str(self.config.get("game_language", "pt"))
                )
                is not None
            ):
                return False
        except Exception:
            pass
        if troops_panel_open(shot):
            panelish = True
        else:
            try:
                vision = self._view_kind_vision(shot)
            except Exception:
                return False
            if vision in ("city", "map"):
                return False
            if find_march_queue_toggle(shot) is not None:
                return False
            # Visão indefinida + widget de marchas ausente = painel/overlay.
            panelish = True
        if not panelish:
            return False
        try:
            self.device.back()
        except Exception:
            return False
        self.wait(0.55)
        self.last_screenshot = None
        shot = self.shot(refresh=True)
        try:
            return self._view_kind_vision(shot) in ("city", "map")
        except Exception:
            return False

    def prepare_city_view(self, *, zoom: bool | None = None) -> bool:
        # Sempre garante a vista da CIDADE. O antigo atalho "gather_only"
        # (gather ligado + upgrade desligado) pulava o go_city e fazia o
        # treino rodar com a vista do mapa — removido.
        shot = self.shot(refresh=True)
        if self.is_loading_screen(shot):
            self.log("Carregando — prepare_city_view adiado.")
            return False
        if self._close_unknown_overlay():
            shot = self.shot(refresh=True)
        if self.has_blocking_overlay(shot):
            self.clear_ui(rounds=2)
        if self.is_in_city():
            self.log("Cidade OK.")
        elif not self.go_city():
            self.log("Nao consegui entrar na cidade limpa.")
            return False

        already = self.city_view_ready
        do_zoom = bool(self.config.get("city_zoom_out", True)) and not already if zoom is None else zoom

        if not do_zoom:
            self._zoom_applied = False
            self.train_skip_fields = set()
        elif self._zoom_applied and self.is_in_city():
            # Idempotente: o worker já aplicou o zoom para este módulo.
            return True

        if do_zoom and self.is_in_city():
            return self._apply_city_zoom()
        elif self.is_in_city():
            self.auto_scan_buildings(overwrite=False)
        return self.is_in_city()

    def prepare_city_view_for_marking(self, *, zoom: bool = True) -> bool:
        """Marcação de prédios: overlay real; zoom opcional (treino marca sem zoom).

        A captura de calibração sempre parte de uma câmera renovada (mapa →
        cidade). Assim os pontos marcados usam a mesma vista-base que o bot
        reproduz no treino, sem herdar um zoom/pan da sessão anterior.
        """
        shot = self.shot(refresh=True)
        if self.is_loading_screen(shot):
            self.log("Carregando — marcação adiada.")
            return False
        if self._close_unknown_overlay():
            shot = self.shot(refresh=True)
        if self.has_blocking_overlay(shot):
            self.log("Overlay detectado — fechando com cuidado...")
            self.clear_ui(rounds=2)
        if self.is_in_city():
            self.log("Cidade OK para marcar.")
        elif not self.go_city():
            self.log("Não consegui entrar na cidade para marcar.")
            return False
        if not self._reset_city_to_default():
            return False
        if zoom:
            return self._apply_city_zoom(fresh=True, verify=False)
        self.log("Marcação sem zoom.")
        return self.is_in_city()

    def _reset_city_to_default(self) -> bool:
        """Abre o mapa e volta à cidade: renova a câmera para a vista padrão."""
        self.log("Resetando câmera da cidade (mapa → cidade)...")
        try:
            opened = self.go_map()
        except Exception as exc:
            self.log(f"Aviso ao abrir o mapa para resetar a câmera: {exc}")
            opened = False
        self.wait(0.8)
        if not opened:
            try:
                shot = self.shot(refresh=True)
                if self.is_in_city(shot):
                    self.log("Não consegui abrir o mapa para resetar a câmera.")
                    return False
            except Exception:
                return False
        try:
            if not self.go_city():
                self.log("Não consegui voltar para a cidade após resetar a câmera.")
                return False
        except Exception as exc:
            self.log(f"Falha ao voltar para a cidade após resetar a câmera: {exc}")
            return False
        self.wait(0.7)
        self._view_hint = "city"
        return bool(self.is_in_city())

    def _pending_train_fields(self) -> set[str]:
        """Campos de treino marcados como sem confirmação (personagem/sessão)."""
        from src.vision.city_zoom import TRAIN_FIELDS

        character = (self.instance_cfg or {}).get("character")
        raw: Any = None
        if isinstance(character, dict):
            raw = character.get("train_unconfirmed_fields")
        if raw is None:
            raw = (self.instance_cfg or {}).get("train_unconfirmed_fields")
        if not isinstance(raw, (list, tuple, set)):
            return set()
        return {str(name) for name in raw if str(name) in TRAIN_FIELDS}

    def _set_train_unconfirmed_fields(self, fields: set[str]) -> None:
        """Registra em memória (por personagem) os campos sem confirmação.

        ``train_skip_fields`` é o que o Treino consulta no ciclo atual; a
        chave no personagem faz o próximo ciclo reavaliar esses campos pela
        imagem em vez de confiar no ponto antigo.
        """
        from src.vision.city_zoom import TRAIN_FIELDS

        pending = sorted(name for name in fields if name in TRAIN_FIELDS)
        character = (self.instance_cfg or {}).get("character")
        target = character if isinstance(character, dict) else self.instance_cfg
        if pending:
            target["train_unconfirmed_fields"] = pending
        else:
            target.pop("train_unconfirmed_fields", None)
        self.train_skip_fields = set(pending)

    def _locate_train_fields(
        self, shot: np.ndarray, ref: dict[str, Any]
    ) -> tuple[bool, np.ndarray]:
        """Localiza os campos pela imagem, após reset+reaplicação do zoom.

        Atualiza em memória apenas os campos confirmados (score individual
        mínimo, média mínima, área jogável e posições distintas) e revalida
        esses pontos numa captura nova. Campo sem confirmação entra em
        ``train_unconfirmed_fields`` (por personagem, em memória) e é pulado
        pelo Treino, em vez de ser clicado no ponto antigo. Retorna
        ``(ok, frame_atual)``.
        """
        from src.vision.city_zoom import (
            FIELD_LABELS,
            RELOCATE_MIN_FIELDS,
            RELOCATE_MIN_MEAN_SCORE,
            RELOCATE_MIN_SCORE,
            TRAIN_FIELDS,
            relocate_train_fields,
            verify_train_zoom,
        )

        old_points = dict(self.instance_cfg.get("building_points") or {})
        relocated = relocate_train_fields(shot, old_points, ref)
        if not relocated.partial_ok:
            if relocated.score_text():
                self.log(
                    "Não localizei campos de treino confiáveis pela imagem "
                    f"({relocated.reason or 'confiança insuficiente'}; "
                    f"pontuações: {relocated.score_text()})."
                )
            else:
                self.log("Não localizei campos de treino confiáveis pela imagem.")
            return False, shot

        # Candidatos = campos aceitos individualmente (>= RELOCATE_MIN_SCORE,
        # dentro da área jogável, sem colisão de posição).
        candidates = {
            name: relocated.points[name]
            for name in relocated.pixels
            if name in relocated.points
        }
        if not candidates:
            return False, shot
        # Revalida numa captura nova: o campo que cair na nova captura também
        # fica de fora. O critério é o mesmo do aceite individual.
        points = dict(old_points)
        points.update(candidates)
        shot = self.shot(refresh=True)
        check = verify_train_zoom(
            shot, points, ref, min_corr=RELOCATE_MIN_SCORE, min_matches=1
        )
        fresh = {name: float(check.scores.get(name, 0.0)) for name in candidates}
        accepted = {
            name: point
            for name, point in candidates.items()
            if fresh.get(name, 0.0) >= RELOCATE_MIN_SCORE
        }
        mean_fresh = (
            sum(fresh[name] for name in accepted) / len(accepted) if accepted else 0.0
        )
        min_fields = min(RELOCATE_MIN_FIELDS, relocated.total)
        if len(accepted) < min_fields or mean_fresh < RELOCATE_MIN_MEAN_SCORE:
            fresh_text = ", ".join(
                f"{name}={fresh.get(name, 0.0):.2f}" for name in relocated.scores
            )
            self.log(
                "A localização não se confirmou na nova captura "
                f"({len(accepted)}/{relocated.total} campos >= {RELOCATE_MIN_SCORE:.2f}, "
                f"média {mean_fresh:.2f}, mínimo {RELOCATE_MIN_MEAN_SCORE:.2f}; "
                f"{fresh_text}) — não uso esses pontos."
            )
            return False, shot

        # Commit só dos confirmados; os demais não são clicados neste ciclo.
        points = dict(old_points)
        points.update(accepted)
        self.instance_cfg["building_points"] = points
        character = self.instance_cfg.get("character")
        if isinstance(character, dict):
            char_points = dict(character.get("building_points") or {})
            char_points.update(accepted)
            character["building_points"] = char_points

        evaluated = set(relocated.scores)
        full = len(accepted) >= len(evaluated)
        pending = set() if full else (set(TRAIN_FIELDS) - set(accepted))
        self._set_train_unconfirmed_fields(pending)

        char_label = str(self.instance_cfg.get("character_label") or "personagem atual")
        where = (
            "busca local"
            if relocated.source == "local"
            else "busca na cidade inteira"
        )
        accepted_scores = ", ".join(
            f"{name}={fresh[name]:.2f}" for name in relocated.scores if name in accepted
        )
        if full:
            self.log(
                f"Campos localizados pela imagem ({relocated.total}/{relocated.total}, "
                f"{where}): {relocated.summary(fields=accepted)}."
            )
            self.log(f"Pontos de treino atualizados para {char_label} (nesta sessão).")
            self.log(
                f"Zoom conferido após localizar os campos: "
                f"{len(accepted)}/{relocated.total} alinhados "
                f"(média {mean_fresh:.2f}; {accepted_scores})."
            )
        else:
            skipped_labels = ", ".join(
                FIELD_LABELS.get(name, name)
                for name in TRAIN_FIELDS
                if name in pending
            )
            self.log(
                f"Campos localizados pela imagem ({len(accepted)}/{relocated.total} "
                f"com confiança, {where}): {relocated.summary(fields=accepted)}."
            )
            self.log(
                f"Pontos de treino atualizados para {char_label} (nesta sessão): "
                f"{len(accepted)} campo(s); sem confiança: {skipped_labels or 'nenhum'}."
            )
            self.log(
                f"Zoom conferido nos campos localizados: "
                f"{len(accepted)}/{relocated.total} (média {mean_fresh:.2f}; "
                f"{accepted_scores}); pulando campo(s) sem confirmação: "
                f"{skipped_labels}."
            )
        return True, shot

    def _apply_city_zoom(self, *, fresh: bool = False, verify: bool = True) -> bool:
        """Aplica o zoom out e confere a vista; se falhar, reseta e reaplica.

        O Ctrl+wheel nem sempre deixa a câmera na mesma altura (foco da janela,
        zoom anterior etc.). Quando há uma referência salva ao marcar os campos
        de treino, comparamos os quatro recortes com essa referência. Se a
        conferência falhar, abrimos o mapa, voltamos à cidade e reaplicamos o
        zoom (até 3 tentativas). A localização pela imagem só é tentada DEPOIS
        de resetar a câmera e reaplicar o zoom, e só aceita campos com
        confiança mínima na área jogável; campo sem confiança é pulado pelo
        Treino (nunca clicado no ponto antigo). Sem referência, o zoom é
        aplicado uma vez sobre a câmera renovada e o log avisa para marcar os
        campos.
        """
        from src.config import city_zoom_params
        from src.vision.city_zoom import (
            FIELD_LABELS,
            ref_matches_settings,
            verify_train_zoom,
        )

        if not self.is_in_city():
            return False
        _, steps, delta = city_zoom_params(self.config)
        ref = None
        if verify:
            candidate = (self.instance_cfg or {}).get("train_zoom_ref")
            if ref_matches_settings(candidate, steps=steps, wheel_delta=delta):
                ref = candidate
            elif isinstance(candidate, dict) and candidate.get("patches"):
                self.log(
                    "Referência de zoom do Treino foi capturada com outro zoom — "
                    "não uso para conferir; remarcar campos reativa a conferência."
                )
        max_attempts = 3 if ref is not None else 1
        # A pendência é honorada mesmo sem referência válida: campo sem
        # confirmação continua fora do treino até ser reconfirmado pela imagem.
        pending_fields = self._pending_train_fields()
        self.train_skip_fields = set(pending_fields)
        if ref is None and not fresh:
            # Sem referência ainda dá para normalizar a câmera: parte da vista
            # padrão em vez de herdar um zoom/pan da sessão anterior.
            self.log(
                "Sem referência de zoom do Treino — resetando a câmera antes de "
                "aplicar (marque os campos para ativar a conferência)."
            )
            if not self._reset_city_to_default():
                return False

        for attempt in range(1, max_attempts + 1):
            if attempt > 1:
                self.log(
                    "Zoom não confere — abrindo o mapa, voltando à cidade e "
                    f"reaplicando (tentativa {attempt}/{max_attempts})..."
                )
                if not self._reset_city_to_default():
                    return False
            self.log(f"Afastando camera (Ctrl+wheel x{steps})...")
            try:
                self.shot(refresh=True)
                zoom_msg = self.device.zoom_out(steps=steps, wheel_delta=delta)
                self.log(zoom_msg)
                self.wait(0.9)
                self.last_screenshot = None
                # Sem clear_ui agressivo após zoom — só cancela diálogo de sair.
                shot = self.shot(refresh=True)
                if self.is_exit_dialog(shot):
                    self.tap_ratio(0.60, 0.60, "CANCELAR sair")
                    self.wait(0.4)
                    shot = self.shot(refresh=True)
                if self.is_on_map(shot):
                    self.log("Zoom foi para o mapa — voltando para a cidade.")
                    self.go_city()
                    self.wait(0.5)
                    shot = self.shot(refresh=True)
                if not self.is_in_city(shot):
                    self.log("Saiu da cidade apos zoom - recuperando.")
                    self.go_city()
                    self.wait(0.5)
                    shot = self.shot(refresh=True)
                if not self.is_in_city(shot):
                    self.log(
                        f"Zoom: não estou na cidade após aplicar "
                        f"(tentativa {attempt}/{max_attempts})."
                    )
                    if attempt < max_attempts:
                        continue
                    self.log("Zoom não confirmado — não sigo com a vista errada.")
                    return False
                if ref is not None:
                    shot = self.shot(refresh=True)
                    check = verify_train_zoom(
                        shot,
                        self.instance_cfg.get("building_points") or {},
                        ref,
                    )
                    pending_labels = ", ".join(
                        FIELD_LABELS.get(name, name) for name in sorted(pending_fields)
                    )
                    if check.ok and not pending_fields:
                        self.log(
                            f"Zoom conferido: {check.matched}/{check.total} campos de "
                            f"treino alinhados (mínimo {check.need}; {check.score_text()})."
                        )
                        self.train_skip_fields = set()
                    elif attempt == 1:
                        # A câmera pode estar deslocada/com outro zoom: primeiro
                        # renova a vista (mapa→cidade) e reaplica. Localizar
                        # campos na vista errada foi o que aceitou Quartel a 0.50
                        # em (577,74), na HUD, no run de 29/12.
                        if check.ok:
                            self.log(
                                "Zoom confere nos pontos atuais, mas há campo(s) "
                                f"pendente(s) de confirmação ({pending_labels}) — vou "
                                "resetar a câmera (mapa → cidade), reaplicar e "
                                "localizar os campos pela imagem."
                            )
                            try:
                                self.save_debug_frame(shot, "treino_zoom_pendente")
                            except Exception:
                                pass
                        else:
                            self.log(
                                f"Zoom NÃO confere: {check.matched}/{check.total} campos "
                                f"alinhados (mínimo {check.need}; {check.score_text()}). "
                                "Vou resetar a câmera (mapa → cidade) e reaplicar o "
                                "zoom antes de tentar localizar os campos."
                            )
                            try:
                                self.save_debug_frame(shot, "treino_zoom_falhou")
                            except Exception:
                                pass
                        continue
                    else:
                        # Tentativa >= 2: já houve reset (mapa→cidade) e zoom
                        # reaplicado nesta tentativa; só agora localizamos.
                        if check.ok:
                            self.log(
                                "Zoom confere nos pontos atuais, mas há campo(s) "
                                f"pendente(s) de confirmação ({pending_labels}) — vou "
                                "localizar os campos pela imagem para confirmar."
                            )
                        else:
                            self.log(
                                f"Zoom NÃO confere após reset: {check.matched}/{check.total} "
                                f"campos alinhados (mínimo {check.need}; {check.score_text()}). "
                                "Vou procurar os campos pela imagem..."
                            )
                        located, shot = self._locate_train_fields(shot, ref)
                        if located:
                            pending_fields = self._pending_train_fields()
                        else:
                            try:
                                self.save_debug_frame(shot, "treino_localizacao_falhou")
                            except Exception:
                                pass
                            if attempt < max_attempts:
                                continue
                            try:
                                self.save_debug_frame(shot, "treino_campos_falhou")
                            except Exception:
                                pass
                            self.log(
                                f"Zoom não confirmado após {max_attempts} tentativas — "
                                "não sigo com a vista errada."
                            )
                            return False
                elif fresh and not verify:
                    self.log("Zoom da cidade aplicado (captura de calibração).")
                else:
                    self.log(
                        "Zoom da cidade aplicado (sem referência para conferir; "
                        "marque os campos para ativar a conferência)."
                    )
                self.city_view_ready = True
                self._zoom_applied = True
                self.auto_scan_buildings(overwrite=False)
                return True
            except Exception as exc:
                self.log(f"Zoom out falhou (tentativa {attempt}/{max_attempts}): {exc}")
                if attempt >= max_attempts:
                    return False
        return False

    def go_map(self) -> bool:
        shot = self.shot(refresh=True)
        # Se há martelo, estamos na cidade — ignora hint de mapa
        if self._has_builder_hammer(shot):
            self.fix_view("city")

        # Hint map só vale com sinal forte (lupa/castelo)
        if getattr(self, "_view_hint", None) == "map":
            if self._find_search_lupa(shot) or self._has_castle_button(shot):
                self.log("Já está no mapa (vista fixada).")
                return True
            if not self._has_builder_hammer(shot) and self._view_kind_vision(shot) == "map":
                self.log("Já está no mapa (vista fixada).")
                return True
            # Hint duvidoso — continua e abre o mapa de verdade
            self.log("Hint de mapa duvidoso — abrindo o mapa pelo botão.")
            self._view_hint = "city"

        if self.has_blocking_overlay(shot):
            self.clear_ui(rounds=2)
        shot = self.shot(refresh=True)
        kind = self._view_kind(shot)
        self.log(f"Vista antes do mapa: {kind}")
        if kind == "map" and (
            self._find_search_lupa(shot) or self._has_castle_button(shot)
        ):
            self.fix_view("map")
            self.log("Já está no mapa.")
            return True

        # Partir da cidade
        if kind != "city":
            if self._has_builder_hammer(shot) or self._has_map_city_toggle(shot):
                self.fix_view("city")
                kind = "city"
            elif not self.go_city():
                self.log("Não estou na cidade — não abro o mapa.")
                return False

        self.log("Abrindo o mapa...")
        shot = self.shot(refresh=True)
        w, h = self.size(shot)
        # Sempre o botão inferior (globo) — nunca o martelo (~y 0.72)
        map_y = int(round(h * 0.92))
        map_x = int(round(w * 0.055))
        # Preferir template map_button; senão layout fixo baixo
        clicked = False
        if self.matcher.has_template("map_button"):
            from src.vision.locator import Roi

            match = self.find_ui(shot, ["map_button"], roi=Roi(0.0, 0.86, 0.18, 1.0))
            if match is not None and float(match.score) >= 0.75:
                clicked = self.tap_xy(int(match.center[0]), int(match.center[1]), "mapa")
        if not clicked:
            self.tap_xy(map_x, map_y, "mapa [layout]")
        self.wait(2.0)
        for _ in range(10):
            if not self.is_loading_screen():
                break
            self.log("Carregando mapa...")
            self.wait(0.8)

        # A HUD do mapa (lupa/castelo) pode demorar bastante no boot a frio.
        # Só declaramos o mapa aberto com um sinal REAL da HUD; "o martelo
        # sumiu" não basta (a cidade some durante a transição e o toque pode
        # demorar ~1 min para ser processado pelo emulador lento).
        opened, shot = self._wait_map_hud(self._MAP_HUD_TIMEOUT_S)
        if opened:
            self.fix_view("map")
            self.log("Mapa aberto (HUD do mapa confirmada).")
            return True

        if not self._has_builder_hammer(shot):
            # Sem martelo e sem HUD: transição/carregando. NÃO assumir o mapa.
            self.log(
                "HUD do mapa (lupa/castelo) não apareceu — não vou assumir o mapa; "
                "tento de novo no próximo ciclo."
            )
            return False

        # Ainda na cidade: o toque no botão do mapa não registrou. Tenta de novo.
        self.log("Ainda na cidade — retry no botão do mapa (baixo).")
        self.tap_xy(map_x, map_y, "mapa [retry]")
        self.wait(2.0)
        opened, shot = self._wait_map_hud(self._MAP_HUD_RETRY_TIMEOUT_S)
        if opened:
            self.fix_view("map")
            self.log("Mapa aberto no retry (HUD confirmada).")
            return True

        if self._has_builder_hammer(shot):
            self.log("Ainda na cidade após o retry — não consegui abrir o mapa.")
        else:
            self.log(
                "HUD do mapa não apareceu após o retry — não vou assumir o mapa."
            )
        return False

    def dismiss_popups(self, rounds: int = 3) -> bool:
        return self.clear_ui(rounds=rounds)


class BaseTask(ABC):
    name: str = "task"
    title: str = "Tarefa"
    templates: list[str] = []
    use_layout_fallback: bool = True
    # Vista da cidade: True = afasta câmera antes; False = marca/roda sem zoom
    use_city_zoom: bool = False

    def missing_templates(self, matcher: TemplateMatcher) -> list[str]:
        return [name for name in self.templates if not matcher.has_template(name)]

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        if self.use_layout_fallback:
            return True
        if not self.templates:
            return True
        return ctx.matcher.find_any(screenshot, self.templates) is not None

    @abstractmethod
    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        raise NotImplementedError
