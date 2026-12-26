"""Encoder: encode a Rip at one Format with HandBrakeCLI.

The only dependency is ``run(args, log)``, which runs HandBrakeCLI with ``args``
and writes everything it prints to the file ``log`` (see ``tool_run.tool``).
Each encode's log sits next to its output, with ``.log`` in place of ``.mkv``.
"""

import shutil
from pathlib import Path

from library_layout import Format
from tool_run import Run

# HandBrake video encoders --encoder accepts: Intel QSV (the default), NVIDIA NVENC, and software x265.
ENCODERS = ["qsv_h265_10bit", "nvenc_h265_10bit", "x265_10bit"]

# The HandBrake preset each Format is encoded with.
PRESETS = {"4k": "H.265 MKV 2160p60 4K", "1080p": "H.265 MKV 1080p30"}

# Audio and subtitle options given on top of either preset, whose own keep only
# the first audio track, downmixed to stereo AAC, and burn in forced subtitles.
#
# Audio: two tracks, both from the main track, which is the first English one,
# or the first track if none is English (HandBrake falls back to it). The first
# is copied untouched (TrueHD Atmos, DTS-HD, LPCM...) and is the default; a codec the
# mask leaves out becomes AAC. The second is a stereo AAC version of it, for
# players that can't play surround. Commentary and dubs are dropped.
#
# Subtitles: every track in every language, as soft tracks. Nothing is burned
# in, so the preset's foreign audio search adds the forced subtitles it finds as
# a soft track of their own, set to show forced lines only and made default.
AUDIO_AND_SUBTITLES = [
    "--audio-lang-list", "eng", "--first-audio",
    "-E", "copy,av_aac", "-6", "none,stereo",
    "--audio-copy-mask", "truehd,dtshd,eac3,ac3,dts,flac,pcm,aac", "--audio-fallback", "av_aac",
    "--subtitle-lang-list", "any", "--all-subtitles", "--subtitle-burned=none",
]


# Options given to a QSV encode to keep the whole job on the GPU. HandBrake falls
# back to decoding, filtering and scaling on the CPU, with each frame copied to
# and from the GPU, unless the video is decoded on the GPU and every filter can
# run there. Both presets turn on Comb Detect and Decomb, which run only on the
# CPU and do nothing for progressive Blu-ray and UHD sources.
QSV_WITHOUT_CPU_FILTERS = ["--no-comb-detect", "--no-decomb"]
QSV_DECODING = ["--enable-hw-decoding", "qsv"]

# The folder beside the Rips that estimate() encodes its clips into. Not
# "samples", which Jellyfin reads as a folder of extras.
ESTIMATE_FOLDER = "size-estimate"

# estimate() encodes this many clips of the Rip, SAMPLE_SECONDS long each and
# spread evenly through it, to see how many bytes a second the Format takes.
SAMPLES = 5
SAMPLE_SECONDS = 30


class EncodeFailed(Exception):
    """HandBrakeCLI did not report a finished encode. Details are in ``log``."""

    def __init__(self, output: Path, log: Path):
        super().__init__(f"{output} did not encode; see {log}")
        self.output = output
        self.log = log


class Encoder:
    def __init__(self, run: Run, video_encoder: str):
        if video_encoder not in ENCODERS:
            raise ValueError(f"Unknown encoder: {video_encoder!r}")
        self._run = run
        self._video_encoder = video_encoder

    def encode(self, rip: Path, output: Path, format: Format) -> Path:
        """Encode rip at format to output and return output.

        An output whose earlier log shows a finished encode is kept instead of
        encoded again. Raises EncodeFailed if HandBrakeCLI doesn't finish.

        A QSV encode is first tried with the video decoded on the GPU. Some
        systems can't (HandBrake 1.11 on a Skylake GPU fails to set it up), so
        an encode that fails that way is tried again with software decoding,
        and the failed try's log is kept with ``.qsv-decoding.log`` at the end.
        """
        if format not in PRESETS:
            raise ValueError(f"Unknown format: {format!r}")
        if self.is_encoded(output):
            return output
        return self._handbrake(rip, output, format, [])

    def is_encoded(self, output: Path) -> bool:
        """Whether an earlier encode() to output finished, so encode() won't encode it again."""
        return output.is_file() and _encode_done(output.with_suffix(".log"))

    def estimate(self, rip: Path, format: Format, seconds: int) -> int:
        """About how many bytes encoding the seconds-long rip at format will write.

        Encodes SAMPLES short clips spread through the rip, exactly as encode()
        would, and scales their size up to the whole length; the audio in the
        clips is copied or converted as in the full encode, so it's counted too.
        The clips and their logs go in an ESTIMATE_FOLDER beside the rip, which
        is deleted once the estimate is made. Raises EncodeFailed if a clip
        doesn't encode; the folder then keeps only the logs, for the failed one's.
        """
        if format not in PRESETS:
            raise ValueError(f"Unknown format: {format!r}")
        length = max(1, min(SAMPLE_SECONDS, seconds // SAMPLES))
        folder = rip.parent / ESTIMATE_FOLDER
        written = 0
        for n in range(SAMPLES):
            # The middle of each of SAMPLES equal stretches of the rip.
            start = max(0, seconds * (2 * n + 1) // (2 * SAMPLES) - length // 2)
            clip = folder / f"{rip.stem} - {format} - {n + 1}.mkv"
            try:
                self._handbrake(rip, clip, format,
                                ["--start-at", f"seconds:{start}", "--stop-at", f"seconds:{length}"])
                written += clip.stat().st_size
            finally:
                clip.unlink(missing_ok=True)
        shutil.rmtree(folder)
        return written * seconds // (SAMPLES * length)

    def _handbrake(self, rip: Path, output: Path, format: Format, extra: list[str]) -> Path:
        """Run HandBrakeCLI to encode rip at format to output, with extra options; see encode()."""
        log = output.with_suffix(".log")
        output.parent.mkdir(parents=True, exist_ok=True)

        def handbrake(options: list[str]) -> bool:
            self._run(["-Z", PRESETS[format], "-e", self._video_encoder, *options, *extra,
                       *AUDIO_AND_SUBTITLES, "-i", str(rip), "-o", str(output)], log)
            return _encode_done(log) and output.is_file()

        if self._video_encoder.startswith("qsv"):
            done = handbrake([*QSV_WITHOUT_CPU_FILTERS, *QSV_DECODING])
            if not done and _qsv_decoding_not_set_up(log):
                log.replace(output.with_suffix(".qsv-decoding.log"))
                done = handbrake(QSV_WITHOUT_CPU_FILTERS)
        else:
            done = handbrake([])
        if not done:
            raise EncodeFailed(output, log)
        return output


def _encode_done(log: Path) -> bool:
    if not log.is_file():
        return False
    return "Encode done!" in log.read_text(encoding="utf-8", errors="replace")


def _qsv_decoding_not_set_up(log: Path) -> bool:
    """Whether HandBrakeCLI failed to set up hardware decoding, which it reports before encoding a frame."""
    return "failed to create hwdevice" in log.read_text(encoding="utf-8", errors="replace")
