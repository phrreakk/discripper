import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from library_layout import episode_code, folder_for, media_root, path_for  # noqa: E402
from media_lookup import Media  # noqa: E402

MOVIE = Media(kind="movie", tmdb_id=10191, name="How to Train Your Dragon", year="2010")
SHOW = Media(kind="tv", tmdb_id=1396, name="Breaking Bad", year="2008")


class MovieLayoutTest(unittest.TestCase):
    def test_movie_folder_carries_name_year_and_tmdb_id(self):
        self.assertEqual(str(folder_for(MOVIE)),
                         "How_to_Train_Your_Dragon (2010) [tmdbid-10191]")

    def test_each_format_gets_its_own_version_suffix(self):
        self.assertEqual(
            str(path_for(MOVIE, "4k")),
            "How_to_Train_Your_Dragon (2010) [tmdbid-10191]/"
            "How_to_Train_Your_Dragon (2010) [tmdbid-10191] - 2160p.mkv")
        self.assertEqual(
            str(path_for(MOVIE, "1080p")),
            "How_to_Train_Your_Dragon (2010) [tmdbid-10191]/"
            "How_to_Train_Your_Dragon (2010) [tmdbid-10191] - 1080p.mkv")

    def test_a_movie_has_no_season_or_episode(self):
        with self.assertRaises(ValueError):
            folder_for(MOVIE, season=1)
        with self.assertRaises(ValueError):
            path_for(MOVIE, "4k", episode=1)


class TvLayoutTest(unittest.TestCase):
    def test_season_folder_is_zero_padded_under_the_show_folder(self):
        self.assertEqual(str(folder_for(SHOW, season=2)),
                         "Breaking_Bad (2008) [tmdbid-1396]/Season 02")

    def test_specials_are_season_00(self):
        self.assertEqual(str(folder_for(SHOW, season=0)),
                         "Breaking_Bad (2008) [tmdbid-1396]/Season 00")

    def test_episode_file_is_named_by_season_and_episode(self):
        self.assertEqual(
            str(path_for(SHOW, "1080p", season=1, episode=3)),
            "Breaking_Bad (2008) [tmdbid-1396]/Season 01/Breaking_Bad S01E03 - 1080p.mkv")

    def test_4k_and_1080p_encodes_of_an_episode_do_not_collide(self):
        self.assertNotEqual(path_for(SHOW, "4k", season=1, episode=3),
                            path_for(SHOW, "1080p", season=1, episode=3))

    def test_episode_numbers_past_99_are_not_truncated(self):
        self.assertTrue(str(path_for(SHOW, "4k", season=1, episode=101)).endswith("S01E101 - 2160p.mkv"))

    def test_an_episode_code_is_the_zero_padded_season_and_episode(self):
        self.assertEqual(episode_code(0, 1), "S00E01")
        self.assertEqual(episode_code(1, 101), "S01E101")

    def test_tv_needs_season_and_episode(self):
        with self.assertRaises(ValueError):
            folder_for(SHOW)
        with self.assertRaises(ValueError):
            path_for(SHOW, "4k", season=1)


class WindowsNameTest(unittest.TestCase):
    def test_characters_windows_forbids_are_dropped_from_a_movie_name(self):
        wicked = Media(kind="movie", tmdb_id=967941, name="Wicked: For Good", year="2025")
        self.assertEqual(
            str(path_for(wicked, "1080p")),
            "Wicked_For_Good (2025) [tmdbid-967941]/Wicked_For_Good (2025) [tmdbid-967941] - 1080p.mkv")

    def test_characters_windows_forbids_are_dropped_from_an_episode_name(self):
        what_if = Media(kind="tv", tmdb_id=91363, name="What If...?", year="2021")
        self.assertEqual(
            str(path_for(what_if, "4k", season=1, episode=2)),
            "What_If... (2021) [tmdbid-91363]/Season 01/What_If... S01E02 - 2160p.mkv")

    def test_every_forbidden_character_is_dropped(self):
        odd = Media(kind="movie", tmdb_id=1, name='a<b>c"d|e*f?g\\h/i: j', year="2000")
        self.assertEqual(str(folder_for(odd)), "abcdefghi_j (2000) [tmdbid-1]")

    def test_a_forbidden_character_between_spaces_leaves_one_underscore(self):
        acdc = Media(kind="movie", tmdb_id=2, name="AC / DC", year="1991")
        self.assertEqual(str(folder_for(acdc)), "AC_DC (1991) [tmdbid-2]")


    def test_the_media_root_drops_trailing_dots_which_windows_would_strip(self):
        what_if = Media(kind="tv", tmdb_id=91363, name="What If...?", year="2021")
        self.assertEqual(str(media_root(what_if)), "What_If")

    def test_the_media_root_is_the_name(self):
        self.assertEqual(str(media_root(SHOW)), "Breaking_Bad")

    def test_a_name_with_nothing_left_falls_back_to_its_tmdb_id(self):
        question = Media(kind="movie", tmdb_id=73919, name="?", year="2011")
        self.assertEqual(str(media_root(question)), "tmdbid-73919")
        self.assertEqual(str(path_for(question, "1080p")),
                         "tmdbid-73919 (2011) [tmdbid-73919]/tmdbid-73919 (2011) [tmdbid-73919] - 1080p.mkv")

    def test_a_name_of_only_dots_falls_back_to_its_tmdb_id(self):
        dots = Media(kind="movie", tmdb_id=5, name="...", year="2000")
        self.assertEqual(str(media_root(dots)), "tmdbid-5")

class FormatTest(unittest.TestCase):
    def test_all_is_not_a_single_format(self):
        with self.assertRaises(ValueError):
            path_for(MOVIE, "all")  # pyright: ignore[reportArgumentType]


if __name__ == "__main__":
    unittest.main()
