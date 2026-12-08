# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0

import pathlib
import tarfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
OLD = (b"adityagairola23",)


class Packages(unittest.TestCase):
    def test_no_package_names_an_old_image_account(self):
        bad = []
        for t in sorted(ROOT.glob("charts/*/charts/*.tgz")):
            with tarfile.open(t) as tf:
                for m in tf.getmembers():
                    f = tf.extractfile(m) if m.isfile() else None
                    if f and any(o in f.read() for o in OLD):
                        bad.append(f"{t.relative_to(ROOT)}:{m.name}")
        self.assertEqual(bad, [], "rebuild with helm dependency update: " + ", ".join(bad))


if __name__ == "__main__":
    unittest.main()
