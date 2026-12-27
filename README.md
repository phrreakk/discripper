# Discripper - Media backup utility

## Video Demo: <https://youtu.be/Ib3jZ7ScGq8>

## Description

Discripper is a frontend python script that helps to backup your media disks and helps to import those files to the Jellyfin media player/library.

The open-source applications are:

* makemkv/makemkvcon - this application decrypts your media into a usable format
* handbrake - this application transcodes the large backup to a more manageable media file for storage on a NAS device.

Inspiration for this application comes from another open-source software called Automatic Ripping Machine (ARM).  ARM is a web-based application that performs a similar task.  There were numerous times I couldn't get ARM to match the media in the disc drive.

With Discripper, I implemented a "search" function by title (or partial title) and/or year using the The Movie DB (TMDB) API.  I pass those results to a python library called PrettyTable and that presents a nice table to the user.  If you do not select a TMDB id from that list, the software will continue prompting you until you select a valid title.

Additionally, you may pass in TMDB id for the media and discripper will perform a "detail" request and return the title/year and other values, bypassing the search functionality and PrettyTable.

After receiving the media data, we process the titles on the disc.  This can be hard depending on the disc.  Discripper presents all the titles and you select which to backup.  Once that title is selected, it becomes a waiting game.  If it is a 4k movie, it can be upwards of three hours to complete.  After processing is done, discripper presents folder/file locations for the output media files.

Discipper automatically adds the TMDB id to the output folder as stipulated by the Jellyfin community documentation.  This allows the Jellyfin server to download the correct media (data, cover art) for that title.

We do not want to repear outselves so I do an os file check to see if the media files already exist.  If they do, then we do not process the media an additional time.

## Requirements

* A free TMDB user account and READ API key
    * I'm not going to spend hundreds of dollars using IMDB API.
* makemkvcon and HandBrakeCLI on your `PATH` (on Windows, see [Windows](#windows))
* [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs Python and the dependencies below
    * python requests
        * To make requests to TMDB API
    * python dotenv
        * To make values not hardcoded into the code base
    * python prettytable
        * To save time formatting the output from the TMDB API results

## Setup

```
uv sync                                   # create .venv with Python and dependencies
echo 'TMDB_API_KEY=<your read token>' > .env
uv run discripper.py -t "Pacific Rim" ~/Videos/rips
```

### Windows

discripper also runs on Windows 11. CI tests only Linux. Intel graphics with Quick Sync (for example Iris Xe) encode 10-bit HEVC in hardware with the default `qsv_h265_10bit` encoder. Intel's standard Windows graphics driver already includes Quick Sync, so you don't need to install anything else for it. With this encoder, discripper asks HandBrake to keep decoding, scaling and encoding all on the GPU. If HandBrake can't decode on the GPU, the encode runs again with software decoding, and the failed try's log is kept next to the encode as `<name>.qsv-decoding.log`.

1. Install [MakeMKV](https://www.makemkv.com/download/). discripper finds `makemkvcon64.exe` in `C:\Program Files (x86)\MakeMKV\`, so you don't need to add it to `PATH`.
2. Download HandBrakeCLI from [HandBrake's downloads](https://handbrake.fr/downloads2.php), under "Command Line Version". It's a zip file, separate from the HandBrake app. Unzip it to a folder such as `C:\Tools\HandBrakeCLI` and add that folder to your user `PATH`: Settings → System → About → Advanced system settings → Environment Variables. Then open a new terminal.
3. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then from the discripper folder in PowerShell:

   ```
   uv sync
   Set-Content .env 'TMDB_API_KEY=<your read token>'
   uv run discripper.py -t "Pacific Rim" D:\Rips
   ```

   discripper reads `.env` from the folder you run it in, so run it from the discripper folder.

To check that Quick Sync works, encode one short 1080p title. The Encode's log should show `H.265 encoder: yes (8bit: yes, 10bit: yes)` and a high frame rate.

Names lose the characters Windows forbids in file names (`: ? " < > | * \ /`) on every OS. That way an Encode gets the same path whichever machine made it: "Wicked: For Good" becomes `Wicked_For_Good`. Encodes made before this change keep their old names, and discripper still counts them when it checks which Episodes already have an Encode.

Run the checks that CI runs:

```
uv run pylint discripper.py media_lookup.py library_layout.py disc.py encoder.py tool_run.py episode_pairing.py disc_menu.py
uv run pyright
uv run python -m unittest discover -s tests -t .
```

### Tests against real TMDB

Most tests use fake TMDB responses. A few, in `tests/test_tmdb_live.py`, call the real TMDB API, and they're skipped unless you have a TMDB read token. Keep your token outside the repo, in either place:

```
export TMDB_API_KEY=<your read token>
# or
mkdir -p ~/.config/discripper
echo 'TMDB_API_KEY=<your read token>' > ~/.config/discripper/tmdb.env
chmod 600 ~/.config/discripper/tmdb.env
```

`tests/fixtures/tmdb/` holds real TMDB responses for offline tests. Each is trimmed to the fields discripper reads. To re-record them:

```
uv run python scripts/record_tmdb_fixtures.py
```

The recorder saves response bodies only, never your token. `tests/test_fixtures_hold_no_token.py` fails if a fixture ever contains anything that looks like one.

### Releases

Releases follow [semantic versioning](https://semver.org/), with tags like `v0.2.0`. Choose the bump by hand: major for breaking changes (for example to the command line flags or the Library layout), minor for features, patch for fixes. Releases stay below 1.0 for now.

1. In a PR, set `version` in `pyproject.toml` to the new version (for example `0.2.0`), and merge it.
2. Tag the merged commit on `main` and push the tag:

   ```
   git tag v0.2.0 && git push origin v0.2.0
   ```

Pushing a `v*` tag runs `.github/workflows/release.yml`. It checks that the tag matches `pyproject.toml`, runs the CI checks, and creates a GitHub Release with generated notes.

The notes group merged PRs by label (see `.github/release.yml`): `enhancement` under Features, `bug` under Fixes, and everything else under Other changes. PRs labelled `skip-changelog` are left out. Label each PR before merging it, so it lands in the right group.

## Usage

```
usage: discripper [-h] [-t TITLE] [-y YEAR] [-f {4k,1080p,all}]
                  [-m {movie,tv}]
                  [--encoder {qsv_h265_10bit,nvenc_h265_10bit,x265_10bit}]
                  [--tmdbid TMDBID] [-l LANGUAGE]
                  FOLDER

This program is a wrapper around makemkvcon and Handbrake while also receiving
media data from TMDB API

positional arguments:
  FOLDER                Root directory for the ripped media

options:
  -h, --help            show this help message and exit
  -t, --title TITLE     (Partial) Title of the media
  -y, --year YEAR       Release year of the media
  -f, --format {4k,1080p,all}
                        Format of the output file(s).
  -m, --media {movie,tv}
                        Media format of movie or tv.
  --encoder {qsv_h265_10bit,nvenc_h265_10bit,x265_10bit}
                        HandBrake video encoder for every encode (default:
                        qsv_h265_10bit).
  --tmdbid TMDBID       The Movie DB ID of the media
  -l, --language LANGUAGE
                        Language of the copy of the movie to suggest, when the
                        disc's menu names each copy's language: an ISO 639-2
                        code such as eng, fra or spa, or a name such as French
                        (default: eng).
```

The only required argument is the root directory to store all folders/files.  The directory structure would look like this if your FOLDER is /home/kevin:

* /home/kevin
    * /MOVIE TITLE (This directory would store the large disk backup)
        * /MOVIE TITLE (YEAR) [tmdbid-ID] (This directory would store a file for each format (4k or 1080p))
    * /SHOW TITLE
        * /DISC LABEL (The Rips from one disc, named after its Disc label; "Disc N" if the disc has no label, and discripper asks for N)
        * /SHOW TITLE (YEAR) [tmdbid-ID]/Season 01 (The Encodes of every disc of the season, one per episode and format)

For a movie, you pick one Disc title from the table. Many Blu-rays hold several copies of the movie, one per language. They play the same video with a localized title card and credits, so they're nearly the same length and size, and makemkvcon can't tell them apart: it tags every copy with the same languages. The disc's own menu program knows, because a player uses it to choose the copy that matches its language setting. On discs whose menus are written in Java, such as Disney's, discripper reads the menu's table of copies from the disc's `BDMV/JAR` files: from the menu's Java classes (Toy Story), or from the `Playlist.prp` text file beside them, which names each copy with a language ending such as `FEATURE_ENG` (Toy Story 3). Some menus have no word for the movie at all (Toy Story 4): there discripper takes each playlist record's language, keeping only numbers that are playlists on the disc. Only the longest title and its copies can be suggested, so an extra the menu tags in your language isn't. That takes a few seconds and needs neither Java nor decryption. The table then gets a Language column, the copy in `--language` (English by default) is marked with `<--`, and pressing Enter rips it. You can still type any other title. On Toy Story, title 9 (00150) is English, title 17 (00337) Canadian French and title 18 (00338) Latin Spanish. On Toy Story 3, title 5 (00800) is English, title 6 (00801) Canadian French and title 7 (00802) Latin Spanish. On Toy Story 4, title 2 (00800) is English, title 0 (00801) Canadian French and title 1 (00802) Latin Spanish.

The disc has to be mounted to read its menu. Most desktops do that when a disc goes in. On Linux, if it isn't mounted, discripper mounts it with `gio`. When a disc's menu has no such table, the table instead shows how many segments each copy differs from the others in, and you have to check the title card yourself.

For TV, you pick the Season by its number (`0` for Specials), then the Disc titles to rip as a list such as `1-4,6`. discripper then pairs them with the Season's Episodes in order, starting at the first Episode that has no Encode yet, and shows a table you can change before anything is ripped:

* Enter accepts the table.
* `3=5` puts Disc title 3 on Episode 5 of the Season you picked, and `3=S0E1` puts it on Season 0 Episode 1. The titles after it that you haven't set yourself follow on in order.
* `3=-` skips Disc title 3.

The table flags a Disc title whose length is more than 5 minutes off the Episode's TMDB runtime, an Episode that is already encoded, and a title past the end of the Season ("no episode"), which isn't ripped. If you accept pairings that would overwrite Encodes at the Formats you're ripping, discripper asks once before replacing them. Two Disc titles can't share an Episode: the table flags them, and Enter asks you to change one first.

discripper rips every Disc title in the Rip plan first, then encodes the Rips in plan order. Once the last Rip is done it tells you that you can eject the disc, so the disc doesn't have to wait in the drive for HandBrake. If an Encode fails, the other Encodes still run. At the end discripper lists the log of each failed Encode and exits with an error. Its Rip is kept, but running again to retry the Encode needs that disc back in the drive. A failed Rip stops the run straight away.

discripper checks free space twice, and stops if there isn't enough. Before ripping, the drive holding the rip folder needs room for every planned Rip plus 10%. makemkvcon lists each Rip's size. After ripping, discripper encodes five 30-second sample clips of each Rip at each Format and scales them up to the full length to estimate each Encode's size. The Library's drive then needs room for all the Encodes plus 10%. The clips are encoded exactly like the full Encode, audio included, so the estimate covers it. This takes a few minutes. The clips are encoded into a `size-estimate` folder beside the Rips, which is deleted once the estimate is made. It isn't named `samples` because Jellyfin reads a folder by that name as extras. If a clip fails to encode, only its log is kept there. Rips and Encodes that are already done don't count. If the Encodes don't fit, the Rips are kept, so you can free up space and run again.

TITLE can be a partial title search or the full title.  Sometimes it is better to use less characters and let the search function work for you.

YEAR is the release year of the media.  This is optional.

TMDBID is the TMDB id of the media.  If you did a title/year search, the results are sorted by popularity.
