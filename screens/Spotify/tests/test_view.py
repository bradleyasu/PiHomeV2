"""Headless tests for the Spotify view model.

Run:  venv/bin/python -m unittest screens.Spotify.tests.test_view
"""

import unittest

from screens.Spotify import spview as sv


def track(name="Low Tide Radio", artist="Marlow & the Lanterns", tid="t1", dur=223000):
    return {"type": "track", "id": tid, "uri": "spotify:track:" + tid, "name": name,
            "duration_ms": dur, "artists": [{"name": artist}],
            "album": {"name": "Night Ferry", "images": [
                {"url": "https://i/640", "width": 640}, {"url": "https://i/300", "width": 300},
                {"url": "https://i/64", "width": 64}]}}


def player(playing=True, progress=92000, ctx=("playlist", "spotify:playlist:P1"), item=None):
    return {"is_playing": playing, "progress_ms": progress, "shuffle_state": True,
            "repeat_state": "off", "item": item or track(), "currently_playing_type": "track",
            "context": {"type": ctx[0], "uri": ctx[1]} if ctx else None,
            "device": {"id": "d1", "name": "Living Room", "type": "Speaker", "volume_percent": 55,
                       "supports_volume": True}}


class TestState(unittest.TestCase):
    def test_parse(self):
        st = sv.parse_state(player())
        self.assertTrue(st["playing"])
        self.assertEqual(st["item"]["title"], "Low Tide Radio")
        self.assertEqual(st["item"]["art_url"], "https://i/300")
        self.assertEqual(st["item"]["thumb_url"], "https://i/64")
        self.assertEqual(st["device"]["volume"], 55)
        self.assertEqual(st["context_type"], "playlist")
        self.assertIsNone(sv.parse_state(None))
        self.assertIsNone(sv.parse_state({"is_playing": False}))

    def test_episode(self):
        ep = {"type": "episode", "id": "e", "uri": "spotify:episode:e", "name": "Ep 12",
              "duration_ms": 60000, "images": [{"url": "u", "width": 300}],
              "show": {"name": "The Show", "publisher": "Pub"}}
        item = sv.parse_item(ep)
        self.assertEqual((item["artist"], item["album"], item["kind"]), ("The Show", "Pub", "episode"))

    def test_progress_moves_only_while_playing(self):
        st = sv.parse_state(player(progress=1000))
        self.assertEqual(sv.progress_at(st, 10.0, 12.5), 3500)
        st["playing"] = False
        self.assertEqual(sv.progress_at(st, 10.0, 12.5), 1000)
        st["playing"] = True
        self.assertEqual(sv.progress_at(st, 0.0, 10000.0), 223000)   # never past the end

    def test_context_line(self):
        st = sv.parse_state(player())
        self.assertEqual(sv.context_line(st, {"spotify:playlist:P1": "Sunday Slow"}),
                         "FROM YOUR PLAYLIST  -  SUNDAY SLOW")
        self.assertEqual(sv.context_line(st, {}), "FROM A PLAYLIST")
        st = sv.parse_state(player(ctx=None))
        self.assertEqual(sv.context_line(st, {}), "NOW PLAYING")

    def test_fmt(self):
        self.assertEqual(sv.fmt_ms(92000), "1:32")
        self.assertEqual(sv.fmt_ms(3729000), "1:02:09")
        self.assertEqual(sv.fmt_ms(None), "0:00")

    def test_fix_redirect(self):
        self.assertEqual(sv.fix_redirect("https://192.168.1.246:8989/spotify/callback"),
                         "https://192.168.1.246:8990/spotify/callback")
        for ok in ("https://192.168.1.246:8990/spotify/callback", "https://example.com/cb",
                   "http://127.0.0.1:8989/spotify/callback", "not a url"):
            self.assertEqual(sv.fix_redirect(ok), ok)

    def test_scopes(self):
        self.assertEqual(sv.scopes_missing(""), [])
        self.assertIn("user-library-modify", sv.scopes_missing(" ".join(sv.BASIC_SCOPES)))
        self.assertEqual(sv.scopes_missing(" ".join(sv.SCOPES)), [])


class TestLists(unittest.TestCase):
    def test_devices_active_first(self):
        d = sv.parse_devices({"devices": [
            {"id": "a", "name": "Kitchen", "type": "Speaker", "is_active": False, "volume_percent": 30},
            {"id": "b", "name": "Office", "type": "Computer", "is_active": True},
            {"name": "no id"}]})
        self.assertEqual([x["id"] for x in d], ["b", "a"])
        self.assertEqual((d[0]["icon"], d[0]["kind"]), ("computer", "Computer"))

    def test_playlists_old_and_new_total(self):
        p = sv.parse_playlists({"items": [
            {"uri": "spotify:playlist:1", "name": "A", "items": {"total": 1}, "images": []},
            {"uri": "spotify:playlist:2", "name": "B", "tracks": {"total": 38}},
            {"uri": "spotify:playlist:3", "name": "C"}]})
        self.assertEqual([x["sub"] for x in p], ["1 song", "38 songs", "Playlist"])

    def test_recent_one_tile_per_context(self):
        pl = {"type": "playlist", "uri": "spotify:playlist:P1"}
        data = {"items": [{"track": track(tid="a"), "context": pl},
                          {"track": track(tid="b"), "context": pl},
                          {"track": track(tid="c"), "context": {"type": "album", "uri": "spotify:album:X"}},
                          {"track": track(tid="d", name="Loose song"), "context": None}]}
        tiles = sv.parse_recent(data, {"spotify:playlist:P1": "Sunday Slow"})
        self.assertEqual([t["title"] for t in tiles], ["Sunday Slow", "Night Ferry", "Loose song"])
        self.assertEqual([t["context"] for t in tiles], [True, True, False])
        self.assertEqual(sv.playlist_ids(data), ["spotify:playlist:P1"])

    def test_queue(self):
        q = sv.parse_queue({"queue": [track(tid=str(i)) for i in range(30)] + [None]})
        self.assertEqual(len(q), 20)


class TestLastPlayed(unittest.TestCase):
    def test_when(self):
        from datetime import datetime, timezone
        now = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)
        self.assertEqual(sv.when_text("2026-12-14T08:05:00Z", now), "today, 8:05 AM")
        self.assertEqual(sv.when_text("2026-12-13T21:40:00.120Z", now), "last night, 9:40 PM")
        self.assertEqual(sv.when_text("2026-12-13T14:05:00Z", now), "yesterday, 2:05 PM")
        self.assertEqual(sv.when_text("2026-12-10T14:05:00Z", now), "Thu 2:05 PM")
        self.assertEqual(sv.when_text("2026-11-02T14:05:00Z", now), "Nov 2")
        self.assertEqual(sv.when_text("bad", now), "")

    def test_last_played(self):
        from datetime import datetime, timezone
        now = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)
        data = {"items": [{"track": None}, {"track": track(), "played_at": "2026-12-13T21:40:00Z",
                                            "context": {"type": "playlist", "uri": "spotify:playlist:P1"}}]}
        lp = sv.last_played(data, {"spotify:playlist:P1": "Sunday Slow"}, now)
        self.assertEqual((lp["item"]["title"], lp["context"], lp["when"]),
                         ("Low Tide Radio", "Sunday Slow", "last night, 9:40 PM"))
        self.assertIsNone(sv.last_played({"items": []}, {}, now))


class TestHome(unittest.TestCase):
    def test_chip(self):
        st = sv.parse_state(player())
        q = [sv.parse_item(track(name="Copper Sky", tid="n"))]
        c = sv.chip_payload(st, q, 92000)
        self.assertEqual((c["key"], c["caption"]), ("PLAYING", "Low Tide Radio"))
        self.assertAlmostEqual(c["percent"], 41.3, places=1)
        self.assertEqual([r["lead"]["text"] for r in c["rows"]], ["Now", "Next"])
        self.assertEqual([a["icon"] for a in c["actions"]], ["skip_previous", "pause", "skip_next"])
        st["playing"] = False
        self.assertEqual(sv.chip_payload(st, q, 0)["actions"][1]["icon"], "play_arrow")
        self.assertEqual(sv.chip_payload(None, [], 0)["caption"], "Nothing playing")

    def test_panel(self):
        st = sv.parse_state(player())
        q = [sv.parse_item(track(name=n, tid=n)) for n in ("Copper Sky", "Northbound", "Third")]
        p = sv.panel_payload(st, q, 92000, "cache/spotify_art/x.jpg")
        self.assertEqual(p["art"], "cache/spotify_art/x.jpg")
        self.assertEqual(p["badge"]["text"], "Living Room")
        self.assertEqual([r["lead"]["text"] for r in p["rows"]], ["Next", "Then"])
        self.assertAlmostEqual(p["progress"], 0.413, places=3)
        self.assertNotIn("hide", p)
        st["playing"] = False
        self.assertNotIn("hide", sv.panel_payload(st, q, 0, "", idle_s=60))
        self.assertTrue(sv.panel_payload(st, q, 0, "", idle_s=sv.IDLE_HIDE_S)["hide"])
        self.assertTrue(sv.panel_payload(None, [], 0, "")["hide"])
        self.assertNotIn("art", sv.panel_payload(sv.parse_state(player()), q, 0, ""))

    def test_samples_fit(self):
        for r in sv.SAMPLE_CHIP["rows"] + sv.SAMPLE_PANEL["rows"]:
            self.assertLessEqual(len(r["lead"]["text"]), 4)
        self.assertLessEqual(len(sv.SAMPLE_PANEL["badge"]["text"]), 12)


if __name__ == "__main__":
    unittest.main()
