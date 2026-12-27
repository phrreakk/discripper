"""Disc menu: what the disc's own menu program says about its Disc titles.

A Blu-ray's menus are a program the player runs. On discs whose menus are
written in Java (BD-J), such as Disney's, that program carries a table of the
disc's playlists, and it tags each copy of the movie ("feature") with the
language it's in: on Toy Story, 00150 is English, 00337 Canadian French and
00338 Latin Spanish. Some discs (Toy Story 3) list the copies in a text
file beside the Java files instead, Playlist.prp. This module reads either
from the menu's files without running them, so it needs no Java and decrypts nothing: the menu files
aren't encrypted.

The disc has to be mounted (the OS does it on its own on most desktops); see
find_disc_root. The class names in the menu's Java files are scrambled, so the
Java table is found by its shape: a playlist number, the word "feature", then a
value from a class that holds the names of languages. Some menus (Toy Story 4)
have no "feature" word: each playlist's record is just its number, then a
few values, then its language. In Playlist.prp each
copy's name ends in its language: FEATURE_ENG, FEATURE_FRC.
"""

import io
import os
import shutil
import string
import struct
import subprocess
import zipfile
from pathlib import Path

# ISO 639-2 codes, as Blu-ray players set their language, for the language names
# Disney's menus use (spelled as they spell them).
LANGUAGE_CODES = {
    "English": "eng", "English RNIB": "eng", "English SDH": "eng",
    "French": "fra", "Parisian French": "fra", "Canadian French": "fra",
    "Spanish": "spa", "Latin Spanish": "spa", "Castilian Spanish": "spa",
    "Dutch": "nld", "Flemish": "nld", "Norwegian": "nor", "Danish": "dan", "Swedish": "swe",
    "Finnish": "fin", "Icelandic": "isl", "German": "deu", "Austrian": "deu", "Italian": "ita",
    "Japanese": "jpn", "Chinese": "zho", "Traditional Chinese": "zho",
    "Simplified Chinese": "zho", "Cantonese": "zho", "Mandarin": "zho", "Thai": "tha",
    "Korean": "kor", "Indonesian": "ind", "Bahasa": "ind", "Malaysian": "msa", "Polish": "pol",
    "Russian": "rus", "Arabic": "ara", "Ukranian": "ukr", "Ukrainian": "ukr", "Czech": "ces",
    "Hungarian": "hun", "Greek": "ell", "Hebrew": "heb", "Croatian": "hrv", "Slovenian": "slv",
    "Turkish": "tur", "Bulgarian": "bul", "Romanian": "ron", "Serbian": "srp", "Latvian": "lav",
    "Lithuanian": "lit", "Portuguese": "por", "Brazilian Portuguese": "por",
    "Euro Portuguese": "por", "Estonian": "est", "Slovak": "slk", "Hindi": "hin",
    "Tagalog": "tgl", "Aramaic": "arc", "Catalan": "cat", "Kazakh": "kaz", "Tamil": "tam",
    "Telugu": "tel", "Urdu": "urd",
}

# The older (bibliographic) ISO 639-2 codes, which some players and people use.
_OLD_CODES = {"fre": "fra", "ger": "deu", "dut": "nld", "chi": "zho", "cze": "ces",
              "gre": "ell", "rum": "ron", "slo": "slk", "ice": "isl", "may": "msa"}

# The table's tag for a copy of the movie, as opposed to menus, trailers and extras.
_FEATURE = "feature"
# A language class is one that names at least this many of LANGUAGE_CODES.
_MIN_LANGUAGES = 3
# In a table with no tag word, a playlist number is at least this; smaller
# numbers there are stream numbers and kinds.
_MIN_RECORD_PLAYLIST = 100
# How far after the playlist number such a record's language may be.
_RECORD_SPAN = 6

# The endings Disney's menu files give a playlist's name (FEATURE_FRC), and their
# languages. Any ISO 639-2 code works as an ending too.
_NAME_ENDINGS = {
    "EN": "English", "ENG": "English", "FR": "French", "FRE": "French", "FRA": "French",
    "FRC": "Canadian French", "FRP": "Parisian French", "ES": "Spanish", "SPA": "Spanish",
    "LAS": "Latin Spanish", "CAS": "Castilian Spanish",
}


def language_code(language: str) -> str | None:
    """The ISO 639-2 code for a code or name such as "eng", "fre" or "French"; None if unknown."""
    typed = language.strip()
    lowered = typed.lower()
    if lowered in _OLD_CODES:
        return _OLD_CODES[lowered]
    if lowered in LANGUAGE_CODES.values():
        return lowered
    for name, code in LANGUAGE_CODES.items():
        if name.lower() == lowered:
            return code
    return None


def uses_java(root: Path) -> bool:
    """Whether the disc at root (the folder holding BDMV) has a menu or title written in Java.

    Reads BDMV/index.bdmv, which says, for First Play, the top menu and each
    title, whether it's a list of commands or a Java program.
    """
    try:
        data = (root / "BDMV" / "index.bdmv").read_bytes()
        if data[:4] != b"INDX":
            return False
        start = struct.unpack(">I", data[8:12])[0]
        objects = [data[start + 4], data[start + 16]]
        titles = struct.unpack(">H", data[start + 28:start + 30])[0]
        objects += [data[start + 30 + 12 * n] for n in range(titles)]
    except (OSError, IndexError, struct.error):
        return False
    return any(first >> 6 == 2 for first in objects)


def feature_languages(root: Path) -> dict[str, str]:
    """The language each copy of the movie is in, by playlist, as the disc's Java menu tags it.

    root is the folder holding BDMV. Returns e.g. {"00150.mpls": "English"}; empty
    when the disc's menus aren't Java or no table is found. The table is either
    in the menu's Java classes (Toy Story) or in a text file beside them,
    Playlist.prp (Toy Story 3). Files the disc won't give up (some discs hide
    decoys behind read errors) are skipped.
    """
    if not uses_java(root):
        return {}
    folder = root / "BDMV" / "JAR"
    try:
        jars = sorted(folder.glob("*.jar"))
        listings = sorted(folder.glob("*/Playlist.prp"))
    except OSError:
        return {}
    classes = []
    for jar in jars:
        try:
            classes += _classes_in_jar(jar.read_bytes())
        except (OSError, zipfile.BadZipFile):
            continue
    found = {}
    for listing in listings:
        try:
            found.update(_listed_languages(listing.read_text(encoding="latin-1")))
        except OSError:
            continue
    try:
        playlists = {path.name.lower() for path in (root / "BDMV" / "PLAYLIST").glob("*.mpls")}
    except OSError:
        playlists = set()
    found.update(_languages(classes, playlists))
    return found


def find_disc_root(label: str | None, mount=True) -> Path | None:
    """The folder a Blu-ray in the drive is mounted at (the one holding BDMV), or None.

    Prefers the one whose folder is named after label (the Disc label). On
    Linux, with mount, a disc that isn't mounted yet is mounted with gio, as a
    desktop does when a disc goes in.
    """
    roots = _mounted_roots()
    if not roots and mount and os.name != "nt" and shutil.which("gio") and Path("/dev/sr0").exists():
        try:
            subprocess.run(["gio", "mount", "-d", "/dev/sr0"], capture_output=True, timeout=60,
                           check=False)
        except subprocess.TimeoutExpired:
            pass
        roots = _mounted_roots()
    for root in roots:
        if label and root.name == label:
            return root
    return roots[0] if roots else None


def _mounted_roots() -> list[Path]:
    if os.name == "nt":
        candidates = [Path(f"{letter}:\\") for letter in string.ascii_uppercase]
    else:
        try:
            mounts = Path("/proc/mounts").read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        candidates = [Path(fields[1].replace("\\040", " "))
                      for fields in (line.split() for line in mounts)
                      if len(fields) > 2 and fields[2] in ("udf", "iso9660")]
    found = []
    for candidate in candidates:
        try:
            if (candidate / "BDMV" / "index.bdmv").is_file():
                found.append(candidate)
        except OSError:
            continue
    return found


def _listed_languages(text: str) -> dict[str, str]:
    """The copies of the movie in a Playlist.prp, by the language their names end in.

    Its lines read "Playlist.7 = FEATURE_ENG 800 feature true 0 0 0": a name,
    the playlist number, then the tag.
    """
    found = {}
    for line in text.splitlines():
        key, _, value = line.partition("=")
        fields = value.split()
        if (not key.strip().startswith("Playlist.") or len(fields) < 3
                or fields[2] != _FEATURE or not fields[1].isdigit()):
            continue
        ending = fields[0].rpartition("_")[2] if "_" in fields[0] else ""
        language = _NAME_ENDINGS.get(ending.upper()) or _language_name(ending)
        if language:
            found[f"{int(fields[1]):05d}.mpls"] = language
    return found


def _language_name(code: str) -> str | None:
    """The first of LANGUAGE_CODES' names for an ISO 639-2 code, or None."""
    iso = language_code(code) if len(code) == 3 else None
    return next((name for name, named in LANGUAGE_CODES.items() if named == iso), None)


def _classes_in_jar(data: bytes) -> list["_ClassFile"]:
    classes = []
    with zipfile.ZipFile(io.BytesIO(data)) as jar:
        for entry in jar.infolist():
            if entry.filename.endswith(".class"):
                try:
                    classes.append(_ClassFile(jar.read(entry)))
                except (ValueError, IndexError, TypeError, struct.error, UnicodeDecodeError):
                    continue
    return classes


def _languages(classes: list["_ClassFile"], playlists: set[str]) -> dict[str, str]:
    """The playlist table's languages, from the language class and the table among classes.

    playlists names the disc's playlist files, such as "00800.mpls".
    """
    languages = {}
    for parsed in classes:
        named = parsed.language_fields()
        if len(named) >= _MIN_LANGUAGES:
            languages.update({(parsed.name, field): name for field, name in named.items()})
    if not languages:
        return {}
    found = {}
    for parsed in classes:
        for playlist, fields in parsed.features():
            language = next((languages[field] for field in fields if field in languages), None)
            if language is not None:
                found[f"{playlist:05d}.mpls"] = language
    return found or _record_languages(classes, languages, playlists)


def _record_languages(classes, languages, playlists):
    """The languages of a table with no tag word (Toy Story 4): a playlist number, then a language.

    Only numbers in playlists (the disc's own) count, as other tables in the
    menu hold numbers too. A playlist two records give different languages is
    left out.
    """
    seen = {}
    for parsed in classes:
        for playlist, fields in parsed.records():
            named = {languages[field] for field in fields if field in languages}
            if len(named) == 1:
                name = f"{playlist:05d}.mpls"
                if name in playlists:
                    seen.setdefault(name, set()).update(named)
    return {playlist: named.pop() for playlist, named in seen.items() if len(named) == 1}


# Opcodes the table search reads, and how many bytes of operands the others take.
_ICONST = range(0x02, 0x09)  # iconst_m1 .. iconst_5
_BIPUSH, _SIPUSH, _LDC, _LDC_W = 0x10, 0x11, 0x12, 0x13
_GETSTATIC, _PUTSTATIC = 0xb2, 0xb3
_INVOKES = range(0xb6, 0xbb)  # invokevirtual .. invokedynamic
_OPERANDS = {0x10: 1, 0x11: 2, 0x12: 1, 0x13: 2, 0x14: 2, 0x15: 1, 0x16: 1, 0x17: 1, 0x18: 1,
             0x19: 1, 0x36: 1, 0x37: 1, 0x38: 1, 0x39: 1, 0x3a: 1, 0x84: 2, 0xa9: 1, 0xb2: 2,
             0xb3: 2, 0xb4: 2, 0xb5: 2, 0xb6: 2, 0xb7: 2, 0xb8: 2, 0xb9: 4, 0xba: 4, 0xbb: 2,
             0xbc: 1, 0xbd: 2, 0xc0: 2, 0xc1: 2, 0xc5: 3, 0xc6: 2, 0xc7: 2, 0xc8: 4, 0xc9: 4,
             **{op: 2 for op in range(0x99, 0xa9)}}


class _ClassFile:
    """The parts of a Java class file the table search needs: its constants and its code."""

    def __init__(self, data: bytes):
        if data[:4] != b"\xca\xfe\xba\xbe":
            raise ValueError("not a class file")
        self._data = data
        self._pool: list = [None]
        pos = self._read_pool(8)
        this = struct.unpack(">H", data[pos + 2:pos + 4])[0]
        self.name = self._class_name(this)
        pos += 6
        interfaces = struct.unpack(">H", data[pos:pos + 2])[0]
        pos = self._skip_members(pos + 2 + 2 * interfaces)
        self.methods = self._read_methods(pos)

    def language_fields(self) -> dict[str, str]:
        """Static fields of this class that its initializer sets from a language name."""
        named = {}
        code = self.methods.get("<clinit>", [])
        for index, (op, arg) in enumerate(code):
            if op in (_LDC, _LDC_W) and isinstance(arg, str) and arg in LANGUAGE_CODES:
                for later_op, later_arg in code[index + 1:index + 5]:
                    if later_op == _PUTSTATIC and later_arg[0] == self.name:
                        named[later_arg[1]] = arg
                        break
        return named

    def features(self) -> list[tuple[int, list[tuple[str, str]]]]:
        """(playlist, static fields read next) for each "feature" entry in this class's code."""
        found = []
        for code in self.methods.values():
            for index, (op, arg) in enumerate(code):
                if op not in (_LDC, _LDC_W) or arg != _FEATURE:
                    continue
                playlist = next((value for value in
                                 (_int_pushed(o, a) for o, a in reversed(code[max(0, index - 3):index]))
                                 if value is not None), None)
                fields = [a for o, a in code[index + 1:index + 10] if o == _GETSTATIC and a]
                if playlist is not None and fields:
                    found.append((playlist, fields))
        return found

    def records(self) -> list[tuple[int, list[tuple[str, str]]]]:
        """(playlist, static fields read next) for each playlist number this class's code pushes.

        The fields are those read before the next call or playlist number. An
        entry with text in it (a tag word) is not a record.
        """
        found = []
        for code in self.methods.values():
            for index, (op, arg) in enumerate(code):
                playlist = _int_pushed(op, arg)
                if playlist is None or playlist < _MIN_RECORD_PLAYLIST:
                    continue
                fields = []
                for later_op, later_arg in code[index + 1:index + 1 + _RECORD_SPAN]:
                    pushed = _int_pushed(later_op, later_arg)
                    if later_op in _INVOKES or (pushed is not None and pushed >= _MIN_RECORD_PLAYLIST):
                        break
                    if later_op in (_LDC, _LDC_W) and isinstance(later_arg, str):
                        fields = []  # a tagged entry, as in Toy Story's table: not a bare record
                        break
                    if later_op == _GETSTATIC and later_arg:
                        fields.append(later_arg)
                if fields:
                    found.append((playlist, fields))
        return found

    def _read_pool(self, pos):
        data = self._data
        count = struct.unpack(">H", data[pos:pos + 2])[0]
        pos += 2
        while len(self._pool) < count:
            tag = data[pos]
            if tag == 1:
                length = struct.unpack(">H", data[pos + 1:pos + 3])[0]
                self._pool.append(("utf8", data[pos + 3:pos + 3 + length].decode("utf-8", "replace")))
                pos += 3 + length
            elif tag == 3:
                self._pool.append(("int", struct.unpack(">i", data[pos + 1:pos + 5])[0]))
                pos += 5
            elif tag == 4:
                self._pool.append(("float", None))
                pos += 5
            elif tag in (5, 6):
                self._pool += [("wide", None), None]
                pos += 9
            elif tag in (7, 8, 16, 19, 20):
                self._pool.append(({7: "class", 8: "string"}.get(tag, "other"),
                                   struct.unpack(">H", data[pos + 1:pos + 3])[0]))
                pos += 3
            elif tag in (9, 10, 11, 12, 17, 18):
                self._pool.append(({9: "field", 12: "nat"}.get(tag, "other"),
                                   struct.unpack(">HH", data[pos + 1:pos + 5])))
                pos += 5
            elif tag == 15:
                self._pool.append(("other", None))
                pos += 4
            else:
                raise ValueError(f"unknown constant tag {tag}")
        return pos

    def _utf8(self, index):
        kind, value = self._pool[index]
        if kind != "utf8":
            raise ValueError("not text")
        return value

    def _class_name(self, index):
        return self._utf8(self._pool[index][1])

    def _constant(self, index):
        """A constant an instruction refers to: text, a number, or a (class, name) field."""
        entry = self._pool[index] if 0 < index < len(self._pool) else None
        if entry is None:
            return None
        kind, value = entry
        if kind == "string":
            return self._utf8(value)
        if kind == "int":
            return value
        if kind == "field":
            name_index = self._pool[value[1]][1][0]
            return (self._class_name(value[0]), self._utf8(name_index))
        return None

    def _skip_members(self, pos):
        data = self._data
        count = struct.unpack(">H", data[pos:pos + 2])[0]
        pos += 2
        for _ in range(count):
            attributes = struct.unpack(">H", data[pos + 6:pos + 8])[0]
            pos += 8
            for _ in range(attributes):
                pos += 6 + struct.unpack(">I", data[pos + 2:pos + 6])[0]
        return pos

    def _read_methods(self, pos):
        data = self._data
        methods = {}
        count = struct.unpack(">H", data[pos:pos + 2])[0]
        pos += 2
        for _ in range(count):
            name = self._utf8(struct.unpack(">H", data[pos + 2:pos + 4])[0])
            attributes = struct.unpack(">H", data[pos + 6:pos + 8])[0]
            pos += 8
            for _ in range(attributes):
                attribute, length = struct.unpack(">HI", data[pos:pos + 6])
                if self._utf8(attribute) == "Code":
                    code_length = struct.unpack(">I", data[pos + 10:pos + 14])[0]
                    methods[name] = self._instructions(data[pos + 14:pos + 14 + code_length])
                pos += 6 + length
        return methods

    def _instructions(self, code):
        """The (opcode, operand) pairs in code, with constants resolved; other operands are None."""
        found = []
        pos = 0
        while pos < len(code):
            op = code[pos]
            arg = None
            if op == _BIPUSH:
                arg = struct.unpack(">b", code[pos + 1:pos + 2])[0]
            elif op == _SIPUSH:
                arg = struct.unpack(">h", code[pos + 1:pos + 3])[0]
            elif op == _LDC:
                arg = self._constant(code[pos + 1])
            elif op in (_LDC_W, _GETSTATIC, _PUTSTATIC):
                arg = self._constant(struct.unpack(">H", code[pos + 1:pos + 3])[0])
            found.append((op, arg))
            pos = _next_instruction(code, pos)
        return found


def _next_instruction(code, pos):
    op = code[pos]
    if op == 0xaa:  # tableswitch
        start = pos + 1 + (-(pos + 1) % 4)
        low, high = struct.unpack(">ii", code[start + 4:start + 12])
        return start + 12 + 4 * (high - low + 1)
    if op == 0xab:  # lookupswitch
        start = pos + 1 + (-(pos + 1) % 4)
        pairs = struct.unpack(">i", code[start + 4:start + 8])[0]
        return start + 8 + 8 * pairs
    if op == 0xc4:  # wide
        return pos + (6 if code[pos + 1] == 0x84 else 4)
    return pos + 1 + _OPERANDS.get(op, 0)


def _int_pushed(op, arg):
    """The number an instruction pushes, or None if it pushes something else."""
    if op in _ICONST:
        return op - 0x03
    if op in (_BIPUSH, _SIPUSH):
        return arg
    if op in (_LDC, _LDC_W) and isinstance(arg, int) and not isinstance(arg, bool):
        return arg
    return None
