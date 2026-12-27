"""The three copies of the movie on the Toy Story (1995) Blu-ray, as makemkvcon listed them.

The disc's menu tags 00150 English, 00337 Canadian French and 00338 Latin Spanish.
The English copy is 23 seconds shorter: its title card and credits are shorter.
"""

from disc import DiscTitle


def _copy(number, duration, size_bytes, playlist, segments):
    return DiscTitle(number=number, file_name=f"Toy Story_t{number:02d}.mkv", duration=duration,
                     chapters=30, size="19.5 GB", playlist=playlist, segments=segments,
                     size_bytes=size_bytes)


ENGLISH = _copy(9, "1:21:04", 21006041088, "00150.mpls",
                "66,405,401,406,402,407,403,408,404,409,410")
FRENCH = _copy(17, "1:21:27", 21020663808, "00337.mpls",
               "66,504,401,506,402,508,403,510,404,512,538,540")
SPANISH = _copy(18, "1:21:27", 21020024832, "00338.mpls",
                "66,505,401,507,402,509,403,511,404,513,539,541")
EXTRA = DiscTitle(number=3, file_name="Toy Story_t03.mkv", duration="0:07:36", chapters=4,
                  size="1.0 GB", playlist="00244.mpls", segments="430", size_bytes=1110429696)
TITLES = [EXTRA, ENGLISH, FRENCH, SPANISH]
# What the disc's menu says, as disc_menu.feature_languages returns it.
LANGUAGES = {"00150.mpls": "English", "00337.mpls": "Canadian French",
             "00338.mpls": "Latin Spanish"}
