"""
Main application event loop and coordinator for terMusic's full-terminal ASCII experience.
"""

from __future__ import annotations
import logging
import signal
import sys
import time
from typing import Any, Optional

from termusic.artwork.fetcher import ArtworkFetcher
from termusic.artwork.palette import AlbumPalette
from termusic.artwork.transition import TrackTransitionManager, decode_title
from termusic.audio.cava import CavaManager
from termusic.audio.pipewire import PipeWireResolver
from termusic.lyrics.fetcher import LyricsFetcher
from termusic.config import DEFAULT_CAVA_ENABLED, DEFAULT_FRAMERATE, DEFAULT_LYRICS_ENABLED
from termusic.macos.detector import MacOSPlayerDetector
from termusic.macos.player import MacOSController
from termusic.mpris.detector import PlayerDetector
from termusic.mpris.player import MPRISController, PlayerState
from termusic.platform import IS_MACOS, IS_WINDOWS
from termusic.ui.layout import ResponsiveLayoutEngine
from termusic.ui.spectrum import SpectrumVisualizer
from termusic.ui.terminal import TerminalManager
from termusic.ui.views import render_idle_view, render_player_view
from termusic.windows.detector import WindowsPlayerDetector
from termusic.windows.player import WindowsController

logger = logging.getLogger(__name__)


class TerMusicApp:
    """Coordinates player detection, audio stream resolution, CAVA capture, and TUI rendering."""

    def __init__(self, cava_enabled: Optional[bool] = None, lyrics_enabled: bool = DEFAULT_LYRICS_ENABLED):
        self.terminal = TerminalManager()
        if IS_MACOS:
            self.mpris_controller: Any = MacOSController()
            self.detector: Any = MacOSPlayerDetector(self.mpris_controller)
            self.pipewire: Any = None
        elif IS_WINDOWS:
            self.mpris_controller = WindowsController()
            self.detector = WindowsPlayerDetector(self.mpris_controller)
            self.pipewire = None
        else:
            self.mpris_controller = MPRISController()
            self.detector = PlayerDetector(self.mpris_controller)
            self.pipewire = PipeWireResolver()

        self.cava = CavaManager(bars=24, framerate=DEFAULT_FRAMERATE)
        self.artwork = ArtworkFetcher()
        self.lyrics = LyricsFetcher()
        self.visualizer = SpectrumVisualizer(num_bars=24, max_height=3)

        self._running = False
        if IS_MACOS or IS_WINDOWS:
            # CAVA is only used on Linux (PipeWire); macOS and Windows run clean Artwork + Lyrics mode
            self.cava_enabled = False
        elif cava_enabled is None:
            self.cava_enabled = DEFAULT_CAVA_ENABLED
        else:
            self.cava_enabled = cava_enabled
        self.lyrics_enabled = lyrics_enabled
        self.info_hud_enabled = False

        self._current_player: Optional[PlayerState] = None
        self._current_stream: Optional[Any] = None
        self._stream_diagnostic: Optional[str] = None
        self._last_mpris_poll = 0.0
        self._poll_interval = 0.5
        self._last_cava_retry = 0.0
        self._cava_retry_interval = 3.0

        # Palette smooth transition state
        self._current_palette: AlbumPalette = AlbumPalette.default_theme()
        self._target_palette: AlbumPalette = AlbumPalette.default_theme()

        self._cached_artwork_lines: list[str] = []
        self._last_art_url = ""
        self._last_art_dimensions = (0, 0)
        self._last_track_id: Optional[str] = None
        self.transition = TrackTransitionManager(reveal_duration=0.35, title_duration=0.22)

    def handle_input(self, key: str, current_bars: int) -> bool:
        """Process keyboard and mouse commands. Returns False to quit, True to continue."""
        if key in ("q", "esc", "ctrl_c"):
            return False

        if key == "l":
            self.lyrics_enabled = not self.lyrics_enabled
            if self.lyrics_enabled and self._current_player:
                m = self._current_player.metadata
                self.lyrics.request_lyrics(m.title, m.artist, m.album, m.length_sec)
            return True

        if key == "i":
            self.info_hud_enabled = not self.info_hud_enabled
            return True

        if key == "v":
            if IS_MACOS or IS_WINDOWS:
                return True
            # Toggle optional CAVA mode (Linux only)
            self.cava_enabled = not self.cava_enabled
            if self.cava_enabled:
                # Activate audio capture
                self.update_audio_stream(self._current_player, current_bars)
            else:
                # Stop CAVA and release audio capture resources immediately
                if self.cava.is_active():
                    self.cava.stop()
            return True

        if not self._current_player:
            return True

        bus = self._current_player.bus_name
        if key == "space":
            self.mpris_controller.play_pause(bus)
            if self._current_player.is_playing:
                self._current_player.status = "Paused"
            else:
                self._current_player.status = "Playing"
            self._current_player.last_status_change = time.time()

        elif key == "n":
            self.mpris_controller.next(bus)
            self._last_mpris_poll = 0.0

        elif key == "b":
            self.mpris_controller.previous(bus)
            self._last_mpris_poll = 0.0

        elif key == "right":
            if IS_MACOS or IS_WINDOWS:
                self.mpris_controller.seek(bus, +5.0, current_pos=self._current_player.estimated_position())
            else:
                self.mpris_controller.seek(bus, +5.0)

        elif key == "left":
            if IS_MACOS or IS_WINDOWS:
                self.mpris_controller.seek(bus, -5.0, current_pos=self._current_player.estimated_position())
            else:
                self.mpris_controller.seek(bus, -5.0)

        return True

    def _start_cava_for_stream(self, stream: Any, bars: int) -> bool:
        """Start CAVA using the PipeWire stream (Linux only)."""
        if IS_MACOS or IS_WINDOWS:
            return False
        ok = self.cava.start(
            source_serial=stream.object_serial,
            bars=bars,
            method="pipewire",
            source=stream.object_serial,
        )
        if not ok and self.cava.last_error:
            self._stream_diagnostic = self.cava.last_error
        return ok

    def update_audio_stream(self, player: Optional[PlayerState], bars: int):
        """Resolve PipeWire stream for the active player and start CAVA if enabled (Linux only)."""
        if IS_MACOS or IS_WINDOWS or self.pipewire is None or not player or not self.cava_enabled:
            if self.cava.is_active():
                self.cava.stop()
            return

        stream, diag = self.pipewire.resolve_stream_for_player(
            player_source=player.source_name,
            player_pid=player.pid,
            bus_name=player.bus_name,
        )

        self._current_stream = stream
        self._stream_diagnostic = diag
        self._last_cava_retry = time.time()

        if stream and self.cava_enabled:
            self._start_cava_for_stream(stream, bars)
        else:
            if self.cava.is_active():
                self.cava.stop()

    def run(self):
        """Main 30 FPS application event loop."""
        self._running = True
        self.terminal.enter_raw_mode()

        def _sig_handler(signum, frame):
            self._running = False

        try:
            signal.signal(signal.SIGINT, _sig_handler)
            signal.signal(signal.SIGTERM, _sig_handler)
        except Exception:
            pass

        frame_duration = 1.0 / float(DEFAULT_FRAMERATE)

        try:
            while self._running:
                loop_start = time.time()

                # 1. Get terminal size and responsive layout
                term_w, term_h = self.terminal.get_size()
                layout = ResponsiveLayoutEngine.calculate_layout(
                    term_w,
                    term_h,
                    cava_enabled=self.cava_enabled,
                    lyrics_enabled=self.lyrics_enabled,
                    info_enabled=self.info_hud_enabled,
                )
                self.visualizer.update_size(layout.spectrum_bars, layout.spectrum_h)

                # 2. Process keyboard input
                key = self.terminal.read_key()
                if key and not self.handle_input(key, layout.spectrum_bars):
                    break

                # 3. Poll MPRIS players periodically
                now = time.time()
                if (now - self._last_mpris_poll) >= self._poll_interval:
                    prev_bus = self._current_player.bus_name if self._current_player else None
                    self._current_player = self.detector.get_selected_player()
                    self._last_mpris_poll = now

                    # Update audio stream if player changed
                    new_bus = self._current_player.bus_name if self._current_player else None
                    if new_bus != prev_bus or (self._current_player and not self._current_stream):
                        if self.cava_enabled:
                            self.update_audio_stream(self._current_player, layout.spectrum_bars)
                elif (
                    self._current_player
                    and self.cava_enabled
                    and not self.cava.is_active()
                    and (now - self._last_cava_retry) >= self._cava_retry_interval
                ):
                    self.update_audio_stream(self._current_player, layout.spectrum_bars)

                # Update CAVA bar count on resize if active
                if self.cava.is_active() and self.cava.bars != layout.spectrum_bars:
                    if self._current_stream:
                        self._start_cava_for_stream(self._current_stream, layout.spectrum_bars)

                # 4. Audio frame read (only if CAVA is active)
                if self.cava_enabled and self.cava.is_active():
                    raw_frame = self.cava.read_latest_frame()
                    is_playing = self._current_player.is_playing if self._current_player else False
                    self.visualizer.update_frame(raw_frame, is_playing=is_playing)
                else:
                    self.visualizer.update_frame([0] * layout.spectrum_bars, is_playing=False)

                # 5. Artwork and Palette update
                if self._current_player:
                    # Detect track change
                    current_track_id = self._current_player.metadata.track_id or self._current_player.metadata.title
                    m = self._current_player.metadata
                    if current_track_id != self._last_track_id:
                        if self.lyrics_enabled and m.title and m.title != "No Track Playing":
                            self.lyrics.request_lyrics(m.title, m.artist, m.album, m.length_sec)
                        init_art_key = (
                            m.art_url
                            if (m.art_url and not self.artwork.has_failed(m.art_url))
                            else self.artwork.get_track_art_key(m.title, m.artist, m.album)
                        )
                        target_pal = self.artwork.get_palette(init_art_key)
                        self.transition.on_track_changed(
                            new_track_id=current_track_id,
                            current_artwork=self._cached_artwork_lines,
                            width=layout.art_w,
                            height=layout.art_h,
                            from_palette=self._current_palette,
                            to_palette=target_pal,
                        )
                        self._last_track_id = current_track_id
                    elif self.lyrics_enabled and m.title and m.title != "No Track Playing":
                        # Ensure lyrics are triggered if not yet loaded or pending
                        l_key = self.lyrics.get_track_key(m.title, m.artist)
                        if l_key not in self.lyrics._loaded_lyrics and l_key not in self.lyrics._pending_keys:
                            self.lyrics.request_lyrics(m.title, m.artist, m.album, m.length_sec)

                    raw_art_url = m.art_url
                    if raw_art_url and not self.artwork.has_failed(raw_art_url):
                        art_url = raw_art_url
                    else:
                        art_url = self.artwork.get_track_art_key(m.title, m.artist, m.album)
                    target_dims = (layout.art_w, layout.art_h)

                    # Update target palette from fetcher
                    target_pal = self.artwork.get_palette(art_url)
                    self._target_palette = target_pal
                    self._current_palette = self._current_palette.lerp(self._target_palette, 0.20)

                    # Check image availability
                    image_ready = self.artwork.has_image(art_url)
                    anim_phase = (time.time() - self.transition.switch_time) * 4.2

                    if image_ready:
                        if not self.transition.is_art_final:
                            # Image freshly arrived! Supply to morph transition engine
                            full_art = self.artwork.get_ascii_artwork(
                                art_url=art_url,
                                max_w=layout.art_w,
                                max_h=layout.art_h,
                                palette=self._current_palette,
                            )
                            self.transition.on_image_loaded(full_art, self._current_palette)

                            if self.transition.is_morphing():
                                morph_frame = self.transition.get_morph_frame(phase=anim_phase)
                                if morph_frame:
                                    self._cached_artwork_lines = morph_frame
                                else:
                                    self._cached_artwork_lines = full_art
                                    self.transition.mark_complete()
                                    self._last_art_url = art_url
                                    self._last_art_dimensions = target_dims
                            else:
                                self._cached_artwork_lines = full_art
                                self.transition.mark_complete()
                                self._last_art_url = art_url
                                self._last_art_dimensions = target_dims
                        else:
                            # Already final, regenerate on resize or URL change
                            if target_dims != self._last_art_dimensions or art_url != self._last_art_url:
                                self._cached_artwork_lines = self.artwork.get_ascii_artwork(
                                    art_url=art_url,
                                    max_w=layout.art_w,
                                    max_h=layout.art_h,
                                    palette=self._current_palette,
                                )
                                self._last_art_url = art_url
                                self._last_art_dimensions = target_dims
                    else:
                        # Image still downloading or not available
                        self.transition.is_art_final = False
                        if self.transition.is_morphing():
                            morph_frame = self.transition.get_morph_frame(phase=anim_phase)
                            if morph_frame:
                                self._cached_artwork_lines = morph_frame
                            else:
                                self._cached_artwork_lines = self.artwork.converter.create_fallback_artwork(
                                    width=layout.art_w,
                                    height=layout.art_h,
                                    palette=self._current_palette,
                                    phase=anim_phase,
                                )
                        else:
                            self._cached_artwork_lines = self.artwork.converter.create_fallback_artwork(
                                width=layout.art_w,
                                height=layout.art_h,
                                palette=self._current_palette,
                                phase=anim_phase,
                            )
                        if art_url:
                            self.artwork.request_artwork(art_url, title=m.title, artist=m.artist, album=m.album)

                    # Subtle cyber decode title reveal on track switch
                    disp_title = self._current_player.metadata.title
                    if self.transition.get_title_progress() < 1.0:
                        disp_title = decode_title(disp_title, self.transition.get_title_progress())

                    cur_pos = self._current_player.estimated_position()
                    active_lyrics = (
                        self.lyrics.get_active_lyrics(
                            self._current_player.metadata.title,
                            self._current_player.metadata.artist,
                            cur_pos,
                        )
                        if self.lyrics_enabled
                        else None
                    )

                    box_lines = render_player_view(
                        player=self._current_player,
                        spectrum=self.visualizer,
                        artwork_lines=self._cached_artwork_lines,
                        layout=layout,
                        palette=self._current_palette,
                        diagnostic_msg=self._stream_diagnostic,
                        display_title=disp_title,
                        stream=self._current_stream,
                        show_info_hud=self.info_hud_enabled,
                        active_lyrics=active_lyrics,
                    )
                else:
                    # Idle screen
                    self._current_palette = self._current_palette.lerp(AlbumPalette.default_theme(), 0.15)
                    box_lines = render_idle_view(
                        layout=layout,
                        palette=self._current_palette,
                        diagnostic_msg=self._stream_diagnostic,
                    )

                # 6. Render full-terminal frame
                # In full-terminal mode, box covers the full terminal screen
                full_frame = "\033[H" + "\n".join(box_lines[:term_h]) + "\033[0m"
                try:
                    sys.stdout.write(full_frame)
                    sys.stdout.flush()
                except Exception:
                    pass

                # 7. Sleep to throttle to 30 FPS
                elapsed = time.time() - loop_start
                sleep_time = max(0.002, frame_duration - elapsed)
                time.sleep(sleep_time)

        finally:
            self.shutdown()

    def shutdown(self):
        """Clean up all processes, resources, and terminal state."""
        self._running = False
        self.cava.stop()
        self.artwork.shutdown()
        self.lyrics.shutdown()
        self.terminal.restore()
