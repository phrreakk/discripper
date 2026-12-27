import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import disc_menu  # noqa: E402
from tests.menu_files import BDJ, HDMV, index_bdmv, jar, language_class, playlist_table, write_disc  # noqa: E402

# As Toy Story's menu has them: the language class names many languages, and the
# table tags three playlists as "feature".
LANGUAGE_CLASS = language_class("az", {"a": "English", "b": "French", "c": "Spanish",
                                       "X": "Latin Spanish", "aa": "Canadian French"})
TABLE = playlist_table("aw", [(150, "a"), (337, "aa"), (338, "X")], "az")
TOY_STORY = {"00150.mpls": "English", "00337.mpls": "Canadian French",
             "00338.mpls": "Latin Spanish"}


class FeatureLanguagesTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def languages(self, index=None, jars=None):
        return disc_menu.feature_languages(write_disc(self.folder / "disc", index, jars))

    def test_each_copy_of_the_movie_gets_the_language_the_menu_tags_it_with(self):
        got = self.languages(jars={"00000.jar": jar({"az.class": LANGUAGE_CLASS, "aw.class": TABLE})})

        self.assertEqual(got, TOY_STORY)

    def test_the_language_class_and_the_table_can_be_in_different_jars(self):
        got = self.languages(jars={"00000.jar": jar({"aw.class": TABLE}),
                                   "00001.jar": jar({"az.class": LANGUAGE_CLASS})})

        self.assertEqual(got, TOY_STORY)

    def test_playlists_tagged_as_something_other_than_feature_are_left_out(self):
        menu = playlist_table("aw", [(207, "a")], "az", tag="topMenu")

        got = self.languages(jars={"00000.jar": jar({"az.class": LANGUAGE_CLASS, "aw.class": menu})})

        self.assertEqual(got, {})

    def test_a_class_naming_too_few_languages_is_not_taken_for_the_language_class(self):
        two = language_class("az", {"a": "English", "aa": "Canadian French"})

        got = self.languages(jars={"00000.jar": jar({"az.class": two, "aw.class": TABLE})})

        self.assertEqual(got, {})

    def test_a_disc_whose_menus_are_not_java_is_not_read(self):
        index = index_bdmv(first_play=HDMV, top_menu=HDMV, titles=(HDMV, HDMV))

        got = self.languages(index, {"00000.jar": jar({"az.class": LANGUAGE_CLASS, "aw.class": TABLE})})

        self.assertEqual(got, {})

    def test_a_java_title_is_enough_to_read_the_menu(self):
        index = index_bdmv(first_play=HDMV, top_menu=HDMV, titles=(HDMV, BDJ))

        got = self.languages(index, {"00000.jar": jar({"az.class": LANGUAGE_CLASS, "aw.class": TABLE})})

        self.assertEqual(got, TOY_STORY)

    def test_a_broken_jar_or_class_is_skipped(self):
        got = self.languages(jars={
            "00000.jar": b"not a zip",
            "00001.jar": jar({"broken.class": b"\xca\xfe\xba\xbe\x00", "az.class": LANGUAGE_CLASS,
                              "aw.class": TABLE}),
        })

        self.assertEqual(got, TOY_STORY)

    def test_no_index_means_no_languages(self):
        (self.folder / "BDMV").mkdir()

        self.assertEqual(disc_menu.feature_languages(self.folder), {})


class LanguageCodeTest(unittest.TestCase):
    def test_codes_names_and_old_codes_all_become_iso_639_2(self):
        self.assertEqual(disc_menu.language_code("eng"), "eng")
        self.assertEqual(disc_menu.language_code("FRA"), "fra")
        self.assertEqual(disc_menu.language_code("fre"), "fra")
        self.assertEqual(disc_menu.language_code("french"), "fra")
        self.assertEqual(disc_menu.language_code("Latin Spanish"), "spa")
        self.assertEqual(disc_menu.language_code("Canadian French"), "fra")

    def test_an_unknown_language_has_no_code(self):
        self.assertIsNone(disc_menu.language_code("Klingon"))
        self.assertIsNone(disc_menu.language_code(""))


class FindDiscRootTest(unittest.TestCase):
    def test_the_mount_named_after_the_disc_label_is_preferred(self):
        roots = [Path("/run/media/me/OTHER"), Path("/run/media/me/TOY_STORY")]
        with mock.patch.object(disc_menu, "_mounted_roots", return_value=roots):
            self.assertEqual(disc_menu.find_disc_root("TOY_STORY", mount=False), roots[1])

    def test_without_a_matching_label_the_first_mount_is_used(self):
        roots = [Path("/run/media/me/OTHER")]
        with mock.patch.object(disc_menu, "_mounted_roots", return_value=roots):
            self.assertEqual(disc_menu.find_disc_root(None, mount=False), roots[0])

    def test_no_mounted_disc_gives_none(self):
        with mock.patch.object(disc_menu, "_mounted_roots", return_value=[]):
            self.assertIsNone(disc_menu.find_disc_root("TOY_STORY", mount=False))


if __name__ == "__main__":
    unittest.main()
