"""Run with the isolated runtime from the root of the skill."""

import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageCms, PngImagePlugin

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import engine
import evidence
from png_copy import collect


class CopyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.out = self.root / "副本"
        self.src = self.root / "测试.png"
        self.photo = Image.new("RGB", (48, 64), (111, 52, 81))

    def test_metadata(self):
        meta = PngImagePlugin.PngInfo()
        meta.add_text("AIGC", '{"ContentProducer":"test"}', zip=True)
        meta.add_itxt("workflow", "私人测试", zip=True)
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        self.photo.save(self.src, pnginfo=meta, icc_profile=icc)
        r = engine.process(self.src)
        self.assertFalse(self.out.exists())
        self.assertIn("AIGC/TC260 线索", r["signals"])
        self.assertIn("生成参数或工作流字段", r["signals"])
        r = engine.process(self.src, self.out)
        self.assertEqual(r["output_signals"], [])
        with Image.open(r["output"]) as im:
            self.assertEqual(im.info["icc_profile"], icc)

    def test_palette_and_alpha(self):
        for mode in ["RGBA", "P", "I;16"]:
            with self.subTest(mode=mode):
                im = Image.new(mode, (18, 15))
                if mode == "P":
                    im.putpalette([0, 33, 255, 255, 2, 3])
                    im.info["transparency"] = 0
                im.save(self.src)
                r = engine.process(self.src, self.out / mode)
                self.assertTrue(r["idat_identical"])
                self.assertEqual(r["decoded_sha256"], r["output_decoded_sha256"])

    def test_multiframe(self):
        other = Image.new("RGB", self.photo.size, (10, 40, 100))
        self.photo.save(
            self.src, save_all=True, append_images=[other], duration=120, loop=0
        )
        r = engine.process(self.src, self.out)
        self.assertEqual(r["output_frames"], 2)
        self.assertTrue(r["output_apng"])

    def test_orientation(self):
        exif = Image.Exif()
        exif[274] = 6
        exif[270] = "Private test"
        for suffix in ["jpg", "webp", "heic", "png"]:
            with self.subTest(suffix=suffix):
                src = self.src.with_suffix("." + suffix)
                self.photo.save(src, exif=exif)
                r = engine.process(src, self.out)
                self.assertEqual(r["technical"]["IFD0:Orientation"], 6)
                self.assertEqual(r["output_compressed_sha256"], r["compressed_sha256"])
                with Image.open(r["output"]) as im:
                    self.assertNotIn(270, im.getexif())

    def test_reuse_collision_and_folder(self):
        self.photo.save(self.src)
        original = self.src.read_bytes()
        r = engine.process(self.src, self.out)
        self.assertEqual(
            list(collect([self.root], self.out)),
            [(self.src, self.out / self.root.name)],
        )
        self.assertTrue(engine.process(self.src, self.out, r)["resumed"])
        other = Path(r["output"])
        other.write_bytes(b"existing file")
        with self.assertRaises(FileExistsError):
            engine.process(self.src, self.out, r)
        self.assertEqual(other.read_bytes(), b"existing file")
        self.assertEqual(original, self.src.read_bytes())

    def test_invalid_and_trailing(self):
        self.photo.save(self.src)
        data = self.src.read_bytes()
        for bad in (data[:-3], data[:-1] + b"X", data + b"unknown"):
            self.src.write_bytes(bad)
            with self.assertRaises(ValueError):
                engine.process(self.src, self.out)
        self.assertFalse(self.out.exists())

    def test_names(self):
        fields = [{"label": "c2pa.actions", "data": {"model_name": "模型 A 5.5"}}]
        store = {"active_manifest": "a", "manifests": {"a": {"assertions": fields}}}
        self.assertEqual(evidence.summarize(store)["models"], ["模型 A 5.5"])


if __name__ == "__main__":
    unittest.main()
