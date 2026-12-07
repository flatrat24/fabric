"""Tests for notification history, MPRIS multi-source selection/artwork, battery, and backlight parsing."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.services.audio import (
    AudioOutputsService,
    PactlAudioBackend,
    find_matching_audio_stream,
    normalize_audio_streams,
    parse_pactl_mute,
    parse_pactl_sink_inputs,
    parse_pactl_volume,
)
from src.services.battery import read_battery_from_sysfs
from src.services.feedback import pick_backlight_device, read_backlight_percentage
from src.services.mpd import MpdState, detect_mpd_event, find_local_mpd_artwork, parse_mpd_kv
from src.services.mpris import (
    MprisSourceSummary,
    MprisState,
    build_active_sources,
    choose_active_player,
    detect_mpris_event,
    extract_local_artwork_path,
    format_duration_us,
)
from src.services.notifications import NotificationRecord, NotificationService, format_relative_timestamp


class ProviderTests(unittest.TestCase):
    def test_notification_history_bounded_and_newest_first(self):
        svc = NotificationService.__new__(NotificationService)
        svc.history_limit = 3
        svc.mode = "monitor"
        svc._on_new = None
        svc._on_history_changed = None
        svc.history = []
        svc._next_local_id = 1
        svc._monitor_conn = None
        svc._filter_id = None
        svc._daemon = None
        svc._daemon_handler_id = None
        svc._daemon_removed_id = None
        svc._active_daemon_notifs = {}
        svc.owns_daemon = False
        svc.suppress_popups_when_external_daemon = True

        self.assertFalse(svc.should_popup())
        svc.owns_daemon = True
        self.assertTrue(svc.should_popup())

        for i in range(5):
            svc.push_record(
                NotificationRecord(
                    local_id=i + 1,
                    external_id=i + 1,
                    app_name="notify-send",
                    summary=f"S{i}",
                    body="",
                    urgency="normal",
                    timestamp=100.0 + i,
                )
            )
        self.assertEqual([r.summary for r in svc.history], ["S4", "S3", "S2"])
        svc.push_record(
            NotificationRecord(
                local_id=99,
                external_id=3,
                app_name="notify-send",
                summary="S2-updated",
                body="",
                urgency="normal",
                timestamp=200.0,
                replaces_id=3,
            )
        )
        self.assertEqual([r.summary for r in svc.history], ["S2-updated", "S4", "S3"])
        svc.dismiss(4)
        self.assertEqual([r.summary for r in svc.history], ["S2-updated", "S4"])
        restored = svc.restore_last()
        self.assertIsNotNone(restored)
        self.assertEqual(restored.summary, "S3")
        self.assertEqual([r.summary for r in svc.history], ["S3", "S2-updated", "S4"])
        self.assertIsNone(svc.restore_last())
        svc.clear_history()
        self.assertEqual(svc.history, [])

    def test_mpris_event_triggers_for_source_added_play_pause_and_skip(self):
        src_a = MprisSourceSummary(
            bus_name="org.mpris.MediaPlayer2.a",
            player_name="Spotify",
            playback_status="Playing",
            title="Track 1",
            artist="Artist 1",
            selected=True,
        )
        s1 = MprisState(
            has_player=True,
            bus_name=src_a.bus_name,
            player_name="Spotify",
            playback_status="Playing",
            title="Track 1",
            artist="Artist 1",
            track_id="t1",
            sources=(src_a,),
        )
        # 1. Source added
        emit, buses, sig = detect_mpris_event(state=s1, known_active_buses=set(), prev_signature=None)
        self.assertTrue(emit)

        # Unchanged state does not re-emit
        emit2, buses, sig = detect_mpris_event(state=s1, known_active_buses=buses, prev_signature=sig)
        self.assertFalse(emit2)

        # 2. Play/Pause toggle
        s2 = MprisState(
            has_player=True,
            bus_name=src_a.bus_name,
            player_name="Spotify",
            playback_status="Paused",
            title="Track 1",
            artist="Artist 1",
            track_id="t1",
            sources=(src_a,),
        )
        emit3, buses, sig = detect_mpris_event(state=s2, known_active_buses=buses, prev_signature=sig)
        self.assertTrue(emit3)

        # 3. Track skipped
        s3 = MprisState(
            has_player=True,
            bus_name=src_a.bus_name,
            player_name="Spotify",
            playback_status="Paused",
            title="Track 2",
            artist="Artist 1",
            track_id="t2",
            sources=(src_a,),
        )
        emit4, buses, sig = detect_mpris_event(state=s3, known_active_buses=buses, prev_signature=sig)
        self.assertTrue(emit4)

        # 4. Second source added even while first source stays selected
        src_b = MprisSourceSummary(
            bus_name="org.mpris.MediaPlayer2.b",
            player_name="Firefox",
            playback_status="Paused",
            title="Video",
            artist="",
            selected=False,
        )
        s4 = MprisState(
            has_player=True,
            bus_name=src_a.bus_name,
            player_name="Spotify",
            playback_status="Paused",
            title="Track 2",
            artist="Artist 1",
            track_id="t2",
            sources=(src_a, src_b),
        )
        emit5, _buses, _sig = detect_mpris_event(state=s4, known_active_buses=buses, prev_signature=sig)
        self.assertTrue(emit5)

    def test_mpd_event_triggers_for_activation_play_pause_skip_and_stop(self):
        playing = MpdState(
            active=True,
            playback_status="Playing",
            title="Track 1",
            artist="Artist 1",
            file_path="Artist/Album/01.flac",
        )
        emit, was_active, sig = detect_mpd_event(
            state=playing, was_active=False, prev_signature=None
        )
        self.assertTrue(emit)
        self.assertTrue(was_active)

        emit, was_active, sig = detect_mpd_event(
            state=playing, was_active=was_active, prev_signature=sig
        )
        self.assertFalse(emit)

        paused = MpdState(
            active=True,
            playback_status="Paused",
            title="Track 1",
            artist="Artist 1",
            file_path="Artist/Album/01.flac",
        )
        emit, was_active, sig = detect_mpd_event(
            state=paused, was_active=was_active, prev_signature=sig
        )
        self.assertTrue(emit)

        skipped = MpdState(
            active=True,
            playback_status="Paused",
            title="Track 2",
            artist="Artist 1",
            file_path="Artist/Album/02.flac",
        )
        emit, was_active, sig = detect_mpd_event(
            state=skipped, was_active=was_active, prev_signature=sig
        )
        self.assertTrue(emit)

        emit, was_active, sig = detect_mpd_event(
            state=MpdState(), was_active=was_active, prev_signature=sig
        )
        self.assertFalse(emit)
        self.assertFalse(was_active)
        self.assertIsNone(sig)

    def test_relative_timestamp(self):
        self.assertEqual(format_relative_timestamp(1000, now=1005), "just now")
        self.assertEqual(format_relative_timestamp(1000, now=1030), "30s ago")
        self.assertEqual(format_relative_timestamp(1000, now=1180), "3m ago")

    def test_mpris_multi_source_selection_and_local_artwork_only(self):
        players = {
            "org.mpris.MediaPlayer2.a": {
                "identity": "MPD",
                "status": "Paused",
                "updated_at": 200.0,
                "title": "Old",
                "artist": "Artist A",
            },
            "org.mpris.MediaPlayer2.b": {
                "identity": "Firefox",
                "status": "Playing",
                "updated_at": 100.0,
                "title": "Now",
                "artist": "Artist B",
            },
            "org.mpris.MediaPlayer2.c": {
                "identity": "StoppedApp",
                "status": "Stopped",
                "updated_at": 300.0,
                "title": "Done",
                "artist": "",
            },
        }
        # Automatic selection prefers Playing player.
        selected = choose_active_player(players)
        self.assertEqual(selected, "org.mpris.MediaPlayer2.b")

        # Manual preference keeps selected active source, even if Paused.
        self.assertEqual(
            choose_active_player(players, preferred_bus_name="org.mpris.MediaPlayer2.a"),
            "org.mpris.MediaPlayer2.a",
        )
        # Stopped preferred source falls back automatically.
        self.assertEqual(
            choose_active_player(players, preferred_bus_name="org.mpris.MediaPlayer2.c"),
            "org.mpris.MediaPlayer2.b",
        )

        # Active source list includes Playing & Paused, excludes Stopped.
        sources = build_active_sources(players, selected)
        self.assertEqual([s.bus_name for s in sources], [
            "org.mpris.MediaPlayer2.b",
            "org.mpris.MediaPlayer2.a",
        ])
        self.assertTrue(sources[0].selected)
        self.assertFalse(sources[1].selected)

        self.assertIsNone(extract_local_artwork_path("https://example.com/cover.jpg"))
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / "cover art.png"
            img.write_bytes(b"png")
            self.assertEqual(extract_local_artwork_path(f"file://{tmp}/cover%20art.png"), str(img))
        self.assertEqual(format_duration_us(125_000_000), "2:05")

    def test_normalize_audio_streams_lists_multiple_videos_and_filters_events(self):
        class FakeMixer:
            def __init__(self, *, event: bool = False, running: bool = True, index: int = 0):
                self._event = event
                self._running = running
                self._index = index

            def is_event_stream(self):
                return self._event

            def is_running(self):
                return self._running

            def get_index(self):
                return self._index

        class FakeStream:
            def __init__(
                self,
                stream_id: int,
                name: str,
                description: str,
                *,
                app_id: str = "",
                icon_name: str = "",
                volume: float = 100.0,
                muted: bool = False,
                event: bool = False,
                running: bool = True,
                index: int = 0,
            ):
                self.id = stream_id
                self.name = name
                self.description = description
                self.application_id = app_id
                self.icon_name = icon_name
                self.volume = volume
                self.muted = muted
                self.stream = FakeMixer(event=event, running=running, index=index)

        raw = [
            FakeStream(9, "Firefox", "Video B - YouTube", icon_name="applications-multimedia", volume=74.6, index=202),
            FakeStream(5, "Firefox", "Video A - YouTube", icon_name="applications-multimedia", volume=100.0, index=201),
            FakeStream(6, "Music Player Daemon", "Ye - Heartless", icon_name="mpd", muted=True, index=203),
            FakeStream(12, "Notification", "bell", event=True, index=204),
        ]
        streams = normalize_audio_streams(raw)
        self.assertEqual(len(streams), 3)
        self.assertEqual(
            [(s.stream_id, s.display_title, s.volume, s.muted) for s in streams],
            [
                (5, "Video A - YouTube", 100, False),
                (9, "Video B - YouTube", 75, False),
                (6, "Ye - Heartless", 100, True),
            ],
        )
        # Running serials from PipeWire override CvcMixerStream.is_running().
        pw_checked = normalize_audio_streams(raw, running_serials={202})
        self.assertEqual([(s.stream_id, s.is_running) for s in pw_checked], [(5, False), (9, True), (6, False)])
        self.assertEqual(streams[0].display_app, "Firefox")
        s_mpd = find_matching_audio_stream(streams, app_name="Music Player Daemon", title="Ye - Heartless", is_mpd=True)
        self.assertIsNotNone(s_mpd)
        self.assertEqual(s_mpd.stream_id, 6)
        s_ff = find_matching_audio_stream(
            streams,
            bus_name="org.mpris.MediaPlayer2.firefox",
            app_name="Firefox",
            title="Video B",
        )
        self.assertIsNotNone(s_ff)
        self.assertEqual(s_ff.stream_id, 9)

    def test_pactl_parsers_and_outputs_service(self):
        import json

        self.assertEqual(
            parse_pactl_volume("Volume: front-left: 26206 /  40% / -23.88 dB,   front-right: 39321 /  60% / -13.00 dB"),
            50,
        )
        self.assertFalse(parse_pactl_mute("Mute: no"))
        self.assertTrue(parse_pactl_mute("Mute: yes"))

        sample_json = json.dumps(
            [
                {
                    "index": 1704,
                    "corked": False,
                    "mute": False,
                    "volume": {
                        "front-left": {"value_percent": "65%"},
                        "front-right": {"value_percent": "65%"},
                    },
                    "properties": {
                        "media.class": "Stream/Output/Audio",
                        "application.name": "Firefox",
                        "media.name": "Clip - YouTube",
                        "application.process.binary": "firefox",
                        "object.serial": "1704",
                    },
                },
                {
                    "index": 74,
                    "corked": True,
                    "mute": True,
                    "volume": {"mono": {"value_percent": "80%"}},
                    "properties": {
                        "application.name": "Music Player Daemon",
                        "media.name": "Track",
                        "application.icon_name": "mpd",
                        "object.serial": "74",
                    },
                },
                {
                    "index": 99,
                    "corked": False,
                    "mute": False,
                    "properties": {"media.role": "event", "application.name": "Bell"},
                },
            ]
        )
        parsed = parse_pactl_sink_inputs(sample_json)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(
            [(s.stream_id, s.name, s.description, s.volume, s.muted, s.is_running) for s in parsed],
            [
                (1704, "Firefox", "Clip - YouTube", 65, False, True),
                (74, "Music Player Daemon", "Track", 80, True, False),
            ],
        )

        # Verify AudioOutputsService delegates mute/volume via PactlAudioBackend
        calls: list[list[str]] = []
        backend = PactlAudioBackend(start_stream=False)
        backend._pactl = "/usr/bin/pactl"

        def fake_run(args: list[str], *, timeout: float = 0.5):
            calls.append(args)
            if args == ["-f", "json", "list", "sink-inputs"]:
                return sample_json
            if args == ["get-sink-volume", "@DEFAULT_SINK@"]:
                return "Volume: front-left: 32768 /  50% / 0 dB"
            if args == ["get-sink-mute", "@DEFAULT_SINK@"]:
                return "Mute: no"
            return ""

        backend._run_pactl = fake_run  # type: ignore[method-assign]
        self.assertEqual(backend.get_speaker_state(), (50, False))
        svc = AudioOutputsService(audio=backend)
        try:
            self.assertEqual(len(svc.get_all_streams()), 2)
            svc.toggle_mute(1704)
            svc.set_volume(1704, 42)
            self.assertIn(["set-sink-input-mute", "1704", "toggle"], calls)
            self.assertIn(["set-sink-input-volume", "1704", "42%"], calls)
        finally:
            svc.shutdown()
            backend.shutdown()

    def test_pactl_subscribe_reconnects_after_early_exit(self):
        import threading
        from unittest.mock import patch

        backend = PactlAudioBackend(start_stream=False)
        backend._pactl = "/usr/bin/pactl"
        attempts = 0
        speaker_events = threading.Event()
        backend.subscribe_speaker(lambda _p, _m: speaker_events.set())

        class FakeProc:
            def __init__(self, lines: list[str]):
                self.stdout = iter(lines)
                self._rc = 1 if not lines else None

            def poll(self):
                return self._rc

            def terminate(self):
                self._rc = 0

            def wait(self, timeout=None):
                return 0

        def fake_popen(*_args, **_kwargs):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                return FakeProc([])
            return FakeProc(["Event 'change' on sink #1\n"])

        backend._schedule_speaker_notify = lambda: speaker_events.set()  # type: ignore[method-assign]
        with patch("src.services.audio.subprocess.Popen", side_effect=fake_popen):
            backend._start_subscribe()
            self.assertTrue(speaker_events.wait(timeout=2.0))
            self.assertGreaterEqual(attempts, 2)
        backend.shutdown()

    def test_pactl_speaker_notify_never_wedges_when_idle_fires_before_return(self):
        from unittest.mock import patch

        backend = PactlAudioBackend(start_stream=False)
        backend._pactl = "/usr/bin/pactl"
        volumes = [(20, False), (22, False), (24, True)]
        received: list[tuple[int, bool]] = []
        backend.subscribe_speaker(lambda pct, muted: received.append((pct, muted)))
        backend.get_speaker_state = lambda: volumes.pop(0)  # type: ignore[method-assign]

        def immediate_idle_add(fn, *args):
            fn(*args)
            return 999

        with patch("src.services.audio.GLib.idle_add", side_effect=immediate_idle_add):
            backend._schedule_speaker_notify()
            backend._schedule_speaker_notify()
            backend._schedule_speaker_notify()

        self.assertEqual(received, [(20, False), (22, False), (24, True)])
        self.assertIsNone(backend._speaker_idle_id)
        self.assertFalse(backend._speaker_pending)
        backend.shutdown()

    def test_battery_sysfs_and_desktop_missing_battery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertFalse(read_battery_from_sysfs(root).present)

            bat = root / "BAT0"
            bat.mkdir()
            (bat / "uevent").write_text(
                "\n".join(
                    [
                        "POWER_SUPPLY_TYPE=Battery",
                        "POWER_SUPPLY_PRESENT=1",
                        "POWER_SUPPLY_STATUS=Discharging",
                        "POWER_SUPPLY_CHARGE_FULL=4000000",
                        "POWER_SUPPLY_CHARGE_NOW=720000",
                        "POWER_SUPPLY_CAPACITY=18",
                    ]
                ),
                encoding="utf-8",
            )
            info = read_battery_from_sysfs(root, warning_threshold=20, critical_threshold=20)
            self.assertTrue(info.present)
            self.assertEqual(info.percentage, 18)
            self.assertEqual(info.severity, "critical")

            # Device-scoped peripheral battery must not pollute system battery readings.
            mouse = root / "BAT_MOUSE"
            mouse.mkdir()
            (mouse / "uevent").write_text(
                "\n".join(
                    [
                        "POWER_SUPPLY_TYPE=Battery",
                        "POWER_SUPPLY_SCOPE=Device",
                        "POWER_SUPPLY_PRESENT=1",
                        "POWER_SUPPLY_CAPACITY=5",
                    ]
                ),
                encoding="utf-8",
            )
            info2 = read_battery_from_sysfs(root, warning_threshold=20, critical_threshold=10)
            self.assertEqual(info2.percentage, 18)

    def test_backlight_device_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fw = root / "acpi_video0"
            fw.mkdir()
            (fw / "brightness").write_text("10", encoding="utf-8")
            (fw / "max_brightness").write_text("100", encoding="utf-8")
            (fw / "type").write_text("firmware\n", encoding="utf-8")

            bl = root / "amdgpu_bl1"
            bl.mkdir()
            (bl / "brightness").write_text("50", encoding="utf-8")
            (bl / "max_brightness").write_text("200", encoding="utf-8")
            (bl / "type").write_text("raw\n", encoding="utf-8")
            picked = pick_backlight_device(root)
            self.assertEqual(picked, bl)
            self.assertEqual(read_backlight_percentage(bl), 25)

    def test_mpd_parsing_and_local_artwork(self):
        kv = parse_mpd_kv(["state: play", "elapsed: 12.5", "duration: 120.0", "Title: Song A"])
        self.assertEqual(kv["state"], "play")
        self.assertEqual(kv["title"], "Song A")
        with tempfile.TemporaryDirectory() as tmp:
            music_dir = Path(tmp)
            album_dir = music_dir / "Artist" / "Album"
            album_dir.mkdir(parents=True)
            cover = album_dir / "cover.png"
            cover.write_bytes(b"png")
            self.assertEqual(
                find_local_mpd_artwork("Artist/Album/01.flac", music_dir=music_dir),
                str(cover),
            )
            self.assertIsNone(find_local_mpd_artwork("http://stream.example/a.mp3", music_dir=music_dir))

    def test_display_recording_dir_naming_countdown_and_completion(self):
        import os
        from unittest.mock import patch
        from src.config import RecordingConfig
        from src.services.display import (
            DisplayService,
            format_recording_filename,
            resolve_recordings_dir,
        )
        from src.services.niri import NiriIntegration

        with tempfile.TemporaryDirectory() as tmp:
            dl_dir = Path(tmp) / "MyDownloads"
            dl_dir.mkdir()
            user_dirs_cfg = Path(tmp) / "cfg"
            user_dirs_cfg.mkdir()
            (user_dirs_cfg / "user-dirs.dirs").write_text(
                f'XDG_DOWNLOAD_DIR="{dl_dir}"\n', encoding="utf-8"
            )
            env_clean = {k: v for k, v in os.environ.items() if k != "XDG_DOWNLOAD_DIR"}
            env_clean["XDG_CONFIG_HOME"] = str(user_dirs_cfg)
            with patch.dict(os.environ, env_clean, clear=True):
                self.assertEqual(resolve_recordings_dir(None), dl_dir)
                self.assertEqual(resolve_recordings_dir(str(Path(tmp) / "Custom")), Path(tmp) / "Custom")

            env_xdg = dict(env_clean, XDG_DOWNLOAD_DIR=str(Path(tmp) / "EnvDL"))
            with patch.dict(os.environ, env_xdg, clear=True):
                self.assertEqual(resolve_recordings_dir(None), Path(tmp) / "EnvDL")

            fname = format_recording_filename("Recording from %Y-%m-%d %H-%M-%S", "ogv", now=1700000000)
            self.assertTrue(fname.startswith("Recording from "))
            self.assertTrue(fname.endswith(".ogv"))
            self.assertEqual(format_recording_filename("demo", ".mp4", now=1700000000), "demo.mp4")

            snaps = []
            finished = []
            rec_cfg = RecordingConfig(
                directory=str(dl_dir),
                filename_format="test-rec",
                extension="ogv",
                countdown_seconds=3,
                open_command="vlc",
            )
            niri = NiriIntegration()
            svc = DisplayService(
                niri,
                recording_config=rec_cfg,
                on_change=snaps.append,
                on_recording_finished=finished.append,
            )

            class FakeProc:
                def __init__(self):
                    self.rc = None

                def poll(self):
                    return self.rc

                def send_signal(self, _sig):
                    self.rc = 0

                def wait(self, timeout=None):
                    return 0

            with (
                patch.object(svc, "_recorder_bin", return_value="/usr/bin/wl-screenrec"),
                patch("src.services.display.GLib.timeout_add_seconds", return_value=99),
                patch("src.services.display.GLib.source_remove"),
                patch("src.services.display.subprocess.Popen", return_value=FakeProc()) as popen_mock,
            ):
                self.assertTrue(svc.toggle_recording(output_name="DP-1"))
                self.assertEqual(svc.snapshot().countdown_s, 3)
                self.assertEqual(svc.snapshot().recording_output, "DP-1")
                self.assertFalse(svc.snapshot().recording)
                # Tick 3 -> 2 -> 1 -> start!
                self.assertTrue(svc._on_countdown_tick())
                self.assertEqual(svc.snapshot().countdown_s, 2)
                self.assertTrue(svc._on_countdown_tick())
                self.assertEqual(svc.snapshot().countdown_s, 1)
                self.assertFalse(svc._on_countdown_tick())
                self.assertEqual(svc.snapshot().countdown_s, 0)
                self.assertTrue(svc.snapshot().recording)
                self.assertEqual(svc.snapshot().recording_output, "DP-1")
                cmd = popen_mock.call_args[0][0]
                self.assertIn(str(dl_dir / "test-rec.ogv"), cmd)
                self.assertIn("-o", cmd)

                # Stop recording -> finished_recording_path & output & callback fired
                rec_file = dl_dir / "test-rec.ogv"
                rec_file.write_bytes(b"ogv-bytes")
                svc.stop_recording(notify=True)
                snap_done = svc.snapshot()
                self.assertFalse(snap_done.recording)
                self.assertEqual(snap_done.finished_recording_path, str(rec_file))
                self.assertEqual(snap_done.finished_recording_output, "DP-1")
                self.assertEqual(finished, [rec_file])

                # Opening recording invokes configured opener program
                svc.open_finished_recording()
                self.assertEqual(popen_mock.call_args[0][0], ["vlc", str(rec_file)])

                # Deleting finished recording removes file and clears finished state
                self.assertTrue(svc.delete_finished_recording())
                self.assertFalse(rec_file.exists())
                self.assertIsNone(svc.snapshot().finished_recording_path)
                self.assertIsNone(svc.snapshot().finished_recording_output)

                svc.dismiss_finished_recording()
                self.assertIsNone(svc.snapshot().finished_recording_path)


if __name__ == "__main__":
    unittest.main()
