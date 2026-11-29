"""
Unit tests for synchronized lyrics retrieval, LRC parsing, and real-time playback synchronization.
"""

from termusic.lyrics.fetcher import parse_lrc, clean_song_title, clean_artist_name, LyricsFetcher, LyricsData, LyricLine


def test_clean_song_title_and_artist():
    assert clean_song_title("Numb - Official Music Video") == "Numb"
    assert clean_song_title("In The End - 2020 Remaster") == "In The End"
    assert clean_song_title("Starboy (feat. Daft Punk)") == "Starboy"
    assert clean_song_title("Save Your Tears (Official Audio)") == "Save Your Tears"
    assert clean_song_title("Song Name (with Justin Bieber)") == "Song Name"
    assert clean_artist_name("The Weeknd feat. Daft Punk") == "The Weeknd"
    assert clean_artist_name("Billie Eilish, Khalid") == "Billie Eilish"
    assert clean_artist_name("Coldplay & BTS") == "Coldplay"
    assert clean_artist_name("Ed Sheeran with Justin Bieber") == "Ed Sheeran"


def test_get_active_lyrics_status_messages():
    fetcher = LyricsFetcher()
    title = "Song B"
    artist = "Artist B"
    key = fetcher.get_track_key(title, artist)

    # When pending
    fetcher._pending_keys.add(key)
    cur, nxt = fetcher.get_active_lyrics(title, artist, 5.0)
    assert "Loading" in cur
    assert nxt is None

    # When error / not found
    fetcher._pending_keys.remove(key)
    fetcher._loaded_lyrics[key] = LyricsData(track_key=key, title=title, artist=artist, is_loaded=True, error="Not found")
    cur, nxt = fetcher.get_active_lyrics(title, artist, 5.0)
    assert "No synchronized lyrics" in cur
    assert nxt is None


def test_parse_lrc_standard():
    lrc = """
    [ti:Test Title]
    [ar:Test Artist]
    [00:05.50]Line 1
    [00:10.00]Line 2
    [01:02.345]Line 3
    """
    lines = parse_lrc(lrc)
    assert len(lines) == 3
    assert lines[0].timestamp == 5.5
    assert lines[0].text == "Line 1"
    assert lines[1].timestamp == 10.0
    assert lines[1].text == "Line 2"
    assert lines[2].timestamp == 62.345
    assert lines[2].text == "Line 3"


def test_parse_lrc_empty_or_metadata():
    lrc = """
    [re:DesktopLyrics]
    [ve:2.0]
    [offset:0]
    """
    lines = parse_lrc(lrc)
    assert len(lines) == 0


def test_get_active_lyrics():
    fetcher = LyricsFetcher()
    title = "Song A"
    artist = "Artist A"
    key = fetcher.get_track_key(title, artist)

    synced = [
        LyricLine(timestamp=2.0, text="First verse begins"),
        LyricLine(timestamp=6.0, text="Second verse here"),
        LyricLine(timestamp=12.0, text="Chorus explodes"),
    ]
    fetcher._loaded_lyrics[key] = LyricsData(
        track_key=key,
        title=title,
        artist=artist,
        synced_lines=synced,
        is_loaded=True,
    )

    # Before first line
    cur, nxt = fetcher.get_active_lyrics(title, artist, 1.0)
    assert cur == "· · ·"
    assert nxt == "First verse begins"

    # During first line
    cur, nxt = fetcher.get_active_lyrics(title, artist, 4.0)
    assert cur == "First verse begins"
    assert nxt == "Second verse here"

    # During chorus (last line)
    cur, nxt = fetcher.get_active_lyrics(title, artist, 15.0)
    assert cur == "Chorus explodes"
    assert nxt is None


def test_lyrics_instrumental():
    fetcher = LyricsFetcher()
    title = "Instrumental Track"
    artist = "Composer"
    key = fetcher.get_track_key(title, artist)
    fetcher._loaded_lyrics[key] = LyricsData(
        track_key=key,
        title=title,
        artist=artist,
        is_instrumental=True,
        is_loaded=True,
    )
    cur, nxt = fetcher.get_active_lyrics(title, artist, 30.0)
    assert "Instrumental" in cur
    assert nxt is None
