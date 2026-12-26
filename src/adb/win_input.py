"""Clique na janela do BlueStacks via Win32 quando o ADB input falha."""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from dataclasses import dataclass

import numpy as np

# Win32 é carregado sob demanda: o módulo fica importável em Linux/CI
# (os testes unitários importam o pacote sem Windows).
user32 = None
gdi32 = None


def _user32():
    global user32
    if user32 is None:
        user32 = ctypes.windll.user32
    return user32


def _gdi32():
    global gdi32
    if gdi32 is None:
        gdi32 = ctypes.windll.gdi32
    return gdi32


_DPI_READY = False
_VIEWPORT_CACHE: dict[str, tuple[float, tuple[int, int, int, int]]] = {}

# SendInput / mouse
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79


def ensure_dpi_awareness() -> None:
    """Evita clique deslocado em monitores com escala 125%/150%."""
    global _DPI_READY
    if _DPI_READY:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            _user32().SetProcessDPIAware()
        except Exception:
            pass
    _DPI_READY = True


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class INPUT(ctypes.Structure):
    class _I(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    _anonymous_ = ("i",)
    _fields_ = [("type", wintypes.DWORD), ("i", _I)]


def _send_input(*items: INPUT) -> None:
    if not items:
        return
    arr = (INPUT * len(items))(*items)
    _user32().SendInput(len(items), ctypes.byref(arr), ctypes.sizeof(INPUT))


def _screen_to_absolute(sx: int, sy: int) -> tuple[int, int]:
    """Converte pixel da tela virtual para coordenada absoluta SendInput (0..65535)."""
    vx = _user32().GetSystemMetrics(SM_XVIRTUALSCREEN)
    vy = _user32().GetSystemMetrics(SM_YVIRTUALSCREEN)
    vw = max(1, _user32().GetSystemMetrics(SM_CXVIRTUALSCREEN))
    vh = max(1, _user32().GetSystemMetrics(SM_CYVIRTUALSCREEN))
    ax = int(round((int(sx) - vx) * 65535 / max(1, vw - 1)))
    ay = int(round((int(sy) - vy) * 65535 / max(1, vh - 1)))
    return max(0, min(65535, ax)), max(0, min(65535, ay))


def click_screen(sx: int, sy: int) -> None:
    """Clique multi-monitor (coordenadas físicas da tela virtual)."""
    ensure_dpi_awareness()
    ax, ay = _screen_to_absolute(int(sx), int(sy))
    move = INPUT(type=INPUT_MOUSE)
    move.mi = MOUSEINPUT(
        ax, ay, 0, MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, 0, None
    )
    down = INPUT(type=INPUT_MOUSE)
    down.mi = MOUSEINPUT(ax, ay, 0, MOUSEEVENTF_LEFTDOWN | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, 0, None)
    up = INPUT(type=INPUT_MOUSE)
    up.mi = MOUSEINPUT(ax, ay, 0, MOUSEEVENTF_LEFTUP | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, 0, None)
    # Move + clique via SendInput (mais estável que SetCursorPos em multi-monitor/DPI)
    _send_input(move)
    time.sleep(0.02)
    _send_input(down)
    time.sleep(0.04)
    _send_input(up)


@dataclass
class WindowRect:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return max(1, self.right - self.left)

    @property
    def height(self) -> int:
        return max(1, self.bottom - self.top)


def _enum_windows() -> list[tuple[int, str]]:
    results: list[tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _lparam):
        if not _user32().IsWindowVisible(hwnd):
            return True
        length = _user32().GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buff = ctypes.create_unicode_buffer(length + 1)
        _user32().GetWindowTextW(hwnd, buff, length + 1)
        title = buff.value
        cls = ctypes.create_unicode_buffer(256)
        _user32().GetClassNameW(hwnd, cls, 256)
        class_name = cls.value
        is_emu = (
            "BlueStacks" in title
            or "Rise of Kingdoms" in title
            or "RoK" in title
            or class_name == "LDPlayerMainFrame"
            or "LDPlayer" in title
            or title.startswith("Farm_")
        )
        if is_emu:
            results.append((int(hwnd), title))
        return True

    _user32().EnumWindows(callback, 0)
    return results


def find_bluestacks_window(prefer_title: str | None = None) -> tuple[int, str] | None:
    """Encontra janela do emulador (LDPlayer ou BlueStacks legado)."""
    windows = _enum_windows()
    if not windows:
        return None
    if prefer_title:
        prefer = prefer_title.lower().strip()
        for hwnd, title in windows:
            if title.lower().strip() == prefer:
                return hwnd, title
        scored: list[tuple[int, int, str]] = []
        for hwnd, title in windows:
            t = title.lower()
            if prefer in t or t in prefer:
                scored.append((len(title), hwnd, title))
        if scored:
            scored.sort(reverse=True)
            _, hwnd, title = scored[0]
            return hwnd, title
        # LDPlayer: Farm_1, Farm_1-1
        for hwnd, title in windows:
            if prefer.replace("_", "").replace("-", "") in title.lower().replace("_", "").replace(
                "-", ""
            ):
                return hwnd, title
        if prefer.endswith("1") or "player 1" in prefer or prefer_title.endswith("_1"):
            for hwnd, title in windows:
                if "app player 1" in title.lower() or title.lower().endswith("-1"):
                    return hwnd, title
        if prefer.endswith("2") or "player 2" in prefer or prefer_title.endswith("_2"):
            for hwnd, title in windows:
                if "app player 2" in title.lower() or title.lower().endswith("-2"):
                    return hwnd, title
        if prefer in {"pie64", "bluestacks app player"} or prefer.endswith("pie64"):
            for hwnd, title in windows:
                if title.lower().strip() == "bluestacks app player":
                    return hwnd, title
    # Preferência: LDPlayer Farm_* ativo
    for hwnd, title in windows:
        if title.lower().startswith("farm_"):
            return hwnd, title
    for hwnd, title in windows:
        if title.lower().strip() == "bluestacks app player":
            return hwnd, title
    for hwnd, title in windows:
        if "app player" in title.lower():
            return hwnd, title
    return windows[0]


def find_ldplayer_render_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Área do jogo no LDPlayer: filho RenderWindow / TheRender / subWin."""
    ensure_dpi_awareness()
    best: tuple[int, int, int, int] | None = None
    best_area = 0
    for child in _enum_child_windows(hwnd):
        if not _user32().IsWindowVisible(child):
            continue
        cls = ctypes.create_unicode_buffer(256)
        _user32().GetClassNameW(child, cls, 256)
        title_len = _user32().GetWindowTextLengthW(child)
        title_buf = ctypes.create_unicode_buffer(title_len + 1)
        _user32().GetWindowTextW(child, title_buf, title_len + 1)
        class_name = cls.value
        title = title_buf.value
        is_surface = (
            class_name in {"RenderWindow", "subWin"}
            or title in {"TheRender", "sub"}
            or "Render" in class_name
        )
        if not is_surface:
            continue
        rect = wintypes.RECT()
        if not _user32().GetWindowRect(child, ctypes.byref(rect)):
            continue
        w = int(rect.right - rect.left)
        h = int(rect.bottom - rect.top)
        if w < 200 or h < 150:
            continue
        # Descarta rects absurdos (minimizado / off-screen)
        if abs(rect.left) > 20000 or abs(rect.top) > 20000:
            continue
        area = w * h
        if area > best_area:
            best_area = area
            best = (int(rect.left), int(rect.top), w, h)
    return best


def find_hd_player_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """
    Área real do jogo: LDPlayer RenderWindow ou BlueStacks HD-Player.
    """
    ld = find_ldplayer_render_rect(hwnd)
    if ld is not None:
        return ld

    ensure_dpi_awareness()
    best: tuple[int, int, int, int] | None = None
    best_area = 0
    for child in _enum_child_windows(hwnd):
        if not _user32().IsWindowVisible(child):
            continue
        cls = ctypes.create_unicode_buffer(256)
        _user32().GetClassNameW(child, cls, 256)
        title_len = _user32().GetWindowTextLengthW(child)
        title_buf = ctypes.create_unicode_buffer(title_len + 1)
        _user32().GetWindowTextW(child, title_buf, title_len + 1)
        class_name = cls.value
        title = title_buf.value
        is_surface = (
            class_name == "BlueStacksApp"
            or title == "HD-Player"
            or (class_name.startswith("Qt") and "HD-Player" in title)
        )
        if not is_surface:
            continue
        rect = wintypes.RECT()
        if not _user32().GetWindowRect(child, ctypes.byref(rect)):
            continue
        w = int(rect.right - rect.left)
        h = int(rect.bottom - rect.top)
        if w < 200 or h < 150:
            continue
        area = w * h
        if area > best_area:
            best_area = area
            best = (int(rect.left), int(rect.top), w, h)
    return best


def find_game_viewport(
    hwnd: int,
    game_rgb: np.ndarray | None,
    game_w: int,
    game_h: int,
) -> tuple[int, int, int, int]:
    """
    Retorna (screen_left, screen_top, width, height) da área do jogo no emulador.

    Prioridade:
      1) Match do screenshot ADB dentro da janela (mais preciso com letterbox)
      2) RenderWindow / HD-Player (se aspecto ~16:9)
      3) Letterbox no client
    """
    ensure_dpi_awareness()
    client = get_client_rect_screen(hwnd)
    cache_key = str(hwnd)
    now = time.time()
    cached = _VIEWPORT_CACHE.get(cache_key)
    if cached and now - cached[0] < 1.0:
        return cached[1]

    viewport: tuple[int, int, int, int] | None = None
    if game_rgb is not None:
        viewport = _match_viewport(hwnd, game_rgb, game_w, game_h, client)

    if viewport is None:
        viewport = find_hd_player_rect(hwnd)
        if viewport is not None:
            _l, _t, vw, vh = viewport
            aspect = game_w / max(1, game_h)
            if abs((vw / max(1, vh)) - aspect) > 0.08:
                # Superfície com chrome/letterbox — não confiar
                viewport = None

    if viewport is None:
        viewport = _letterbox_viewport(client, game_w, game_h)

    _VIEWPORT_CACHE[cache_key] = (now, viewport)
    return viewport


def focus_window(prefer_title: str | None = None) -> tuple[int, str]:
    ensure_dpi_awareness()
    found = find_bluestacks_window(prefer_title)
    if not found:
        raise RuntimeError(
            "Janela do LDPlayer não encontrada. Deixe a instância visível (ex.: Farm_1)."
        )
    hwnd, title = found
    force_foreground(hwnd)
    return hwnd, title


def get_client_rect_screen(hwnd: int) -> WindowRect:
    ensure_dpi_awareness()
    rect = wintypes.RECT()
    _user32().GetClientRect(hwnd, ctypes.byref(rect))
    point = wintypes.POINT(rect.left, rect.top)
    _user32().ClientToScreen(hwnd, ctypes.byref(point))
    left, top = point.x, point.y
    point2 = wintypes.POINT(rect.right, rect.bottom)
    _user32().ClientToScreen(hwnd, ctypes.byref(point2))
    return WindowRect(left, top, point2.x, point2.y)


def capture_client_rgb(hwnd: int) -> np.ndarray | None:
    """Captura a area cliente da janela (RGB) para achar o viewport do jogo."""
    ensure_dpi_awareness()
    client = get_client_rect_screen(hwnd)
    w, h = client.width, client.height
    if w < 10 or h < 10:
        return None

    hwnd_dc = _user32().GetDC(hwnd)
    mem_dc = _gdi32().CreateCompatibleDC(hwnd_dc)
    bmp = _gdi32().CreateCompatibleBitmap(hwnd_dc, w, h)
    _gdi32().SelectObject(mem_dc, bmp)
    # BitBlt do client (0,0)
    SRCCOPY = 0x00CC0020
    _gdi32().BitBlt(mem_dc, 0, 0, w, h, hwnd_dc, 0, 0, SRCCOPY)

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER)]

    bmi = BITMAPINFO()
    bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = w
    bmi.bmiHeader.biHeight = -h  # top-down
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    bmi.bmiHeader.biCompression = 0

    buf = (ctypes.c_ubyte * (w * h * 4))()
    _gdi32().GetDIBits(mem_dc, bmp, 0, h, buf, ctypes.byref(bmi), 0)

    _gdi32().DeleteObject(bmp)
    _gdi32().DeleteDC(mem_dc)
    _user32().ReleaseDC(hwnd, hwnd_dc)

    arr = np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 4)
    # BGRA -> RGB
    return arr[:, :, 2::-1].copy()


def _enum_child_windows(hwnd: int) -> list[int]:
    children: list[int] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def callback(child, _lparam):
        children.append(int(child))
        return True

    _user32().EnumChildWindows(hwnd, callback, 0)
    return children


def _match_viewport(
    hwnd: int,
    game_rgb: np.ndarray,
    game_w: int,
    game_h: int,
    client: WindowRect,
) -> tuple[int, int, int, int] | None:
    try:
        import cv2
    except ImportError:
        return None

    win = capture_client_rgb(hwnd)
    if win is None:
        return None
    wh, ww = win.shape[:2]
    win_bgr = cv2.cvtColor(win, cv2.COLOR_RGB2BGR)
    game_bgr = cv2.cvtColor(game_rgb, cv2.COLOR_RGB2BGR)

    # Patch grande no centro — escala fina, aspecto 16:9 preservado
    gx0, gy0 = int(game_w * 0.18), int(game_h * 0.12)
    pw, ph = int(game_w * 0.64), int(game_h * 0.55)
    patch = game_bgr[gy0 : gy0 + ph, gx0 : gx0 + pw]
    if patch.size == 0:
        return None

    best: tuple[float, int, int, int, int] | None = None
    for scale_i in range(50, 100):
        scale = scale_i / 100.0
        tw, th = int(round(game_w * scale)), int(round(game_h * scale))
        if tw > ww or th > wh:
            continue
        sw, sh = max(8, int(round(pw * scale))), max(8, int(round(ph * scale)))
        if sh >= wh or sw >= ww:
            continue
        patch_s = cv2.resize(patch, (sw, sh), interpolation=cv2.INTER_AREA)
        res = cv2.matchTemplate(win_bgr, patch_s, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        if max_val < 0.55:
            continue
        left = int(round(max_loc[0] - gx0 * scale))
        top = int(round(max_loc[1] - gy0 * scale))
        if best is None or max_val > best[0]:
            best = (float(max_val), left, top, tw, th)

    if best is None:
        return None

    _, left, top, tw, th = best
    # Refino por MAD num vizinhanca pequena
    refined = (left, top, tw, th)
    best_mad = None
    for dl in range(-3, 4):
        for dt in range(-3, 4):
            L, T = left + dl, top + dt
            if L < 0 or T < 0 or L + tw > ww or T + th > wh:
                continue
            crop = win[T : T + th, L : L + tw]
            rs = cv2.resize(game_rgb, (tw, th), interpolation=cv2.INTER_AREA)
            mad = float(np.mean(np.abs(crop.astype(np.float32) - rs.astype(np.float32))))
            if best_mad is None or mad < best_mad:
                best_mad = mad
                refined = (L, T, tw, th)

    left, top, tw, th = refined
    left = max(0, min(left, ww - 10))
    top = max(0, min(top, wh - 10))
    tw = min(tw, ww - left)
    th = min(th, wh - top)
    # Força aspecto do jogo (evita stretch que desloca Y)
    aspect = game_w / max(1, game_h)
    if abs((tw / max(1, th)) - aspect) > 0.01:
        th = max(1, int(round(tw / aspect)))
        th = min(th, wh - top)
    return (client.left + left, client.top + top, tw, th)


def _letterbox_viewport(client: WindowRect, game_w: int, game_h: int) -> tuple[int, int, int, int]:
    """Fallback: encaixa 16:9 no client, reservando chrome tipico do BS5."""
    # toolbar topo ~48px e sidebar direita ~62px em muitos layouts
    top_chrome = 48 if client.height > 600 else 0
    right_chrome = 62 if client.width > 900 else 0
    avail_w = max(10, client.width - right_chrome)
    avail_h = max(10, client.height - top_chrome)
    aspect = game_w / max(1, game_h)
    if avail_w / avail_h > aspect:
        vh = avail_h
        vw = int(vh * aspect)
    else:
        vw = avail_w
        vh = int(vw / aspect)
    left = client.left + (avail_w - vw) // 2
    top = client.top + top_chrome + (avail_h - vh) // 2
    return left, top, vw, vh


def force_foreground(hwnd: int) -> None:
    """Forca foco no BlueStacks mesmo com a GUI do bot aberta."""
    ensure_dpi_awareness()
    kernel32 = ctypes.windll.kernel32  # Windows-only: função só roda no Windows
    foreground = _user32().GetForegroundWindow()
    if foreground == hwnd:
        return
    cur = kernel32.GetCurrentThreadId()
    fg_tid = _user32().GetWindowThreadProcessId(foreground, None)
    tg_tid = _user32().GetWindowThreadProcessId(hwnd, None)
    if fg_tid:
        _user32().AttachThreadInput(cur, fg_tid, True)
    if tg_tid and tg_tid != fg_tid:
        _user32().AttachThreadInput(cur, tg_tid, True)
    _user32().ShowWindow(hwnd, 9)  # SW_RESTORE
    _user32().BringWindowToTop(hwnd)
    _user32().SetForegroundWindow(hwnd)
    if fg_tid:
        _user32().AttachThreadInput(cur, fg_tid, False)
    if tg_tid and tg_tid != fg_tid:
        _user32().AttachThreadInput(cur, tg_tid, False)
    time.sleep(0.15)


def _send_ctrl_down(times: int = 1) -> None:
    """Ctrl+Down via SendInput (seta precisa de EXTENDEDKEY)."""
    INPUT_KEYBOARD = 1
    KEYEVENTF_EXTENDEDKEY = 0x0001
    KEYEVENTF_KEYUP = 0x0002
    VK_CONTROL = 0x11
    VK_DOWN = 0x28

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class INPUT(ctypes.Structure):
        class _I(ctypes.Union):
            _fields_ = [("ki", KEYBDINPUT)]

        _anonymous_ = ("i",)
        _fields_ = [("type", wintypes.DWORD), ("i", _I)]

    def _key(vk: int, *, up: bool = False, extended: bool = False) -> INPUT:
        flags = 0
        if extended:
            flags |= KEYEVENTF_EXTENDEDKEY
        if up:
            flags |= KEYEVENTF_KEYUP
        scan = _user32().MapVirtualKeyW(vk, 0)
        inp = INPUT()
        inp.type = INPUT_KEYBOARD
        inp.ki = KEYBDINPUT(vk, scan, flags, 0, None)
        return inp

    _user32().SendInput(1, ctypes.byref(_key(VK_CONTROL)), ctypes.sizeof(INPUT))
    time.sleep(0.06)
    try:
        for _ in range(max(1, times)):
            _user32().SendInput(
                1, ctypes.byref(_key(VK_DOWN, extended=True)), ctypes.sizeof(INPUT)
            )
            time.sleep(0.05)
            _user32().SendInput(
                1,
                ctypes.byref(_key(VK_DOWN, up=True, extended=True)),
                ctypes.sizeof(INPUT),
            )
            time.sleep(0.12)
    finally:
        _user32().SendInput(1, ctypes.byref(_key(VK_CONTROL, up=True)), ctypes.sizeof(INPUT))



def tap_window(
    game_x: int,
    game_y: int,
    game_w: int,
    game_h: int,
    prefer_title: str | None = None,
    game_rgb: np.ndarray | None = None,
) -> str:
    hwnd, title = focus_window(prefer_title)
    # Sempre reconsulta a superficie HD-Player (barato e evita cache stale)
    _VIEWPORT_CACHE.pop(str(hwnd), None)
    left, top, vw, vh = find_game_viewport(hwnd, game_rgb, game_w, game_h)
    sx = left + int(round(float(game_x) * vw / max(1, game_w)))
    sy = top + int(round(float(game_y) * vh / max(1, game_h)))
    # Mantém dentro do viewport (1px de margem)
    sx = max(left + 1, min(left + vw - 2, sx))
    sy = max(top + 1, min(top + vh - 2, sy))
    force_foreground(hwnd)
    time.sleep(0.05)
    click_screen(sx, sy)
    return f"win32 click em {sx},{sy} viewport={vw}x{vh} origin={left},{top} ({title})"


def press_escape(prefer_title: str | None = None, times: int = 1) -> str:
    _, title = focus_window(prefer_title)
    vk = 0x1B
    for _ in range(max(1, times)):
        _user32().keybd_event(vk, 0, 0, 0)
        time.sleep(0.04)
        _user32().keybd_event(vk, 0, 2, 0)
        time.sleep(0.25)
    return f"win32 ESC x{times} ({title})"


def press_key(key: str, prefer_title: str | None = None, times: int = 1) -> str:
    """Pressiona uma tecla simples (ex.: 'b' para busca do RoK) na janela focada."""
    _, title = focus_window(prefer_title)
    raw = (key or "").strip()
    if not raw:
        raise ValueError("tecla vazia")
    # Letras/dígitos: VK = código ASCII maiúsculo
    ch = raw[0]
    if ch.isalpha():
        vk = ord(ch.upper())
    elif ch.isdigit():
        vk = ord(ch)
    else:
        # Atalhos especiais comuns
        special = {
            "esc": 0x1B,
            "escape": 0x1B,
            "enter": 0x0D,
            "return": 0x0D,
            "space": 0x20,
            "tab": 0x09,
        }
        vk = special.get(raw.lower())
        if vk is None:
            raise ValueError(f"tecla não suportada: {key}")
    for _ in range(max(1, times)):
        _user32().keybd_event(vk, 0, 0, 0)
        time.sleep(0.04)
        _user32().keybd_event(vk, 0, 2, 0)
        time.sleep(0.2)
    return f"win32 key '{ch}' x{max(1, times)} ({title})"


def _inject_pinch_zoom_out(hwnd: int, left: int, top: int, vw: int, vh: int, steps: int) -> bool:
    """Pinça multitouch real (dois dedos se aproximando = zoom out)."""
    try:
        # Constantes Win32
        POINTER_FLAG_DOWN = 0x00010000 | 0x0002 | 0x0004
        POINTER_FLAG_UPDATE = 0x00020000 | 0x0002 | 0x0004
        POINTER_FLAG_UP = 0x00040000
        PT_TOUCH = 2

        class POINTER_INFO(ctypes.Structure):
            _fields_ = [
                ("pointerType", wintypes.DWORD),
                ("pointerId", wintypes.UINT),
                ("frameId", wintypes.UINT),
                ("pointerFlags", wintypes.UINT),
                ("sourceDevice", wintypes.HANDLE),
                ("hwndTarget", wintypes.HWND),
                ("ptPixelLocation", wintypes.POINT),
                ("ptHimetricLocation", wintypes.POINT),
                ("ptPixelLocationRaw", wintypes.POINT),
                ("ptHimetricLocationRaw", wintypes.POINT),
                ("dwTime", wintypes.DWORD),
                ("historyCount", wintypes.UINT),
                ("InputData", ctypes.c_int),
                ("dwKeyStates", wintypes.DWORD),
                ("PerformanceCount", ctypes.c_uint64),
                ("ButtonChangeType", ctypes.c_int),
            ]

        class POINTER_TOUCH_INFO(ctypes.Structure):
            _fields_ = [
                ("pointerInfo", POINTER_INFO),
                ("touchFlags", wintypes.UINT),
                ("touchMask", wintypes.UINT),
                ("rcContact", wintypes.RECT),
                ("rcContactRaw", wintypes.RECT),
                ("orientation", wintypes.UINT),
                ("pressure", wintypes.UINT),
            ]

        InitializeTouchInjection = _user32().InitializeTouchInjection
        InjectTouchInput = _user32().InjectTouchInput
        InitializeTouchInjection.argtypes = [wintypes.UINT, wintypes.DWORD]
        InjectTouchInput.argtypes = [wintypes.UINT, ctypes.POINTER(POINTER_TOUCH_INFO)]

        if not InitializeTouchInjection(2, 3):  # MAX_COUNT=2, TOUCH_FEEDBACK_NONE=3
            return False

        def make_touch(pid: int, x: int, y: int, flags: int) -> POINTER_TOUCH_INFO:
            info = POINTER_TOUCH_INFO()
            info.pointerInfo.pointerType = PT_TOUCH
            info.pointerInfo.pointerId = pid
            info.pointerInfo.pointerFlags = flags
            info.pointerInfo.hwndTarget = hwnd
            info.pointerInfo.ptPixelLocation = wintypes.POINT(x, y)
            info.pointerInfo.ptPixelLocationRaw = wintypes.POINT(x, y)
            info.touchFlags = 0
            info.touchMask = 0x0001 | 0x0002 | 0x0004  # CONTACTAREA|ORIENTATION|PRESSURE
            info.rcContact = wintypes.RECT(x - 2, y - 2, x + 2, y + 2)
            info.rcContactRaw = info.rcContact
            info.orientation = 90
            info.pressure = 320
            return info

        cx = left + vw // 2
        cy = top + int(vh * 0.48)
        span0 = int(min(vw, vh) * 0.22)
        span1 = int(min(vw, vh) * 0.08)

        for _ in range(max(1, steps)):
            # start apart
            contacts = (POINTER_TOUCH_INFO * 2)(
                make_touch(0, cx - span0, cy - span0 // 2, POINTER_FLAG_DOWN),
                make_touch(1, cx + span0, cy + span0 // 2, POINTER_FLAG_DOWN),
            )
            if not InjectTouchInput(2, contacts):
                return False
            time.sleep(0.03)
            for i in range(1, 9):
                t = i / 8.0
                s = int(span0 + (span1 - span0) * t)
                contacts = (POINTER_TOUCH_INFO * 2)(
                    make_touch(0, cx - s, cy - s // 2, POINTER_FLAG_UPDATE),
                    make_touch(1, cx + s, cy + s // 2, POINTER_FLAG_UPDATE),
                )
                if not InjectTouchInput(2, contacts):
                    return False
                time.sleep(0.018)
            contacts = (POINTER_TOUCH_INFO * 2)(
                make_touch(0, cx - span1, cy - span1 // 2, POINTER_FLAG_UP),
                make_touch(1, cx + span1, cy + span1 // 2, POINTER_FLAG_UP),
            )
            InjectTouchInput(2, contacts)
            time.sleep(0.2)
        return True
    except Exception:
        return False


def pinch_zoom_out_window(
    steps: int = 1,
    game_w: int = 1280,
    game_h: int = 720,
    prefer_title: str | None = None,
    game_rgb: np.ndarray | None = None,
    wheel_delta: int = -120,
) -> str:
    """Afasta a camera no BlueStacks: Ctrl + roda para baixo via SendInput.

    1 step = 1 notch (o zoom que voce validou). Cursor longe do botao do mapa.
    Sem Ctrl o BlueStacks so panela a tela.
    """
    hwnd, title = focus_window(prefer_title)
    left, top, vw, vh = find_game_viewport(hwnd, game_rgb, game_w, game_h)

    cx = left + int(vw * 0.50)
    cy = top + int(vh * 0.52)  # centro da cidade — longe de gemas/HUD
    force_foreground(hwnd)
    _user32().SetCursorPos(cx, cy)
    time.sleep(0.25)

    INPUT_MOUSE = 0
    INPUT_KEYBOARD = 1
    KEYEVENTF_KEYUP = 0x0002
    MOUSEEVENTF_WHEEL = 0x0800
    VK_CONTROL = 0x11
    clicks = max(0, int(steps))
    delta = int(wheel_delta) if int(wheel_delta) != 0 else -120

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class INPUT(ctypes.Structure):
        class _I(ctypes.Union):
            _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

        _anonymous_ = ("i",)
        _fields_ = [("type", wintypes.DWORD), ("i", _I)]

    def _send(*items: INPUT) -> None:
        arr = (INPUT * len(items))(*items)
        _user32().SendInput(len(items), ctypes.byref(arr), ctypes.sizeof(INPUT))

    def _key(vk: int, up: bool = False) -> INPUT:
        inp = INPUT()
        inp.type = INPUT_KEYBOARD
        inp.ki = KEYBDINPUT(vk, 0, KEYEVENTF_KEYUP if up else 0, 0, None)
        return inp

    def _wheel(delta: int = -120) -> INPUT:
        inp = INPUT()
        inp.type = INPUT_MOUSE
        inp.mi = MOUSEINPUT(
            0, 0, ctypes.c_int(delta).value & 0xFFFFFFFF, MOUSEEVENTF_WHEEL, 0, None
        )
        return inp

    if clicks <= 0:
        return f"win32 zoom skipped (steps=0) ({title})"

    _send(_key(VK_CONTROL))
    time.sleep(0.05)
    try:
        for _ in range(clicks):
            _send(_wheel(delta))
            time.sleep(0.12)
    finally:
        _send(_key(VK_CONTROL, up=True))

    time.sleep(0.35)
    _VIEWPORT_CACHE.pop(str(hwnd), None)
    return f"win32 Ctrl+wheel zoom out x{clicks} delta={delta} cursor=({cx},{cy}) ({title})"


def resize_window_to_game_size(
    prefer_title: str | None,
    game_w: int = 1280,
    game_h: int = 720,
    *,
    tol: int = 4,
) -> str:
    """Redimensiona a janela do LDPlayer para o RenderWindow ficar game_w×game_h (1:1 com ADB)."""
    ensure_dpi_awareness()
    hwnd, title = focus_window(prefer_title)
    _VIEWPORT_CACHE.pop(str(hwnd), None)

    win = wintypes.RECT()
    if not _user32().GetWindowRect(hwnd, ctypes.byref(win)):
        raise RuntimeError("GetWindowRect falhou")

    hd = find_hd_player_rect(hwnd)
    if hd is None:
        # Sem superfície: ajusta o client para o tamanho do jogo + chrome típico
        client = get_client_rect_screen(hwnd)
        pad_l = client.left - win.left
        pad_t = client.top - win.top
        pad_r = win.right - client.right
        pad_b = win.bottom - client.bottom
        # sidebar LDPlayer ~40–70px; barra topo cliente ~30–50px
        extra_r = 56
        extra_t = 36
        new_w = int(game_w + extra_r + pad_l + pad_r)
        new_h = int(game_h + extra_t + pad_t + pad_b)
        vw = vh = 0
        origin = (0, 0)
    else:
        left, top, vw, vh = hd
        pad_l = left - win.left
        pad_t = top - win.top
        pad_r = win.right - (left + vw)
        pad_b = win.bottom - (top + vh)
        new_w = int(game_w + pad_l + pad_r)
        new_h = int(game_h + pad_t + pad_b)
        origin = (left, top)

    if vw == game_w and vh == game_h:
        return f"janela já 1:1 ({vw}x{vh}) ({title})"

    SWP_NOZORDER = 0x0004
    SWP_NOMOVE = 0x0002
    # Mantém posição; só muda tamanho
    ok = _user32().SetWindowPos(
        hwnd,
        0,
        0,
        0,
        new_w,
        new_h,
        SWP_NOZORDER | SWP_NOMOVE,
    )
    time.sleep(0.35)
    _VIEWPORT_CACHE.pop(str(hwnd), None)

    hd2 = find_hd_player_rect(hwnd)
    if hd2 is not None:
        _l, _t, vw2, vh2 = hd2
        # Se ainda não bateu, tenta correção fina
        if abs(vw2 - game_w) > tol or abs(vh2 - game_h) > tol:
            win2 = wintypes.RECT()
            _user32().GetWindowRect(hwnd, ctypes.byref(win2))
            dw = game_w - vw2
            dh = game_h - vh2
            _user32().SetWindowPos(
                hwnd,
                0,
                0,
                0,
                int(win2.right - win2.left + dw),
                int(win2.bottom - win2.top + dh),
                SWP_NOZORDER | SWP_NOMOVE,
            )
            time.sleep(0.25)
            _VIEWPORT_CACHE.pop(str(hwnd), None)
            hd2 = find_hd_player_rect(hwnd)

    if hd2 is not None:
        _l, _t, vw2, vh2 = hd2
        status = "OK" if abs(vw2 - game_w) <= tol and abs(vh2 - game_h) <= tol else "parcial"
        return (
            f"resize {status}: RenderWindow {vw}x{vh} -> {vw2}x{vh2} "
            f"(alvo {game_w}x{game_h}, janela {new_w}x{new_h}) ({title})"
        )
    return f"resize aplicado ({new_w}x{new_h}), RenderWindow não medido ({title}) [ok={bool(ok)}]"
