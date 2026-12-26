"""Library layout: where each encoded file goes so Jellyfin can match it to TMDB.

Pure path arithmetic; nothing here touches the filesystem. folder_for and
path_for are relative to the Media's root folder (media_root) under the run's
FOLDER.

Movie:
    Name (Year) [tmdbid-ID]/Name (Year) [tmdbid-ID] - 2160p.mkv
TV episode:
    Name (Year) [tmdbid-ID]/Season 01/Name S01E03 - 2160p.mkv

Spaces in the Name become underscores, as discripper has always done, so
libraries ripped before this module existed keep their paths. Characters
Windows forbids in file names (: ? " < > | * \\ /) are dropped on every OS, so
an Encode gets the same path whichever machine made it.
"""

from pathlib import PurePosixPath
from typing import Literal

from media_lookup import Media

Format = Literal["4k", "1080p"]

# The resolution label Jellyfin shows when a Media has several versions.
_LABELS = {"4k": "2160p", "1080p": "1080p"}


def folder_for(media: Media, season: int | None = None) -> PurePosixPath:
    """The folder a movie's files, or one TV Season's episode files, go in."""
    _check_season(media, season)
    return _folder(media, _name(media), season)


def path_for(media: Media, format: Format, season: int | None = None,
             episode: int | None = None) -> PurePosixPath:
    """The file one encode of a movie, or of one TV episode, is written to."""
    return _path(media, _name(media), format, season, episode)


def media_root(media: Media) -> PurePosixPath:
    """The folder, under the run's FOLDER, that holds a Media's Rips and its Library layout.

    It's the bare Name, without trailing dots: Windows would strip them, so
    "What If...?" would get a different folder there than on Linux.
    """
    return PurePosixPath(_name(media).rstrip("."))


def known_paths_for(media: Media, format: Format, season: int | None = None,
                    episode: int | None = None) -> list[PurePosixPath]:
    """Every path, relative to the run's FOLDER, an existing Encode may be at.

    First media_root and path_for's path, then the one discripper used before
    Names dropped the characters Windows forbids: "Wicked: For Good" was
    "Wicked:_For_Good", and Encodes made then are still under that name.
    """
    paths = [media_root(media) / path_for(media, format, season, episode)]
    former_name = _former_name(media)
    former = PurePosixPath(former_name) / _path(media, former_name, format, season, episode)
    return paths if former in paths else [*paths, former]


def _path(media: Media, name: str, format: Format, season: int | None,
          episode: int | None) -> PurePosixPath:
    if format not in _LABELS:
        raise ValueError(f"Unknown format: {format!r}")
    label = _LABELS[format]
    _check_season(media, season)
    folder = _folder(media, name, season)
    if media.kind == "movie":
        if episode is not None:
            raise ValueError("A movie has no episode")
        return folder / f"{_media_folder(media, name)} - {label}.mkv"
    if episode is None:
        raise ValueError("A TV episode needs an episode number")
    assert season is not None  # _check_season raised for TV without one
    return folder / f"{name} {episode_code(season, episode)} - {label}.mkv"


def _folder(media: Media, name: str, season: int | None) -> PurePosixPath:
    folder = PurePosixPath(_media_folder(media, name))
    if media.kind == "tv":
        folder /= f"Season {season:02d}"
    return folder


def episode_code(season: int, episode: int) -> str:
    """How file names and prompts name a TV episode, e.g. "S01E03"."""
    return f"S{season:02d}E{episode:02d}"


def _check_season(media: Media, season: int | None) -> None:
    if media.kind == "movie" and season is not None:
        raise ValueError("A movie has no season")
    if media.kind == "tv" and season is None:
        raise ValueError("A TV show needs a season number")


# Characters Windows forbids in file and folder names.
_WINDOWS_FORBIDDEN = str.maketrans("", "", ':?"<>|*\\/')


def _name(media: Media) -> str:
    """The Name for paths; "tmdbid-N" if nothing but forbidden characters and dots is left."""
    name = _underscored(media.name.translate(_WINDOWS_FORBIDDEN))
    return name if name.rstrip(".") else f"tmdbid-{media.tmdb_id}"


def _former_name(media: Media) -> str:
    """The Name as discripper wrote it before it dropped the characters Windows forbids."""
    return _underscored(media.name)


def _underscored(name: str) -> str:
    return "_".join(name.split())


def _media_folder(media: Media, name: str) -> str:
    return f"{name} ({media.year}) [tmdbid-{media.tmdb_id}]"
