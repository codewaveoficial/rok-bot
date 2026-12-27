from __future__ import annotations

import io
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from src.proc import hidden_kwargs


class AdbError(RuntimeError):
    pass


class AdbDevice:
    def __init__(
        self,
        adb_path: str,
        serial: str,
        timeout: int = 8,
        *,
        input_backend: str = "auto",
        window_title: str | None = None,
    ) -> None:
        self.adb_path = adb_path
        self.serial = serial
        self.timeout = timeout
        self.input_backend = input_backend  # auto | adb | win32
        self.window_title = window_title
        self._last_size: tuple[int, int] = (1280, 720)
        self._adb_input_ok: bool | None = None
        self._last_rgb: np.ndarray | None = None

    def _run(self, args: list[str], binary: bool = False) -> bytes | str:
        cmd = [self.adb_path, *args]
        try:
            completed = subprocess.run(
                cmd,
                capture_output=True,
                timeout=self.timeout,
                check=False,
                **hidden_kwargs(),
            )
        except FileNotFoundError as exc:
            raise AdbError(f"ADB não encontrado: {self.adb_path}") from exc
        except subprocess.TimeoutExpired as exc:
            raise AdbError(f"Timeout no ADB: {' '.join(args)}") from exc
        except OSError as exc:
            # Ex.: adb.exe corrompido, sem permissão ou arquivo que não é executável
            raise AdbError(f"Não foi possível executar o ADB: {exc}") from exc

        if completed.returncode != 0:
            err = completed.stderr.decode("utf-8", errors="ignore").strip()
            raise AdbError(err or f"Falha ADB: {' '.join(args)}")
        if binary:
            return completed.stdout
        return completed.stdout.decode("utf-8", errors="ignore")

    def connect(self) -> str:
        return str(self._run(["connect", self.serial])).strip()

    def is_online(self) -> bool:
        try:
            listing = str(self._run(["devices"]))
        except AdbError:
            return False
        return any(
            line.startswith(self.serial) and "\tdevice" in line
            for line in listing.splitlines()
        )

    def ensure_online(self) -> bool:
        """Garante ADB online; reconecta se o device sumiu."""
        if self.is_online():
            return True
        try:
            self.connect()
        except AdbError:
            return False
        return self.is_online()

    def screenshot(self) -> np.ndarray:
        if not self.ensure_online():
            raise AdbError(f"Device offline: {self.serial}")
        try:
            raw = self._run(["-s", self.serial, "exec-out", "screencap", "-p"], binary=True)
        except AdbError as exc:
            msg = str(exc).lower()
            if "not found" in msg or "offline" in msg or "closed" in msg:
                self.connect()
                raw = self._run(["-s", self.serial, "exec-out", "screencap", "-p"], binary=True)
            else:
                raise
        if not isinstance(raw, (bytes, bytearray)):
            raise AdbError("Screenshot inválido")
        data = bytes(raw)
        if not data.startswith(b"\x89PNG"):
            data = data.replace(b"\r\n", b"\n")
        try:
            image = Image.open(io.BytesIO(data)).convert("RGB")
        except Exception as exc:
            raise AdbError("Não foi possível decodificar o screenshot") from exc
        arr = np.array(image)
        h, w = arr.shape[:2]
        self._last_size = (w, h)
        self._last_rgb = arr
        return arr

    def save_screenshot(self, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        image = Image.fromarray(self.screenshot())
        image.save(dest)
        return dest

    def _tap_adb(self, x: int, y: int) -> None:
        self._run(["-s", self.serial, "shell", "input", "tap", str(int(x)), str(int(y))])

    def _tap_win32(self, x: int, y: int) -> str:
        from src.adb.win_input import tap_window

        w, h = self._last_size
        return tap_window(
            int(x),
            int(y),
            w,
            h,
            prefer_title=self.window_title,
            game_rgb=self._last_rgb,
        )

    def tap(self, x: int, y: int) -> str | None:
        backend = self.input_backend
        # ADB usa o mesmo sistema de coords do screenshot — prioridade no LDPlayer.
        if backend in {"adb", "auto", "win32"}:
            try:
                self._tap_adb(x, y)
                self._adb_input_ok = True
                if backend == "win32":
                    return f"adb tap {int(x)},{int(y)} (coords do screenshot)"
                return None
            except AdbError as exc:
                if backend == "adb":
                    raise
                msg = str(exc).lower()
                if backend == "win32" or "closed" in msg or "offline" in msg or "error:" in msg:
                    self._adb_input_ok = False
                    try:
                        self.connect()
                    except AdbError:
                        pass
                    return self._tap_win32(x, y)
                raise
        return self._tap_win32(x, y)

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 400) -> None:
        try:
            self._run(
                [
                    "-s",
                    self.serial,
                    "shell",
                    "input",
                    "swipe",
                    str(int(x1)),
                    str(int(y1)),
                    str(int(x2)),
                    str(int(y2)),
                    str(int(duration_ms)),
                ]
            )
        except AdbError:
            self.tap(x2, y2)

    def keyevent(self, keycode: int) -> None:
        try:
            self._run(["-s", self.serial, "shell", "input", "keyevent", str(keycode)])
        except AdbError:
            # NÃO usar ESC no BlueStacks/RoK — abre "Sair do jogo?"
            return

    def boot_completed(self) -> bool:
        """True quando o Android terminou de subir (sys.boot_completed=1)."""
        try:
            out = str(
                self._run(["-s", self.serial, "shell", "getprop", "sys.boot_completed"])
            )
        except AdbError:
            return False
        return out.strip() == "1"

    def wake_up(self) -> str:
        """Acorda a tela e tenta dispensar o bloqueio do Android.

        O LDPlayer pode subir com a tela bloqueada (frame preto no screencap).
        Sequência: WAKEUP -> MENU -> swipe up -> dismiss-keyguard.
        Não usa ESC (no RoK abre o diálogo de sair).
        """
        steps: list[str] = []
        for keycode, label in ((224, "WAKEUP"), (82, "MENU")):
            try:
                self._run(["-s", self.serial, "shell", "input", "keyevent", str(keycode)])
                steps.append(label)
            except AdbError as exc:
                steps.append(f"{label}: {exc}")
        try:
            self._run(
                [
                    "-s",
                    self.serial,
                    "shell",
                    "input",
                    "swipe",
                    "640",
                    "600",
                    "640",
                    "200",
                    "300",
                ]
            )
            steps.append("swipe up")
        except AdbError as exc:
            steps.append(f"swipe: {exc}")
        try:
            out = str(self._run(["-s", self.serial, "shell", "wm", "dismiss-keyguard"]))
            out = out.strip()
            steps.append("dismiss-keyguard" + (f" ({out[:60]})" if out else ""))
        except AdbError as exc:
            steps.append(f"dismiss-keyguard: {exc}")
        return "; ".join(steps)

    def back(self) -> None:
        # Preferir clique em X via clear_ui do contexto; aqui só tenta ADB back.
        self.keyevent(4)

    def press_escape(self, times: int = 1) -> None:
        # Desativado de propósito — ESC no RoK abre diálogo de sair.
        return

    def press_key(self, key: str, times: int = 1) -> str:
        """Atalho de teclado na janela do BlueStacks (ex.: B = busca)."""
        from src.adb.win_input import press_key

        return press_key(key, prefer_title=self.window_title, times=times)

    def zoom_out(self, steps: int = 1, wheel_delta: int = -120) -> str:
        """Afasta a camera no BlueStacks com Ctrl+roda do mouse."""
        from src.adb.win_input import pinch_zoom_out_window

        w, h = self._last_size
        return pinch_zoom_out_window(
            steps=max(0, int(steps)),
            game_w=w,
            game_h=h,
            prefer_title=self.window_title,
            game_rgb=self._last_rgb,
            wheel_delta=int(wheel_delta),
        )
