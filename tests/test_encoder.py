import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from encoder import SAMPLE_SECONDS, SAMPLES, EncodeFailed, Encoder  # noqa: E402
from tests.fakes import FakeTool, handbrake_that_finishes, handbrake_writing  # noqa: E402


class EncodeTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.rip = self.folder / "title_t00.mkv"
        self.output = self.folder / "Movie" / "Movie - 2160p.mkv"

    def test_each_format_uses_its_preset_and_the_chosen_encoder(self):
        handbrake = FakeTool(handbrake_that_finishes)
        encoder = Encoder(handbrake, "nvenc_h265_10bit")

        encoder.encode(self.rip, self.folder / "a - 2160p.mkv", "4k")
        encoder.encode(self.rip, self.folder / "a - 1080p.mkv", "1080p")

        presets = [args[args.index("-Z") + 1] for args in handbrake.calls]
        encoders = [args[args.index("-e") + 1] for args in handbrake.calls]
        self.assertEqual(presets, ["H.265 MKV 2160p60 4K", "H.265 MKV 1080p30"])
        self.assertEqual(encoders, ["nvenc_h265_10bit", "nvenc_h265_10bit"])

    def test_every_format_copies_the_main_audio_adds_stereo_and_keeps_soft_subtitles(self):
        handbrake = FakeTool(handbrake_that_finishes)
        encoder = Encoder(handbrake, "x265_10bit")

        encoder.encode(self.rip, self.folder / "a - 2160p.mkv", "4k")
        encoder.encode(self.rip, self.folder / "a - 1080p.mkv", "1080p")

        for args in handbrake.calls:
            def option(name):
                return args[args.index(name) + 1]
            # The first English track, or the first track if none is English.
            self.assertEqual(option("--audio-lang-list"), "eng")
            self.assertIn("--first-audio", args)
            # Copied untouched first, then a stereo AAC version of it.
            self.assertEqual(option("-E"), "copy,av_aac")
            self.assertEqual(option("-6"), "none,stereo")
            self.assertEqual(option("--audio-copy-mask"), "truehd,dtshd,eac3,ac3,dts,flac,pcm,aac")
            self.assertEqual(option("--audio-fallback"), "av_aac")
            # Every subtitle track in every language, none burned in.
            self.assertEqual(option("--subtitle-lang-list"), "any")
            self.assertIn("--all-subtitles", args)
            self.assertIn("--subtitle-burned=none", args)

    def test_qsv_decodes_on_the_gpu_without_the_cpu_only_deinterlace_filters(self):
        handbrake = FakeTool(handbrake_that_finishes)

        Encoder(handbrake, "qsv_h265_10bit").encode(self.rip, self.output, "1080p")

        args = handbrake.calls[0]
        self.assertEqual(args[args.index("--enable-hw-decoding") + 1], "qsv")
        self.assertIn("--no-comb-detect", args)
        self.assertIn("--no-decomb", args)

    def test_qsv_that_cannot_decode_on_the_gpu_encodes_again_with_software_decoding(self):
        def handbrake_without_qsv_decoding(args):
            if "--enable-hw-decoding" in args:
                return "ERROR: hwaccel: failed to create hwdevice\nEncode failed (error 3).\n"
            return handbrake_that_finishes(args)
        handbrake = FakeTool(handbrake_without_qsv_decoding)

        encoded = Encoder(handbrake, "qsv_h265_10bit").encode(self.rip, self.output, "1080p")

        self.assertEqual(encoded, self.output)
        self.assertEqual(len(handbrake.calls), 2)
        retry = handbrake.calls[1]
        self.assertNotIn("--enable-hw-decoding", retry)
        self.assertIn("--no-comb-detect", retry)
        self.assertIn("--no-decomb", retry)
        # The failed attempt's log is kept beside the Encode's own, which shows it finished.
        folder = self.folder / "Movie"
        self.assertIn("failed to create hwdevice",
                      (folder / "Movie - 2160p.qsv-decoding.log").read_text(encoding="utf-8"))
        self.assertIn("Encode done!", (folder / "Movie - 2160p.log").read_text(encoding="utf-8"))

    def test_qsv_that_fails_for_another_reason_is_not_encoded_again(self):
        handbrake = FakeTool(lambda args: "Encode failed (error 3).\n")

        with self.assertRaises(EncodeFailed) as failed:
            Encoder(handbrake, "qsv_h265_10bit").encode(self.rip, self.output, "1080p")

        self.assertEqual(len(handbrake.calls), 1)
        self.assertEqual(failed.exception.log, self.folder / "Movie" / "Movie - 2160p.log")

    def test_nvenc_and_x265_keep_software_decoding_and_the_preset_filters(self):
        for video_encoder in ["nvenc_h265_10bit", "x265_10bit"]:
            handbrake = FakeTool(handbrake_that_finishes)

            Encoder(handbrake, video_encoder).encode(self.rip, self.folder / video_encoder, "1080p")

            args = handbrake.calls[0]
            for option in ["--enable-hw-decoding", "--no-comb-detect", "--no-decomb"]:
                self.assertNotIn(option, args)

    def test_encode_reads_the_rip_and_writes_the_output_folder(self):
        handbrake = FakeTool(handbrake_that_finishes)

        encoded = Encoder(handbrake, "x265_10bit").encode(self.rip, self.output, "4k")

        self.assertEqual(encoded, self.output)
        args = handbrake.calls[0]
        self.assertEqual(args[args.index("-i") + 1], str(self.rip))
        self.assertTrue(self.output.is_file())

    def test_an_encode_that_does_not_finish_raises_with_the_log(self):
        handbrake = FakeTool(lambda args: "Encode failed (error 3).\n")

        with self.assertRaises(EncodeFailed) as failed:
            Encoder(handbrake, "x265_10bit").encode(self.rip, self.output, "4k")

        self.assertEqual(failed.exception.log, self.folder / "Movie" / "Movie - 2160p.log")

    def test_a_finished_encode_is_not_encoded_again(self):
        Encoder(FakeTool(handbrake_that_finishes), "x265_10bit").encode(self.rip, self.output, "4k")
        again = FakeTool(handbrake_that_finishes)

        Encoder(again, "x265_10bit").encode(self.rip, self.output, "4k")

        self.assertEqual(again.calls, [])

    def test_an_output_left_by_an_interrupted_encode_is_encoded_again(self):
        self.output.parent.mkdir()
        self.output.write_text("partial", encoding="utf-8")
        handbrake = FakeTool(handbrake_that_finishes)

        Encoder(handbrake, "x265_10bit").encode(self.rip, self.output, "4k")

        self.assertEqual(len(handbrake.calls), 1)

    def test_unknown_encoder_or_format_is_refused(self):
        with self.assertRaises(ValueError):
            Encoder(FakeTool(handbrake_that_finishes), "vce_h265")
        with self.assertRaises(ValueError):
            Encoder(FakeTool(handbrake_that_finishes), "x265_10bit").encode(
                self.rip, self.output, "720p")  # pyright: ignore[reportArgumentType]


if __name__ == "__main__":
    unittest.main()


class EstimateTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.rip = self.folder / "title_t00.mkv"

    def test_clips_spread_through_the_rip_are_encoded_like_the_full_encode(self):
        handbrake = FakeTool(handbrake_writing(1000))

        Encoder(handbrake, "qsv_h265_10bit").estimate(self.rip, "4k", 6000)

        self.assertEqual(len(handbrake.calls), SAMPLES)
        starts = [args[args.index("--start-at") + 1] for args in handbrake.calls]
        self.assertEqual(starts, ["seconds:585", "seconds:1785", "seconds:2985",
                                  "seconds:4185", "seconds:5385"])
        for args in handbrake.calls:
            self.assertEqual(args[args.index("--stop-at") + 1], f"seconds:{SAMPLE_SECONDS}")
            self.assertEqual(args[args.index("-Z") + 1], "H.265 MKV 2160p60 4K")
            self.assertIn("--enable-hw-decoding", args)
            self.assertIn("--audio-copy-mask", args)

    def test_the_clips_bytes_a_second_scale_up_to_the_whole_length(self):
        estimate = Encoder(FakeTool(handbrake_writing(1000)), "x265_10bit").estimate(self.rip, "1080p", 6000)

        self.assertEqual(estimate, 6_000_000)

    def test_the_clips_are_encoded_beside_the_rip_in_a_folder_jellyfin_does_not_read_as_extras(self):
        folders = []

        def handbrake(args):
            folders.append(Path(args[args.index("-o") + 1]).parent)
            return handbrake_writing(1000)(args)

        Encoder(FakeTool(handbrake), "x265_10bit").estimate(self.rip, "1080p", 6000)

        self.assertEqual(set(folders), {self.folder / "size-estimate"})

    def test_the_clips_folder_is_deleted_once_the_estimate_is_made(self):
        Encoder(FakeTool(handbrake_writing(1000)), "x265_10bit").estimate(self.rip, "1080p", 6000)

        self.assertEqual(list(self.folder.iterdir()), [])

    def test_a_title_too_short_for_full_clips_gets_shorter_ones(self):
        handbrake = FakeTool(handbrake_writing(1000))

        estimate = Encoder(handbrake, "x265_10bit").estimate(self.rip, "1080p", 100)

        self.assertEqual({args[args.index("--stop-at") + 1] for args in handbrake.calls}, {"seconds:20"})
        self.assertEqual(estimate, 100_000)

    def test_a_clip_that_does_not_encode_raises_with_its_log(self):
        with self.assertRaises(EncodeFailed) as failed:
            Encoder(FakeTool(lambda args: "Encode failed\n"), "x265_10bit").estimate(self.rip, "4k", 6000)

        self.assertEqual(failed.exception.log, self.folder / "size-estimate" / "title_t00 - 4k - 1.log")

    def test_a_clip_left_by_a_failed_encode_is_deleted_and_its_log_kept(self):
        def handbrake(args):
            handbrake_writing(1000)(args)
            return "Encode failed\n"

        with self.assertRaises(EncodeFailed):
            Encoder(FakeTool(handbrake), "x265_10bit").estimate(self.rip, "4k", 6000)

        self.assertEqual([path.name for path in (self.folder / "size-estimate").iterdir()],
                         ["title_t00 - 4k - 1.log"])
