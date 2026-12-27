"""Small stand-ins for a Blu-ray's menu files, built byte by byte for disc_menu's tests.

Real discs' menu files are the studios' code, so they can't be in the repo.
These hold just the shapes disc_menu looks for: an index.bdmv saying which
objects are Java programs, and Java class files with a language class and a
table of playlists, written as Disney's menus write them.
"""

import io
import struct
import zipfile
from pathlib import Path

HDMV, BDJ = 0x40, 0x80


def index_bdmv(first_play=HDMV, top_menu=BDJ, titles=(HDMV,)):
    """An index.bdmv whose First Play, top menu and titles are commands (HDMV) or Java (BDJ)."""
    start = 0x28
    objects = struct.pack(">B11x", first_play) + struct.pack(">B11x", top_menu)
    objects += struct.pack(">H", len(titles)) + b"".join(struct.pack(">B11x", kind) for kind in titles)
    header = b"INDX0200" + struct.pack(">II", start, 0)
    return header.ljust(start, b"\0") + struct.pack(">I", len(objects)) + objects


class ClassFile:
    """Builds a Java class file holding static initializer code and the constants it uses."""

    def __init__(self, name):
        self.name = name
        self._pool: list[bytes] = []
        self._indexes: dict[tuple, int] = {}
        self._this = self.cls(name)
        self._super = self.cls("java/lang/Object")
        self._methods: list[bytes] = []

    def _add(self, key, entry):
        if key not in self._indexes:
            self._pool.append(entry)
            self._indexes[key] = len(self._pool)
        return self._indexes[key]

    def utf8(self, text):
        raw = text.encode()
        return self._add(("utf8", text), b"\x01" + struct.pack(">H", len(raw)) + raw)

    def cls(self, name):
        return self._add(("class", name), b"\x07" + struct.pack(">H", self.utf8(name)))

    def string(self, text):
        return self._add(("string", text), b"\x08" + struct.pack(">H", self.utf8(text)))

    def _member(self, tag, owner, name, descriptor):
        nat = self._add(("nat", name, descriptor),
                        b"\x0c" + struct.pack(">HH", self.utf8(name), self.utf8(descriptor)))
        return self._add((tag, owner, name, descriptor),
                         bytes([tag]) + struct.pack(">HH", self.cls(owner), nat))

    def field(self, owner, name, descriptor):
        return self._member(9, owner, name, descriptor)

    def method_ref(self, owner, name, descriptor):
        return self._member(10, owner, name, descriptor)

    def static_init(self, code):
        """Adds <clinit> with code (the instructions, ending with a return added here)."""
        body = code + b"\xb1"
        attribute = struct.pack(">HHI", 8, 0, len(body)) + body + struct.pack(">HH", 0, 0)
        self._methods.append(struct.pack(">HHHH", 0x0008, self.utf8("<clinit>"), self.utf8("()V"), 1)
                             + struct.pack(">HI", self.utf8("Code"), len(attribute)) + attribute)

    def bytes(self):
        pool = b"".join(self._pool)
        return (b"\xca\xfe\xba\xbe" + struct.pack(">HHH", 0, 50, len(self._pool) + 1) + pool
                + struct.pack(">HHHHH", 0x0021, self._this, self._super, 0, 0)
                + struct.pack(">H", len(self._methods)) + b"".join(self._methods) + struct.pack(">H", 0))


def ldc(index):
    return b"\x13" + struct.pack(">H", index)


def sipush(value):
    return b"\x11" + struct.pack(">h", value)


def getstatic(index):
    return b"\xb2" + struct.pack(">H", index)


def putstatic(index):
    return b"\xb3" + struct.pack(">H", index)


def new(index):
    return b"\xbb" + struct.pack(">H", index) + b"\x59"  # new, dup


def invokespecial(index):
    return b"\xb7" + struct.pack(">H", index)


POP = b"\x57"


def language_class(name, languages):
    """A class whose initializer makes one static field per language name: {"a": "English"}."""
    built = ClassFile(name)
    init = built.method_ref(name, "<init>", "(Ljava/lang/String;)V")
    code = b""
    for field, language in languages.items():
        code += (new(built.cls(name)) + ldc(built.string(language)) + invokespecial(init)
                 + putstatic(built.field(name, field, f"L{name};")))
    built.static_init(code)
    return built.bytes()


def playlist_table(name, entries, language_class_name, tag="feature", decoy="bg"):
    """A class whose initializer lists playlists as Disney's menus do.

    entries are (playlist, language field) pairs. Each entry reads a field of
    decoy before the language, as Toy Story's table does.
    """
    built = ClassFile(name)
    init = built.method_ref("ac", "<init>", "(ILjava/lang/String;Lbg;L%s;)V" % language_class_name)
    code = b""
    for playlist, field in entries:
        code += (new(built.cls("ac")) + sipush(playlist) + ldc(built.string(tag))
                 + getstatic(built.field(decoy, "a", f"L{decoy};"))
                 + getstatic(built.field(language_class_name, field, f"L{language_class_name};"))
                 + invokespecial(init) + POP)
    built.static_init(code)
    return built.bytes()


def playlist_records(name, entries, language_class_name, decoy="ca"):
    """A class whose initializer lists playlists as Toy Story 4's menu does, with no tag word.

    entries are (playlist, kind, language field): each record is the playlist
    number, a small number for its kind (1 is the movie there), a field of decoy,
    a long, then the language.
    """
    built = ClassFile(name)
    init = built.method_ref("am", "<init>", "(IBLca;JL%s;)V" % language_class_name)
    code = b""
    for playlist, kind, field in entries:
        code += (new(built.cls("am")) + sipush(playlist) + bytes([0x03 + kind])
                 + getstatic(built.field(decoy, "a", f"L{decoy};")) + b"\x09"  # lconst_0
                 + getstatic(built.field(language_class_name, field, f"L{language_class_name};"))
                 + invokespecial(init) + POP)
    built.static_init(code)
    return built.bytes()


def stream_records(name, entries, language_class_name):
    """A class listing audio streams as (stream number, language field), as Toy Story 4's menu does."""
    built = ClassFile(name)
    init = built.method_ref("kc", "<init>", "(IL%s;)V" % language_class_name)
    code = b""
    for stream, field in entries:
        code += (new(built.cls("kc")) + bytes([0x03 + stream])
                 + getstatic(built.field(language_class_name, field, f"L{language_class_name};"))
                 + invokespecial(init) + POP)
    built.static_init(code)
    return built.bytes()


def jar(classes):
    """A jar (zip) holding classes: {"az.class": bytes}."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, data in classes.items():
            archive.writestr(name, data)
    return out.getvalue()


def write_disc(root: Path, index=None, jars=None, playlists=()):
    """Writes BDMV/index.bdmv, BDMV/JAR/<name> and empty BDMV/PLAYLIST files under root; returns root.

    A name may hold folders, as in "00001/Playlist.prp". playlists are numbers, such as 800.
    """
    (root / "BDMV" / "JAR").mkdir(parents=True)
    (root / "BDMV" / "PLAYLIST").mkdir()
    for playlist in playlists:
        (root / "BDMV" / "PLAYLIST" / f"{playlist:05d}.mpls").write_bytes(b"")
    (root / "BDMV" / "index.bdmv").write_bytes(index_bdmv() if index is None else index)
    for name, data in (jars or {}).items():
        path = root / "BDMV" / "JAR" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return root
