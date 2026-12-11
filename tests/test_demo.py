"""Tes kamera demo (gambar di contoh/)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import camera as camera_module  # noqa: E402
import config  # noqa: E402


class TestKameraDemo(unittest.TestCase):
    def daftar(self, enabled, lain):
        cam = camera_module.CameraManager()
        grabber = mock.MagicMock()
        grabber.FilterGraph.return_value.get_input_devices.return_value = lain
        probe = [{"name": n, "backend": "opencv", "cv_index": i} for i, n in enumerate(lain)]
        with mock.patch.object(config, "DEMO_ENABLED", enabled), \
                mock.patch.object(camera_module, "_load_toupcam_sdk", return_value=None), \
                mock.patch.object(cam, "_probe_opencv_indices", return_value=probe), \
                mock.patch.dict(sys.modules, {"pygrabber": mock.MagicMock(), "pygrabber.dshow_graph": grabber}):
            return cam, [c["name"] for c in cam.list_cameras()]

    def test_kapan_muncul(self):
        self.assertEqual(self.daftar(False, ["MiiCam"])[1], ["MiiCam"])
        self.assertEqual(self.daftar(False, [])[1], ["Demo (gambar contoh)"])
        self.assertEqual(self.daftar(True, ["MiiCam"])[1], ["Demo (gambar contoh)", "MiiCam"])

    def test_stream_dan_tidak_beku(self):
        cam, _ = self.daftar(False, [])
        self.assertTrue(cam.open(0)["ok"])
        self.assertTrue(cam.is_connected())
        a = cam.read()
        cam._demo_start -= config.DEMO_SECONDS_PER_IMAGE
        self.assertIsNot(cam.read(), a)
        self.assertIsNotNone(cam.capture())
        self.assertFalse(cam.is_frozen())

    def test_folder_contoh_hilang(self):
        cam, _ = self.daftar(False, [])
        with mock.patch.object(config, "DEMO_DIR", "tidak-ada"):
            self.assertFalse(cam.open(0)["ok"])
        self.assertFalse(cam.is_connected())


if __name__ == "__main__":
    unittest.main()
