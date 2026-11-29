"""
Unit tests for track switch transitions: particle animations and cyber decode.
"""

import time
from termusic.artwork.palette import AlbumPalette
from termusic.artwork.morph import (
    parse_ansi_lines,
    unparse_grid,
    crush_grid_step,
    generate_deconstruction_frames,
    generate_construction_frames,
    generate_transform_frames,
    lerp_color,
    parse_rgb,
    ParticleMorphTransition,
)
from termusic.artwork.transition import TrackTransitionManager, apply_scanline_reveal, decode_title
from termusic.artwork.ascii_art import ASCIIArtworkConverter
from termusic.config import THEME
import random


def test_decode_title():
    text = "TEST TITLE"
    assert decode_title(text, 1.0) == "TEST TITLE"
    mid = decode_title(text, 0.5)
    assert len(mid) == len(text)
    assert mid.startswith("TEST")


def test_scanline_reveal():
    pal = AlbumPalette.default_theme()
    w, h = 20, 8
    old_art = ["O" * w] * h
    new_art = ["N" * w] * h

    res = apply_scanline_reveal(old_art, new_art, 0.5, w, h, pal)
    assert len(res) == h
    # At least top lines should be N and bottom lines should be O
    assert "N" in res[0]
    assert "O" in res[-1]


def test_ansi_parse_and_unparse():
    lines = [
        f"{THEME.accent_cyan}HELLO{THEME.reset} {THEME.accent_violet}WORLD{THEME.reset}",
        f"{THEME.accent_icy}######{THEME.reset}",
    ]
    w, h = 20, 2
    grid = parse_ansi_lines(lines, w, h)
    assert len(grid) == 2
    assert len(grid[0]) == 20
    assert len(grid[1]) == 20

    # Unparse back into ANSI lines
    rebuilt = unparse_grid(grid)
    assert len(rebuilt) == 2
    assert "HELLO" in rebuilt[0]
    assert "WORLD" in rebuilt[0]
    assert "######" in rebuilt[1]


def test_ascii_morph_crush_step():
    w, h = 10, 5
    lines = [" " * w] * h
    # Place characters at left and right edges of middle row
    lines[2] = "A" + " " * (w - 2) + "B"

    grid = parse_ansi_lines(lines, w, h)
    rng = random.Random(42)
    next_grid = crush_grid_step(grid, w, h, THEME.accent_cyan, rng)

    assert next_grid is not None
    # Outer boundaries should be cleared
    assert next_grid[2][0][0] == " "
    assert next_grid[2][w - 1][0] == " "
    # Particles should have moved inward
    chars = [c for c, _ in next_grid[2] if c != " "]
    assert len(chars) == 2


def test_generate_deconstruction_and_construction():
    w, h = 16, 6
    lines = [f"{THEME.accent_cyan}{'#' * w}{THEME.reset}"] * h
    decon = generate_deconstruction_frames(lines, w, h, THEME.accent_cyan, target_count=6)
    assert len(decon) == 6
    # First frame is the original artwork
    assert "#" in decon[0][0]

    recon = generate_construction_frames(lines, w, h, THEME.accent_violet, target_count=6)
    assert len(recon) == 6
    # Final frame is the exact target artwork
    assert recon[-1] == lines


def test_particle_morph_transition_state_machine():
    pal1 = AlbumPalette.default_theme()
    pal2 = AlbumPalette.default_theme()
    w, h = 12, 6
    lines1 = ["X" * w] * h
    lines2 = ["Y" * w] * h

    morph = ParticleMorphTransition(fps=60)
    assert morph.is_active() is False

    # 1. Start morph deconstruction
    morph.start_morph(lines1, w, h, pal1, pal2)
    assert morph.is_active() is True
    assert morph.state == "COLLAPSING"

    frame = morph.get_current_frame()
    assert frame is not None
    assert len(frame) == h

    # 2. Supply target artwork
    morph.supply_target_artwork(lines2, pal2)
    assert morph.is_active() is True

    # Calling supply_target_artwork repeatedly with the same lines should be idempotent
    morph.supply_target_artwork(lines2, pal2)

    # 3. Fast-forward through all frames
    morph._current_frame_idx = len(morph._frames)
    final_frame = morph.get_current_frame()
    assert final_frame == lines2
    assert morph.is_active() is False


def test_particle_morph_holding_vortex():
    pal1 = AlbumPalette.default_theme()
    pal2 = AlbumPalette.default_theme()
    w, h = 14, 6
    lines1 = ["A" * w] * h

    morph = ParticleMorphTransition(fps=60)
    morph.start_morph(lines1, w, h, pal1, pal2)

    # Fast forward collapse without supplying target artwork
    morph._current_frame_idx = len(morph._frames)
    vortex_frame = morph.get_current_frame(phase=1.0)

    assert morph.state == "HOLDING"
    assert vortex_frame is not None
    assert len(vortex_frame) == h


def test_transition_manager_lifecycle():
    tm = TrackTransitionManager(fps=60, title_duration=0.1)
    pal = AlbumPalette.default_theme()
    w, h = 16, 6
    art1 = ["1" * w] * h
    art2 = ["2" * w] * h

    tm.on_track_changed("track_1", art1, width=w, height=h, from_palette=pal, to_palette=pal)

    assert tm.current_track_id == "track_1"
    assert tm.is_art_final is False
    assert tm.is_morphing() is True

    # Image arrives
    tm.on_image_loaded(art2, pal)
    assert tm.is_morphing() is True

    # Step through frames
    frame = tm.get_morph_frame(0.0)
    assert frame is not None
    assert len(frame) == h

    # Mark complete
    tm.mark_complete()
    assert tm.is_art_final is True
    assert tm.is_morphing() is False


def test_animated_fallback_artwork_sheen():
    converter = ASCIIArtworkConverter()
    pal = AlbumPalette.default_theme()

    art1 = converter.create_fallback_artwork(24, 12, pal, phase=0.0)
    art2 = converter.create_fallback_artwork(24, 12, pal, phase=1.57)

    assert len(art1) == 12
    assert len(art2) == 12
    assert art1 != art2


def test_lerp_color_truecolor():
    c1 = "\033[38;2;100;100;100m"
    c2 = "\033[38;2;200;200;200m"
    mid = lerp_color(c1, c2, 0.5)
    rgb = parse_rgb(mid)
    assert rgb == (150, 150, 150)
    assert parse_rgb(lerp_color(c1, c2, 0.0)) == (100, 100, 100)
    assert parse_rgb(lerp_color(c1, c2, 1.0)) == (200, 200, 200)


def test_generate_transform_frames_three_stages():
    pal1 = AlbumPalette.default_theme()
    pal2 = AlbumPalette.default_theme()
    w, h = 30, 9
    lines1 = [f"{THEME.accent_cyan}{'A' * w}{THEME.reset}"] * h
    lines2 = [f"{THEME.accent_icy}{'B' * w}{THEME.reset}"] * h

    frames = generate_transform_frames(lines1, lines2, w, h, pal1, pal2, total_frames=24)
    assert len(frames) == 25  # 24 steps + 1 exact final frame

    # Stage 1: Initial frames hold old artwork, with new characters beginning to fall from top
    assert "A" in frames[0][h - 1]

    # Stage 2: Rearrangement across middle frames contains both A and B
    mid_frame_text = "".join(frames[12])
    assert "A" in mid_frame_text
    assert "B" in mid_frame_text

    # Stage 3: Discarded A characters drop down off the bottom
    # Final frame matches exact lines2
    assert frames[-1] == lines2
    assert "A" not in "".join(frames[-1])
    assert "B" in "".join(frames[-1])


def test_generate_transform_frames_empty_artwork():
    pal = AlbumPalette.default_theme()
    w, h = 20, 6
    empty_lines = [" " * w] * h
    target_lines = [f"{THEME.accent_cyan}{'#' * w}{THEME.reset}"] * h

    frames = generate_transform_frames(empty_lines, target_lines, w, h, pal, pal, total_frames=12)
    assert len(frames) == 13
    assert frames[-1] == target_lines
