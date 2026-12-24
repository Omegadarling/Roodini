"""An older download is opened beside a newer Roodini, which runs with a Python of its own."""
import sys
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent)]
import test_starter as ts  # noqa: E402

Base = type("Base", (ts.Starter,), {n: None for n in dir(ts.Starter) if n.startswith("test_")})
del ts.Starter


class Older(Base):
    def test_the_python_of_a_newer_roodini_stays(self):
        for version, stays in (("99.0.0", True), ("9.8.7", False), ("9.8.6", False), ("9.10.0", True)):
            with self.subTest(version):
                self.assert_opens(self.download(f"first {version}"))
                mark = next(self.runtime.glob("roodini-runtime-*.txt"))
                mark.rename(mark.with_name("roodini-runtime-3.99.0-99.0.0.txt"))  # as another version of Roodini names it
                (self.runtime / "of the one that is installed").write_text("x")
                package = self.home / "app" / "roodini_photocraft"
                package.mkdir(parents=True, exist_ok=True)
                (package / "__init__.py").write_text(f'"""Roodini"""\n\n__version__ = "{version}"\n', encoding="utf-8")
                window, _out = self.assert_opens(self.download(f"second {version}"))
                self.assertEqual((self.runtime / "of the one that is installed").exists(), stays)
                self.assertEqual(Path(window["exe"]).parent, self.runtime)
                self.assertFalse((self.home / "runtime.new").exists())


if __name__ == "__main__":
    unittest.main()
