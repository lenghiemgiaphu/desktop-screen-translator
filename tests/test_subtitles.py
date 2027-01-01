"""Film subtitles: what is taken out of a moving picture, when it is read, and the X10 simulation."""
import unittest

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from core import subtitles, watch
from experiments import x10_subtitles as x10

FONT = ImageFont.load_default(30)


def film(tick, text="", size=(640, 90), level=(40, 190), moving=True):
    """A scene of large soft waves, lighter than the ink limit in places, with an outlined text on it."""
    x, y = np.meshgrid(np.arange(size[0]), np.arange(size[1]))
    wave = np.sin(x / 23 + (tick * 1.7 if moving else 0)) * np.cos(y / 17 - (tick * 1.1 if moving else 0))
    image = Image.fromarray((level[0] + (wave + 1) / 2 * (level[1] - level[0])).astype(np.uint8)).convert("RGB")
    if text:
        ImageDraw.Draw(image).text((size[0] // 2, size[1] // 2), text, font=FONT, anchor="mm", fill=(245, 245, 245), stroke_width=2,
                                   stroke_fill=(0, 0, 0))
    return image


def clean(text):
    image = Image.new("RGB", (640, 90), "white")
    ImageDraw.Draw(image).text((320, 45), text, font=FONT, anchor="mm", fill="black")
    return np.asarray(image.convert("L")) < 128


class Player:
    def __init__(self, **look):
        self.session, self.tick, self.look = subtitles.SubtitleSession(), 0, look

    def show(self, text, grabs, answer=None):
        """The pictures that were read. ``answer`` = what the recognition says, by default the text itself."""
        read = []
        for _ in range(grabs):
            picture = self.session.feed(film(self.tick, text, **self.look), self.tick * watch.POLL_S)
            self.tick += 1
            if picture is not None:
                read.append((picture, self.session.text_read([text if answer is None else answer])))
        return read


class SubtitleSessionTests(unittest.TestCase):
    def test_only_the_letters_are_left_and_they_are_read_once(self):
        for look in ({}, {"moving": False}, {"level": (150, 250)}):
            player = Player(**look)
            read = player.show("Bring it, I said.", 20)
            self.assertEqual([verdict for _p, verdict in read], [watch.NEW], look)
            ink, wanted = np.asarray(read[0][0].convert("L")) < 128, clean("Bring it, I said.")
            self.assertGreater((ink & wanted).sum() / (ink | wanted).sum(), 0.75, look)

    def test_letters_one_pixel_wide_are_kept(self):
        """The fault that the first run of X10 showed: "They will" was read as "They w"."""
        ink = np.zeros((40, 80), dtype=bool)
        for left, width in ((10, 6), (20, 1), (24, 1), (30, 6)):
            ink[10:26, left:left + width] = True
        edge = np.full(ink.shape, 20, dtype=np.uint8)
        self.assertTrue((subtitles.letters_only(ink, np.where(ink, 245, edge).astype(np.uint8)) == ink).all())

    def test_a_scene_without_subtitle_is_never_read(self):
        player = Player()
        self.assertEqual(player.show("", 20), [])
        self.assertEqual(player.session.empty_since, (subtitles.FUSE - 1) * watch.POLL_S)

    def test_the_next_subtitle_is_read_after_a_gap_and_without_one(self):
        player = Player()
        for text, gap in (("First line", 0), ("Second one", 3), ("First line", 0), ("Third", 0)):
            self.assertEqual([v for _p, v in player.show(text, 6)], [watch.NEW], text)
            self.assertEqual(player.show("", gap), [])

    def test_the_same_words_after_a_gap_are_new(self):
        player = Player()
        for _ in range(2):
            self.assertEqual([v for _p, v in player.show("Run!  Run!", 6)], [watch.NEW])
            player.show("", 5)

    def test_a_failure_is_repeated_later(self):
        player = Player()
        player.show("Hello", 4)
        player.session.failed(player.tick * watch.POLL_S)
        self.assertEqual(player.show("Hello", 20), [])
        player.tick += int(watch.RETRY_S / watch.POLL_S)
        self.assertEqual([v for _p, v in player.show("Hello", 4)], [watch.NEW])

    def test_unreadable_ink_is_blank_and_another_area_size_starts_again(self):
        player = Player()
        self.assertEqual([v for _p, v in player.show("Hello", 4, answer=" ")], [watch.BLANK])
        player.look = {"size": (700, 100)}
        self.assertEqual([v for _p, v in player.show("Hello", 4)], [watch.NEW])

    def test_a_high_area_is_made_smaller(self):
        self.assertEqual(subtitles.brightness(Image.new("RGB", (3000, 520))).shape, (260, 1500))


class PartsTests(unittest.TestCase):
    def test_components_join_diagonals_and_bridges(self):
        rows = ["#.#.#..", "#.#..#.", "###....", ".....##", "#......"]
        ink = np.array([[c == "#" for c in row] for row in rows])
        label, box = subtitles.components(ink)
        self.assertEqual(sorted(map(tuple, box.tolist())), [(0, 0, 3, 3, 7), (0, 4, 1, 5, 1), (4, 0, 6, 2, 2), (5, 3, 7, 4, 2)])
        self.assertTrue(((label > 0) == ink).all())

    def test_square_filters_match_the_definition(self):
        values = np.random.default_rng(3).integers(0, 255, (12, 17)).astype(np.uint8)
        padded = np.pad(values, 2, mode="edge")
        wanted = [[padded[y:y + 5, x:x + 5].min() for x in range(17)] for y in range(12)]
        self.assertEqual(subtitles._square(values, 5, np.minimum).tolist(), np.array(wanted).tolist())

    def test_spoken_joins_half_sentences_and_repairs_the_lone_bar(self):
        self.assertEqual(subtitles.spoken(["| can't do it", "before they arrive.", "", "Why?"]), ["I can't do it before they arrive.", "Why?"])
        self.assertEqual(subtitles.spoken(["a|b"]), ["a|b"])


class X10Tests(unittest.TestCase):
    def test_streams_are_reproducible_and_every_caption_is_visible_long_enough(self):
        for kind in x10.KINDS:
            one, two = x10.make_stream(kind, 1, 6), x10.make_stream(kind, 1, 6)
            self.assertEqual([f.tobytes() for f in one.frames], [f.tobytes() for f in two.frames])
            self.assertTrue(all(one.visible.count(i) >= 5 for i in range(len(one.captions))))
        self.assertFalse(set(x10.DEV_SEEDS) & set(x10.TEST_SEEDS))
        self.assertFalse(set(x10.DEV_SENTENCES) & set(x10.TEST_SENTENCES))

    def test_replay_counts_exact_readings_and_blocks_grabs_while_reading(self):
        stream = x10.make_stream("noise", 2, 8)
        row = x10.replay(stream, "subtitles", lambda _image: ["nothing of this kind"])
        self.assertEqual(row["read"], 0)
        self.assertLessEqual(row["readings"], len(stream.frames) / (1 + x10.BUSY))

    def test_every_kind_and_every_limit_decides_the_verdict(self):
        good = [{"kind": k, "read_ci95_lo": 0.8, "gain_ci95_lo": 0.2, "texts_per_caption": 1.5} for k in x10.KINDS]
        self.assertEqual(x10.h9_verdict(good), ("supported", []))
        for name, value in (("read_ci95_lo", 0.79), ("gain_ci95_lo", 0.19), ("texts_per_caption", 1.51)):
            rows = [dict(r) for r in good]
            rows[3][name] = value
            self.assertEqual(x10.h9_verdict(rows)[0], "not supported")
        self.assertEqual(x10.h9_verdict(good[:-1])[0], "not supported")


if __name__ == "__main__":
    unittest.main()
