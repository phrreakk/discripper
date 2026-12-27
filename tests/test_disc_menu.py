import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import disc_menu  # noqa: E402
from tests.menu_files import (BDJ, HDMV, index_bdmv, jar, language_class, playlist_records,  # noqa: E402
                              playlist_table, stream_records, write_disc)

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

    def languages(self, index=None, jars=None, playlists=(20, 754, 800, 801, 802)):
        return disc_menu.feature_languages(write_disc(self.folder / "disc", index, jars, playlists))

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

    def test_without_tag_words_the_playlist_records_give_the_languages(self):
        records = playlist_records("c", [(20, 2, "a"), (800, 1, "a"), (801, 1, "aa"), (802, 1, "X"),
                                         (754, 8, "aa")], "bo")
        streams = stream_records("d", [(1, "a"), (5, "aa"), (6, "X")], "bo")

        got = self.languages(jars={"00000.jar": jar({"bo.class": language_class("bo", {
            "a": "English", "aa": "Canadian French", "X": "Latin Spanish"}), "c.class": records,
            "d.class": streams})})

        self.assertEqual(got, {"00800.mpls": "English", "00801.mpls": "Canadian French",
                               "00802.mpls": "Latin Spanish", "00754.mpls": "Canadian French"})

    def test_a_record_number_that_is_not_one_of_the_discs_playlists_is_left_out(self):
        records = playlist_records("c", [(800, 1, "a"), (150, 1, "aa")], "az")

        got = self.languages(jars={"00000.jar": jar({"az.class": LANGUAGE_CLASS, "c.class": records})},
                             playlists=(800,))

        self.assertEqual(got, {"00800.mpls": "English"})

    def test_a_playlist_whose_records_disagree_on_its_language_is_left_out(self):
        records = playlist_records("c", [(800, 1, "a"), (800, 1, "aa"), (801, 1, "aa")], "az")

        got = self.languages(jars={"00000.jar": jar({"az.class": LANGUAGE_CLASS, "c.class": records})})

        self.assertEqual(got, {"00801.mpls": "Canadian French"})

    def test_tagged_features_win_over_untagged_records(self):
        records = playlist_records("c", [(700, 3, "a")], "az")

        got = self.languages(jars={"00000.jar": jar({"az.class": LANGUAGE_CLASS, "aw.class": TABLE,
                                                     "c.class": records})})

        self.assertEqual(got, TOY_STORY)

    def test_no_index_means_no_languages(self):
        (self.folder / "BDMV").mkdir()

        self.assertEqual(disc_menu.feature_languages(self.folder), {})


# Lines from Toy Story 3's BDMV/JAR/00001/Playlist.prp: its menu lists the
# copies in a text file instead of a Java class.
TOY_STORY_3 = b"""##Playlist Datas
Playlists = 57
Playlist.0 = DisneyIs 11 startup true 0 2 1
Playlist.1 = StayTuned_EN 60 startup true 0 2 1
Playlist.7 = FEATURE_ENG 800 feature true 0 0 0
Playlist.12 = Max51Still_ENG 300 maximizerStillCard true 0 2 1
Playlist.20 = FEATURE_FRC 801 feature true 52 0 0
Playlist.21 = FEATURE_LAS 802 feature true 49 0 0
Playlist.24 = EngWarning 57 warning true 0 2 1
SneakPeeks.52 = SP_TS4_A_FRC SP_TS4_B_FRC
"""


class MenuPropertiesTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def languages(self, files, index=None):
        return disc_menu.feature_languages(write_disc(self.folder / "disc", index, files))

    def test_each_copy_of_the_movie_gets_the_language_its_name_ends_in(self):
        got = self.languages({"00001/Playlist.prp": TOY_STORY_3})

        self.assertEqual(got, {"00800.mpls": "English", "00801.mpls": "Canadian French",
                               "00802.mpls": "Latin Spanish"})

    def test_an_iso_code_ending_names_its_language(self):
        got = self.languages({"00001/Playlist.prp": b"Playlist.3 = FEATURE_deu 803 feature true 7 0 0"})

        self.assertEqual(got, {"00803.mpls": "German"})

    def test_a_copy_whose_name_ends_in_no_known_language_is_left_out(self):
        got = self.languages({"00001/Playlist.prp": b"Playlist.7 = FEATURE 800 feature true 0 0 0\n"
                                                    b"Playlist.8 = FEATURE_XYZ 801 feature true 1 0 0"})

        self.assertEqual(got, {})

    def test_lines_that_are_not_playlists_or_are_cut_short_are_skipped(self):
        got = self.languages({"00001/Playlist.prp": b"# FEATURE_FRC 801 feature\nPlaylist.2 = broken\n"
                                                    b"Playlist.3 = FEATURE_ENG x feature\n" + TOY_STORY_3})

        self.assertEqual(len(got), 3)

    def test_a_disc_whose_menus_are_not_java_is_not_read(self):
        index = index_bdmv(first_play=HDMV, top_menu=HDMV, titles=(HDMV,))

        self.assertEqual(self.languages({"00001/Playlist.prp": TOY_STORY_3}, index), {})

    def test_the_java_table_and_the_menu_file_are_both_read(self):
        got = self.languages({"00000.jar": jar({"az.class": LANGUAGE_CLASS, "aw.class": TABLE}),
                              "00001/Playlist.prp": TOY_STORY_3})

        self.assertEqual(len(got), 6)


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
