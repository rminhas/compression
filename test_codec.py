import sys
import subprocess
import tempfile
import unittest
from pathlib import Path

import arithtext as ac


class ArithmeticTests(unittest.TestCase):
    def test_greeting(self):
        greeting = Path("examples/hello.txt").read_bytes()
        self.assertEqual(greeting, b"Hello, World!")
        self.assertEqual(ac.encode(greeting)[25:].hex(), "281a981064a69565ea8ac0")

    def test_static_cli_round_trip(self):
        cases = [b"", b"x", bytes(range(256))*4, b"e"*8193, "e\u0301\r\n😀".encode()]
        with tempfile.TemporaryDirectory() as tmp:
            src, archive, out = [Path(tmp)/name for name in ("input", "archive", "out")]
            for profile in ["english", "uniform"]:
                for case in cases:
                    src.write_bytes(case)
                    archive.write_bytes(ac.encode(case, profile))
                    subprocess.run([sys.executable, "arithtext.py", "decode", archive, out, "--config", Path("profiles")/profile], check=True)
                    self.assertEqual(out.read_bytes(), case)
                    subprocess.run([sys.executable, "arithtext.py", "encode", src, archive, "--config", Path("profiles")/profile], check=True)
                    self.assertEqual(archive.read_bytes(), ac.encode(case, profile))
                    self.assertEqual(ac.decode(archive.read_bytes(), profile), case)

    def test_invalid(self):
        archive = ac.encode(b"Hello, World!")
        for bad in [archive[:-1], archive + b"x", archive[:25] + bytes(11)]:
            with self.assertRaises(ValueError):
                ac.decode(bad)
        with self.assertRaises(ValueError):
            ac.decode(archive, "uniform")

    def test_ab_trace(self):
        table = [0, 3, 4]
        payload = ac.encode_symbols([(table, 0), (table, 1)])
        self.assertEqual(list(ac.decode_symbols(payload, [table]*2)), [0, 1])
