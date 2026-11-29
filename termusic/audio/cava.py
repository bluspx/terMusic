"""
CAVA child process manager and raw output reader.
Supervises isolated CAVA instances targeting PipeWire (Linux) or CoreAudio/PortAudio (macOS).
"""

from __future__ import annotations

import atexit
import logging
import os
import re
import signal
import subprocess
import time
from pathlib import Path
from typing import List, Optional, Union

from termusic.config import CACHE_DIR, DEFAULT_FRAMERATE, PIPE_DIR
from termusic.platform import find_binary

logger = logging.getLogger(__name__)


class CavaManager:
    """Manages the CAVA visualization daemon and non-blocking FIFO reader."""

    def __init__(self, bars: int = 24, framerate: int = DEFAULT_FRAMERATE):
        self.bars = bars
        self.framerate = framerate
        self.current_source_serial: Optional[Union[int, str]] = None
        self.current_method: str = "pipewire"
        self.last_error: Optional[str] = None
        self._proc: Optional[subprocess.Popen] = None
        self._fifo_path: Optional[Path] = None
        self._config_path: Optional[Path] = None
        self._fifo_fd: Optional[int] = None
        self._last_frame: List[int] = [0] * bars
        self._is_running = False

        # Register cleanup on exit
        atexit.register(self.stop)

    def is_active(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(
        self,
        source_serial: Union[int, str],
        bars: Optional[int] = None,
        method: str = "pipewire",
        source: Optional[Union[int, str]] = None,
    ) -> bool:
        """Launch or reconfigure CAVA targeting the specified audio backend and source."""
        if bars is not None:
            self.bars = max(4, bars)

        effective_source = source if source is not None else source_serial

        # If already running with the exact same backend, source, and bar count, don't restart
        if (
            self.is_active()
            and self.current_method == method
            and self.current_source_serial == effective_source
            and len(self._last_frame) == self.bars
        ):
            return True

        cava_bin = find_binary("cava")
        if not cava_bin:
            self.last_error = "cava binary not found in PATH or Homebrew directories"
            logger.error(self.last_error)
            self.stop()
            return False

        self.stop()
        self.last_error = None
        self.current_method = method
        self.current_source_serial = effective_source
        self._last_frame = [0] * self.bars

        # Setup FIFO path with filesystem-safe token
        pid = os.getpid()
        safe_token = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(effective_source)).strip("_") or "default"
        self._fifo_path = PIPE_DIR / f"cava_{pid}_{method}_{safe_token}.fifo"
        if self._fifo_path.exists():
            try:
                self._fifo_path.unlink()
            except Exception:
                pass

        try:
            os.mkfifo(str(self._fifo_path))
        except Exception as e:
            self.last_error = f"Failed to create FIFO: {e}"
            logger.error("Failed to create FIFO %s: %s", self._fifo_path, e)
            return False

        # Generate isolated CAVA config
        self._config_path = CACHE_DIR / f"cava_{pid}_{method}_{safe_token}.conf"
        config_content = f"""
[general]
framerate = {self.framerate}
bars = {self.bars}
bar_width = 1
bar_spacing = 1
autosens = 1
sensitivity = 110
lower_cutoff_freq = 40
higher_cutoff_freq = 14000
sleep_timer = 0

[input]
method = {method}
source = {effective_source}

[output]
method = raw
raw_target = {self._fifo_path}
data_format = binary
bit_format = 8bit
channels = mono

[smoothing]
noise_reduction = 77
"""
        try:
            self._config_path.write_text(config_content)
        except Exception as e:
            self.last_error = f"Failed to write CAVA config: {e}"
            logger.error("Failed to write CAVA config: %s", e)
            return False

        # Launch CAVA process
        try:
            self._proc = subprocess.Popen(
                [cava_bin, "-p", str(self._config_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                preexec_fn=os.setsid,
            )
            time.sleep(0.10)  # Short pause for CAVA to open FIFO and connect

            # Fail fast if CAVA exited immediately (e.g. missing macOS audio permission or bad device)
            if self._proc.poll() is not None:
                stderr_out = ""
                if self._proc.stderr is not None:
                    try:
                        stderr_out = self._proc.stderr.read().decode("utf-8", errors="ignore").strip()
                    except Exception:
                        pass
                self.last_error = stderr_out or f"cava exited with code {self._proc.returncode}"
                logger.warning("CAVA exited during startup (%s): %s", method, self.last_error)
                self.stop()
                return False

            # Open FIFO for reading in non-blocking mode
            self._fifo_fd = os.open(str(self._fifo_path), os.O_RDONLY | os.O_NONBLOCK)
            self._is_running = True
            return True
        except Exception as e:
            self.last_error = str(e)
            logger.error("Failed to start CAVA: %s", e)
            self.stop()
            return False

    def read_latest_frame(self) -> List[int]:
        """
        Non-blocking read of the latest complete frame from CAVA.
        Drains buffered frames to avoid audio visual latency.
        Returns list of integer bar heights (0-255).
        """
        if not self._is_running or self._fifo_fd is None:
            return [0] * self.bars

        chunk_size = self.bars
        total_read = bytearray()

        # Read as much as available in non-blocking mode
        while True:
            try:
                data = os.read(self._fifo_fd, 4096)
                if not data:
                    break
                total_read.extend(data)
            except (BlockingIOError, InterruptedError):
                break
            except Exception as e:
                logger.debug("FIFO read exception: %s", e)
                break

        if len(total_read) >= chunk_size:
            # Pick the most recent complete frame of size chunk_size
            remainder = len(total_read) % chunk_size
            last_frame_start = len(total_read) - remainder - chunk_size
            raw_frame = total_read[last_frame_start : last_frame_start + chunk_size]
            self._last_frame = list(raw_frame)

        return list(self._last_frame)

    def stop(self):
        """Terminate CAVA child process and clean up FIFOs and temp files."""
        self._is_running = False

        if self._fifo_fd is not None:
            try:
                os.close(self._fifo_fd)
            except Exception:
                pass
            self._fifo_fd = None

        if self._proc is not None:
            try:
                # Terminate process group to prevent orphaned children
                os.killpg(os.getpgid(self._proc.pid), signal.SIGTERM)
                self._proc.wait(timeout=0.5)
            except Exception:
                try:
                    os.killpg(os.getpgid(self._proc.pid), signal.SIGKILL)
                except Exception:
                    pass
            self._proc = None

        if self._fifo_path and self._fifo_path.exists():
            try:
                self._fifo_path.unlink()
            except Exception:
                pass
            self._fifo_path = None

        if self._config_path and self._config_path.exists():
            try:
                self._config_path.unlink()
            except Exception:
                pass
            self._config_path = None

        self.current_source_serial = None
