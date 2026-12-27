#!/usr/bin/env python

import os
import re
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import argparse
from dotenv import dotenv_values
from prettytable import PrettyTable
import library_layout
from library_layout import Format
import disc_menu
from disc import Disc, DiscTitle, RipFailed, segments_differing, shares_segments
import episode_pairing
from encoder import ENCODERS, EncodeFailed, Encoder
from media_lookup import LookupFailed, Media, MediaLookup, NoResults, TooManyResults, tmdb_fetch
from tool_run import find_tool, tool


# The Formats each --format choice encodes, in order.
FORMATS: dict[str, list[Format]] = {"4k": ["4k"], "1080p": ["1080p"], "all": ["4k", "1080p"]}


def tmdbKey(envFile: str | Path = ".env"):
    """The TMDB API key from envFile; exits with how to set it if it's missing or blank."""
    key = dotenv_values(envFile).get("TMDB_API_KEY")
    if not key:
        print(f"No TMDB_API_KEY found in {Path(envFile).resolve()}.")
        print("Add a line like this to that file: TMDB_API_KEY=<your TMDB read token>")
        sys.exit(1)
    return key


# The tools discripper runs: the names each is installed under, the folders its
# installer puts it in without adding it to PATH (on Windows), and where to get it.
TOOLS = [
    (["makemkvcon64", "makemkvcon"],
     [Path(r"C:\Program Files (x86)\MakeMKV"), Path(r"C:\Program Files\MakeMKV")]
     if os.name == "nt" else [],
     "https://www.makemkv.com/download/"),
    (["HandBrakeCLI"], [], "https://handbrake.fr/downloads2.php (the command line version)"),
]


def getRequirements():
    """Return the paths to makemkvcon and HandBrakeCLI; exit, saying where to get one, if it's missing."""
    paths = []
    for names, folders, download in TOOLS:
        path = find_tool(names, folders)
        if path is None:
            print(f"{' or '.join(names)} was not found on PATH"
                  + "".join(f" or in {folder}" for folder in folders) + ".")
            print(f"Get it from {download} and add its folder to PATH.")
            sys.exit(1)
        paths.append(path)
    return paths


def showDiscTitles(titles, languages=None, marked=None):
    """Show titles as a table.

    languages maps a playlist to the language the disc's menu tags it with (see
    disc_menu.feature_languages). When there are any, a Language column takes the
    place of "Segments differ from", which only hints at which copies are which
    language; the title marked (the one in the language asked for) gets an arrow.
    """
    table = PrettyTable()
    if languages:
        table.field_names = ["Title", "Duration", "Chapters", "Size", "Playlist", "Language", "File"]
    else:
        table.field_names = ["Title", "Duration", "Chapters", "Size", "Playlist",
                             "Segments differ from", "File"]
    table.align = "l"
    for title in titles:
        if languages:
            language = titleLanguage(title, languages)
            middle = f"{language} <--" if marked is not None and title.number == marked.number else language
        else:
            middle = copyDifferences(title, titles)
        table.add_row([title.number, title.duration, title.chapters, title.size, playlistCell(title),
                       middle, title.file_name])
    print(table)


def titleLanguage(title, languages):
    """The language the disc's menu tags title with, by its playlist or one makemkvcon skipped as
    equal to it; "" if it tags neither."""
    for playlist in (title.playlist, *title.duplicates):
        if playlist in languages:
            return languages[playlist]
    return ""


def playlistCell(title):
    """The title's playlist, then any playlists makemkvcon skipped as equal to it, e.g. "00800.mpls (+00803)"."""
    if not title.duplicates:
        return title.playlist
    return f"{title.playlist} (+{', '.join(Path(name).stem for name in title.duplicates)})"


# Copies of one movie can differ in length by their localized title card and
# credits: on Toy Story the English copy is 23 seconds shorter than the others.
COPY_LENGTH_SLACK = 60
# ... and in size by about as little, as a share of the size.
COPY_SIZE_SLACK = 0.02


def isCopyOf(title, other):
    """Whether other looks like another copy of title: nearly its length and size, sharing segments."""
    if other.number == title.number or not (title.segments and other.segments):
        return False
    if abs(_seconds(title.duration) - _seconds(other.duration)) > COPY_LENGTH_SLACK:
        return False
    if title.size_bytes and other.size_bytes:
        if abs(title.size_bytes - other.size_bytes) > COPY_SIZE_SLACK * max(title.size_bytes, other.size_bytes):
            return False
    return shares_segments(title, other)


def copyDifferences(title, titles):
    """How many segments title differs by from each other copy of it (see isCopyOf), e.g. "title 3 in 2"."""
    return ", ".join(f"title {other.number} in {segments_differing(title, other)}"
                     for other in titles if isCopyOf(title, other))


def askDiscTitle(prompt, titles, default=None):
    """Ask until the number of one of titles is typed; return that Disc title.

    With a default, typing nothing picks it.
    """
    byNumber = {str(title.number): title for title in titles}
    while True:
        chosen = input(prompt).strip()
        if not chosen and default is not None:
            return default
        if chosen in byNumber:
            return byNumber[chosen]
        print("You need to input a title number from the table: " + ", ".join(byNumber))


def pickFromTable(prompt, columns, rows, key="ID"):
    """Show rows as a table and ask until a listed key is typed; return that row's item.

    rows is a list of (key, item, cells), shown in the order given. key names the
    column the user types from, such as a TMDB "ID".
    """
    table = PrettyTable()
    table.field_names = columns
    table.align = "l"
    items = {}
    for typed, item, cells in rows:
        table.add_row(cells)
        items[str(typed)] = item
    print(table)
    while True:
        print("")
        chosen = input(prompt)
        if chosen == "":
            print(f"You need to input a value from the {key} column. ")
            print(table)
        elif chosen not in items:
            print(f"You need to select a valid {key} from the table. ")
            print(table)
        else:
            return items[chosen]


def askYear(kind):
    """Ask for an optional production year until it's blank or a year from 1900 to this year."""
    while True:
        year = input("What is the {} production year? (Optional) ".format(kind))
        if year == "":
            return year
        try:
            number = int(year)
        except ValueError:
            number = None
        if number is not None and 1900 <= number <= datetime.today().year:
            return str(number)
        print("You need a valid year ")


def chooseMedia(lookup, kind, name, year, tmdbId):
    """Find the Media being ripped (by search, or by TMDB id) and, for TV, its Season.

    Returns (Media, Season or None). Exits with a message if the lookup fails.
    """
    try:
        return _chooseMedia(lookup, kind, name, year, tmdbId)
    except LookupFailed as err:
        print(f"TMDB request failed: {err}")
    except NoResults:
        print("Zero results...")
        print("Try to add more text to the title search")
    except TooManyResults as err:
        print("Too many results...")
        if err.year_given:
            print("Try to add more text to the title search")
        else:
            print("Please add a year to narrow down results")
    sys.exit(1)


def _chooseMedia(lookup, kind, name, year, tmdbId):
    if tmdbId is not None:
        media = lookup.get(kind, tmdbId)
    else:
        media = pickFromTable(
            "Which {} is being ripped? ".format(kind),
            ["ID", "Name", "Year", "Popularity"],
            [(r.media.tmdb_id, r.media, [r.media.tmdb_id, r.media.name, r.media.year, r.popularity])
             for r in lookup.find(kind, name, year)])
    if kind != "tv":
        return media, None
    print("Search season information...")
    season = pickFromTable(
        "Which {} season is being ripped? ".format(kind),
        ["Season #", "Season", "Air Date"],
        [(s.number, s, [s.number, s.name, s.air_date]) for s in lookup.seasons(media)],
        key="Season #")
    return media, season


def pairEpisodes(titles, media, season, lookup, root, formats):
    """Pair the chosen Disc titles with Episodes of the show, letting the user change the pairing.

    season is the Season number picked for the run; the proposal starts at its
    first Episode with an Encode at no Format under root, the run's FOLDER.
    Accepting asks once before replacing Encodes at formats, the Formats this
    run encodes at.
    Returns the accepted Pairings, one per Disc title, in title-number order.
    """
    episodes = {season: lookup.episodes(media, season)}

    def encodedAt(seasonNumber, episode, atFormats):
        return any((root / path).is_file()
                   for format in atFormats
                   for path in library_layout.known_paths_for(media, format, seasonNumber, episode))

    def hasEncode(seasonNumber, episode):
        return encodedAt(seasonNumber, episode, FORMATS["all"])

    def replaces(seasonNumber, episode):
        return encodedAt(seasonNumber, episode, formats)

    pairings = episode_pairing.propose(
        titles, season, episodes[season],
        encoded={e.number for e in episodes[season] if hasEncode(season, e.number)})
    showPairings(pairings, hasEncode)
    while True:
        typed = input("Press Enter to accept, or change a title such as 3=5, 3=S0E1 or 3=-: ")
        if typed.strip() == "":
            if _noSharedEpisodes(pairings) and _confirmReplacing(pairings, replaces):
                return pairings
            continue
        change = episode_pairing.parse_change(typed, season)
        if change is None:
            print("You need a change such as 3=5, 3=S0E1 or 3=-, or Enter to accept.")
            continue
        try:
            pairings = _applyChange(pairings, change, lambda number: _seasonEpisodes(
                episodes, lookup, media, number))
        except (ValueError, LookupFailed) as err:
            print(err)
            continue
        showPairings(pairings, hasEncode)


def _seasonEpisodes(episodes, lookup, media, season):
    """The Episodes of season, fetched from TMDB the first time it's asked for and kept in episodes."""
    if season not in episodes:
        try:
            episodes[season] = lookup.episodes(media, season)
        except LookupFailed as err:
            raise LookupFailed(f"Couldn't fetch Season {season} from TMDB: {err}") from err
    return episodes[season]


def _noSharedEpisodes(pairings):
    """True if no two Disc titles are paired with one Episode; otherwise say which are."""
    shared = episode_pairing.shared(pairings)
    for (seasonNumber, episode), numbers in shared.items():
        listed = ", ".join(str(number) for number in numbers[:-1]) + f" and {numbers[-1]}"
        print(f"Disc titles {listed} share {library_layout.episode_code(seasonNumber, episode)}. "
              "Change or skip all but one of them.")
    return not shared


def _applyChange(pairings, change, episodesOf):
    """The pairings with change made; episodesOf(season) gives the Episodes of a Season."""
    if change.episode is None:
        return episode_pairing.skip(pairings, change.title_number)
    return episode_pairing.reassign(pairings, change.title_number, change.season, change.episode,
                                    episodesOf(change.season))


def _confirmReplacing(pairings, replaces):
    """Ask once whether to replace the Encodes this run would overwrite; True if it overwrites none.

    replaces(season, episode) tells if encoding that Episode overwrites an Encode.
    """
    replacing = [library_layout.episode_code(p.season, p.episode.number) for p in pairings
                 if p.episode is not None and replaces(p.season, p.episode.number)]
    if not replacing:
        return True
    answer = input(f"Replace the existing Encodes of {', '.join(replacing)}? [y/N] ")
    return answer.strip().lower() in ("y", "yes")


def showPairings(pairings, hasEncode):
    """Print each Disc title with its Episode and flags; hasEncode(season, episode) tells if it has an Encode."""
    table = PrettyTable()
    table.field_names = ["Title", "Duration", "Episode", "Name", "Flags"]
    table.align = "l"
    for pairing in pairings:
        episode = pairing.episode
        table.add_row([pairing.title.number, pairing.title.duration,
                       library_layout.episode_code(pairing.season, episode.number) if episode else "-",
                       episode.name if episode else "",
                       ", ".join(episode_pairing.flags(pairing, hasEncode, pairings))])
    print(table)


def encodeFullMkv(encoder, rip, media, parentFolder, season, episode, formats):
    """Encode one Rip at each of formats into the Library layout under parentFolder.

    season and episode are the Rip's Season and Episode numbers for TV, and None
    for a movie. Returns the encoded paths, one per Format, in the order of formats.
    """
    parentFolder = Path(parentFolder)
    (parentFolder / library_layout.folder_for(media, season)).mkdir(parents=True, exist_ok=True)
    encoded = []
    for format in formats:
        print(f"Encoding {format} file...Please wait...")
        output = parentFolder / library_layout.path_for(media, format, season, episode)
        encoded.append(encoder.encode(rip, output, format))
    return encoded


def parseArgs(argv):
    """Parse discripper's command line arguments."""
    parser = argparse.ArgumentParser(
        prog='discripper',
        description='This program is a wrapper around makemkvcon and Handbrake while also receiving media data from TMDB API'
        )
    
    parser.add_argument("-t", "--title", help="(Partial) Title of the media")
    parser.add_argument("-y", "--year", type=int, help="Release year of the media")
    parser.add_argument("-f", "--format", default='all', choices=['4k', '1080p', 'all'], help="Format of the output file(s).")
    parser.add_argument("-m", "--media", default='movie', choices=['movie', 'tv'], help="Media format of movie or tv.")
    parser.add_argument("--encoder", default=ENCODERS[0], choices=ENCODERS,
                        help="HandBrake video encoder for every encode (default: %(default)s).")
    parser.add_argument("--tmdbid", type=int, help="The Movie DB ID of the media")
    parser.add_argument("-l", "--language", default="eng", type=languageArg,
                        help="Language of the copy of the movie to suggest, when the disc's menu "
                             "names each copy's language: an ISO 639-2 code such as eng, fra or "
                             "spa, or a name such as French (default: %(default)s).")
    parser.add_argument("FOLDER", help="Root directory for the ripped media")
    return parser.parse_args(argv)

def languageArg(typed):
    """--language as an ISO 639-2 code; argparse reports a code or name it doesn't know."""
    code = disc_menu.language_code(typed)
    if code is None:
        raise argparse.ArgumentTypeError(
            f"unknown language {typed!r}: use an ISO 639-2 code such as eng, fra or spa")
    return code


def chooseDiscTitles(kind, titles, languages=None, language="eng"):
    """Ask which Disc titles to rip: one for a movie, a list such as "1-4,6" for TV.

    languages maps a playlist to the language the disc's menu tags that copy of
    the movie with. For a movie, when exactly one Disc title is in language (an
    ISO 639-2 code) and is the longest title or a copy of it, it's marked and
    typing nothing rips it; a tagged extra isn't suggested.
    """
    languages = languages or {}
    if kind != "movie":
        showDiscTitles(titles, languages)
        return askDiscTitleList("Which titles would you like to rip, such as 1-4,6? ", titles)
    movie = max(titles, key=lambda title: _seconds(title.duration), default=None)
    matching = [title for title in titles
                if (title is movie or isCopyOf(movie, title))
                and disc_menu.language_code(titleLanguage(title, languages)) == language]
    suggested = matching[0] if len(matching) == 1 else None
    showDiscTitles(titles, languages, suggested)
    prompt = "Which single title would you like to rip? "
    if suggested is not None:
        print(f"Title {suggested.number} is the {titleLanguage(suggested, languages)} copy of the movie, "
              "as the disc's menu tags it.")
        prompt = f"Which single title would you like to rip? [{suggested.number}] "
    elif matching:
        print(f"The disc's menu tags several titles as {language}: "
              + ", ".join(str(title.number) for title in matching) + ".")
    elif languages:
        print(f"The disc's menu tags no copy of the movie as {language}; it has "
              + ", ".join(sorted(set(languages.values()))) + ".")
    else:
        print("The title with the most chapters is probably the one you want to rip. ")
        print("Titles that differ in only a few segments are usually copies of the movie in")
        print("other languages, differing just in the title card and credits. Check the title")
        print("card before you encode: the disc doesn't say which copy is which language.")
    return [askDiscTitle(prompt, titles, suggested)]


def askDiscTitleList(prompt, titles):
    """Ask until a list of Disc title numbers and ranges, such as "1-4,6", names only titles in the table.

    Returns those Disc titles in title-number order.
    """
    byNumber = {title.number: title for title in titles}
    listed = ", ".join(str(number) for number in byNumber)
    while True:
        ranges = parseNumberList(input(prompt))
        if ranges is None:
            print("You need title numbers and ranges from the table, such as 1-4,6: " + listed)
            continue
        missing = [label for first, last in ranges for label in _missingLabels(first, last, byNumber)]
        if missing:
            print(f"Not in the table: {', '.join(missing)}. The titles are: {listed}")
            continue
        return [byNumber[number] for number in sorted(byNumber)
                if any(first <= number <= last for first, last in ranges)]


def _missingLabels(first, last, byNumber):
    """Labels for the numbers from first to last that aren't in byNumber.

    A range longer than the table must hold a missing number, so it's labelled whole, e.g. "1-999".
    """
    if last - first >= len(byNumber):
        return [f"{first}-{last}"]
    return [str(number) for number in range(first, last + 1) if number not in byNumber]


_NUMBER_OR_RANGE = re.compile(r"(\d+)(?:\s*-\s*(\d+))?")


def parseNumberList(typed):
    """The (first, last) ranges in a list such as "1-4,6", or None if it isn't one."""
    ranges = []
    for part in typed.split(","):
        match = _NUMBER_OR_RANGE.fullmatch(part.strip())
        if not match:
            return None
        first, last = int(match[1]), int(match[2] or match[1])
        if last < first:
            return None
        ranges.append((first, last))
    return ranges


@dataclass(frozen=True)
class PlannedTitle:
    """A Disc title in a Rip plan, with the Season and Episode it becomes for TV (None for a movie)."""
    title: DiscTitle
    season: int | None = None
    episode: int | None = None


@dataclass(frozen=True)
class RipPlan:
    """Everything one run rips and encodes, settled before the first Disc title is ripped.

    season is the Season number picked for TV and None for a movie; a TV title
    can be paired with another Season's Episode. titles holds only the Disc
    titles to rip. folder is where the Rips go; library is the root the Encodes'
    Library layout goes under. They're the same for a movie; a TV disc's folder
    is inside library.
    """
    media: Media
    season: int | None
    titles: list[PlannedTitle]
    formats: list[Format]
    folder: Path
    library: Path

    def summary(self):
        media = self.media
        season = "" if self.season is None else f" - Season {self.season}"
        return (f"We are going to rip {media.name}{season} ({media.year}) "
                f"with TMDBID [tmdbid-{media.tmdb_id}] to {self.folder}")


def askTitle(kind):
    """Ask until a search term for the Media is typed."""
    while True:
        name = input("What is the {} title? ".format(kind))
        if name != "":
            return name
        print("You need a search term ")


def askDiscNumber():
    """Ask until a whole number from 1 up is typed, for a disc with no Disc label."""
    while True:
        number = input("This disc has no label. Which disc of the set is it? ").strip()
        if number.isdigit() and int(number) >= 1:
            return int(number)
        print("You need a disc number, such as 1 ")


def noMenuLanguages(label):
    """A menuLanguages for planRip that knows no copy's language."""
    return {}


def readMenuLanguages(label):
    """The language of each copy of the movie by playlist, read from the disc's menu.

    label is the Disc label, to find where the disc is mounted. Empty, after
    saying why, when the disc isn't mounted.
    """
    root = disc_menu.find_disc_root(label)
    if root is None:
        print("The disc isn't mounted, so its menu can't say which copy of the movie is which language.")
        return {}
    return disc_menu.feature_languages(root)


def planRip(args, lookup, disc, menuLanguages=noMenuLanguages):
    """Ask everything a run needs and return its RipPlan. Exits if no Disc titles are found.

    For a movie, menuLanguages(Disc label) gives the language of each copy of
    the movie by playlist (see readMenuLanguages), so the table can show it and
    the copy in args.language can be suggested.

    Creates the rip folder. makemkvcon's title listing log is kept in the Media's
    folder; for TV, the Rips go in a folder for this disc inside it, named after
    its Disc label, or "Disc N" when it has none. For TV, each chosen Disc title
    is paired with an Episode, and skipped titles are left out of the plan.
    Exits if TMDB can't be reached for the Season's Episodes.
    """
    name, year = "", ""
    if args.tmdbid is None:
        name = args.title if args.title is not None else askTitle(args.media)
        year = str(args.year) if args.year is not None else askYear(args.media)
    media, season = chooseMedia(lookup, args.media, name, year, args.tmdbid)

    library = Path(args.FOLDER) / library_layout.media_root(media)
    library.mkdir(parents=True, exist_ok=True)
    infoLog = library / "makemkvinfo.log"
    titles = disc.titles(infoLog)
    if not titles:
        print("makemkvcon found no titles to rip. Check that a disc is in the drive.")
        print(f"Please review {infoLog} for additional details.")
        sys.exit(1)
    print("Titles: " + str(len(titles)))
    folder = library
    if args.media == "tv":
        # Discs of one Season can share Rip file names, so each disc gets its own folder.
        folder = library / (disc.label(infoLog) or f"Disc {askDiscNumber()}")
        folder.mkdir(exist_ok=True)
    languages = menuLanguages(disc.label(infoLog)) if args.media == "movie" else {}
    chosen = chooseDiscTitles(args.media, titles, languages, args.language)
    planned = [PlannedTitle(title) for title in chosen]
    if args.media == "tv":
        assert season is not None  # chooseMedia always picks a Season for TV
        try:
            pairings = pairEpisodes(chosen, media, season.number, lookup, Path(args.FOLDER),
                                    FORMATS[args.format])
        except LookupFailed as err:
            print(f"TMDB request failed: {err}")
            sys.exit(1)
        planned = [PlannedTitle(p.title, p.season, p.episode.number)
                   for p in pairings if p.episode is not None]
    return RipPlan(media=media, season=season.number if season else None, titles=planned,
                   formats=FORMATS[args.format], folder=folder, library=library)


# The free space a run needs on top of its Rips' or Encodes' total size, as a share of it.
SPACE_MARGIN = 0.10


def freeSpace(folder):
    """The bytes free on the drive that holds folder, as the OS reports it.

    folder needn't exist yet: the space is measured at its nearest existing parent.
    """
    folder = Path(folder).absolute()
    while not folder.exists():
        folder = folder.parent
    return shutil.disk_usage(folder).free


def checkRipSpace(plan, disc, free=freeSpace):
    """Exit, saying how much space is needed and free, if plan.folder's drive can't hold its Rips.

    The Rips need their size (as makemkvcon lists it) plus SPACE_MARGIN.
    Disc titles already ripped into plan.folder aren't counted.
    """
    size = sum(planned.title.size_bytes for planned in plan.titles
               if not disc.is_ripped(planned.title, plan.folder))
    needed = int(size * (1 + SPACE_MARGIN))
    available = free(plan.folder)
    if available < needed:
        print(f"Not enough free space to rip into {plan.folder}: the Rips need {_gb(size)} "
              f"plus {SPACE_MARGIN:.0%} ({_gb(needed)}), but only {_gb(available)} is free.")
        sys.exit(1)


def checkEncodeSpace(plan, rips, encoder, free=freeSpace):
    """Exit, saying how much space is needed and free, if plan.library's drive can't hold the Encodes.

    Each Encode's size is estimated from sample clips (see Encoder.estimate); the
    Encodes need the total plus SPACE_MARGIN. Prints each Format's estimated
    total and the space left once they're written. Encodes already finished aren't
    counted. rips is the (PlannedTitle, Rip path) pairs runRip ripped.
    """
    todo = [(planned, rip, format) for planned, rip in rips for format in plan.formats
            if not encoder.is_encoded(plan.library / library_layout.path_for(
                plan.media, format, planned.season, planned.episode))]
    if not todo:
        return
    print("Estimating Encode sizes from sample clips...Please wait...")
    byFormat = {}
    try:
        for planned, rip, format in todo:
            byFormat[format] = (byFormat.get(format, 0)
                                + encoder.estimate(rip, format, _seconds(planned.title.duration)))
    except EncodeFailed as err:
        print(f"A sample clip did not encode: {err.output}")
        print(f"Please review {err.log} for additional details.")
        sys.exit(1)
    size = sum(byFormat.values())
    needed = int(size * (1 + SPACE_MARGIN))
    available = free(plan.library)
    counts = {format: sum(1 for _, _, f in todo if f == format) for format in byFormat}
    print(", ".join(f"{format} encode{'' if counts[format] == 1 else 's'}: {_gb(total)}"
                    for format, total in byFormat.items())
          + f", disk space free after encodes: {_gb(available - size)}")
    if available < needed:
        print(f"Not enough free space to encode into {plan.library}: the Encodes need about "
              f"{_gb(size)} plus {SPACE_MARGIN:.0%} ({_gb(needed)}), but only {_gb(available)} "
              f"is free. The Rips are kept in {plan.folder}; run again once there is room.")
        sys.exit(1)


def _seconds(duration):
    """The seconds in a Disc title's duration such as "1:38:02"."""
    seconds = 0
    for part in duration.split(":"):
        seconds = seconds * 60 + int(part)
    return seconds


def _gb(size):
    return f"{size / 2**30:.1f} GB"  # binary units, as makemkvcon lists sizes


def runRip(plan, disc, encoder, free=freeSpace):
    """Rip every Disc title in plan, then encode each Rip at each Format, in plan order.

    Exits before ripping anything if the drive lacks space for the Rips (see
    checkRipSpace), at the first failed Rip, and before encoding anything if the
    Library's drive lacks space for the Encodes (see checkEncodeSpace). A failed Encode doesn't stop the others: every
    failure is reported once the Encodes are done, then the run exits.
    """
    checkRipSpace(plan, disc, free)
    rips = []
    for planned in plan.titles:
        try:
            print(f"Ripping {_describe(planned)}...Please wait...")
            rip = disc.rip(planned.title, plan.folder)
        except RipFailed as err:
            print("Disc did not complete.")
            print(f"Please review {err.log} for additional details.")
            sys.exit(1)
        print(f"Rip completed: {rip}")
        rips.append((planned, rip))
    print("Every Disc title is ripped. You can eject the disc.")
    checkEncodeSpace(plan, rips, encoder, free)
    failed = []
    for planned, rip in rips:
        for format in plan.formats:
            try:
                for encoded in encodeFullMkv(encoder, rip, plan.media, plan.library, planned.season,
                                             planned.episode, [format]):
                    print(f"Encode completed: {encoded}")
            except EncodeFailed as err:
                print(f"Encode did not complete: {err.output}")
                failed.append(err)
    if failed:
        print(f"{len(failed)} Encode{'' if len(failed) == 1 else 's'} did not complete. "
              f"The Rips are kept in {plan.folder}.")
        for err in failed:
            print(f"Please review {err.log} for additional details.")
        sys.exit(1)


def _describe(planned):
    """How progress messages name a planned Disc title, e.g. "Disc title 0 (S01E12)"."""
    if planned.episode is None:
        return f"Disc title {planned.title.number}"
    return (f"Disc title {planned.title.number} "
            f"({library_layout.episode_code(planned.season, planned.episode)})")


def main():
    args = parseArgs(sys.argv[1:])
    makemkvcon, handBrake = getRequirements()
    disc = Disc(tool(makemkvcon))
    plan = planRip(args, MediaLookup(tmdb_fetch(tmdbKey())), disc, readMenuLanguages)
    print(plan.summary())
    runRip(plan, disc, Encoder(tool(handBrake), args.encoder))


if __name__ == "__main__":
    main()
