"""检查实际交付内容，测试过程中不落盘发布包。"""
import io
import subprocess
import sys
import unittest
import zipfile

from package_release import ROOT, build


class ReleaseTests(unittest.TestCase):
    def test_reproducible_archive(self):
        data = build()
        self.assertEqual(data, build())
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            self.assertIsNone(archive.testzip())
            names = archive.namelist()
            self.assertEqual(len(names), len(set(names)))
            for name in names:
                self.assertTrue(name.startswith("weizhuo/"))
                relative = name.removeprefix("weizhuo/")
                self.assertTrue(
                    "/" not in relative or relative == ".github/workflows/checks.yml",
                    relative,
                )
                self.assertNotIn(relative, ("local_session.py", "启动本机智囊团.cmd"))
                self.assertFalse(relative.startswith(".env"))
            for required in ("LICENSE", "README.md", "README.en.md", "index.html", "app.css", "app.js",
                             "server.py", "model_client.py", ".github/workflows/checks.yml"):
                self.assertIn("weizhuo/" + required, names)

    def test_runtime_modules_are_packaged(self):
        # 新进程避免其他测试预先导入实验入口，关闭第三方包及用户路径。
        probe = """
from pathlib import Path
import sys

root = Path.cwd()
sys.path.insert(0, str(root))
import server

assert "model_client" in sys.modules
assert "benchmark" not in sys.modules
for module in tuple(sys.modules.values()):
    filename = getattr(module, "__file__", None)
    if filename and Path(filename).resolve().is_relative_to(root):
        print(Path(filename).resolve().relative_to(root).as_posix())
"""
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-X", "utf8", "-c", probe],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        modules = set(result.stdout.splitlines())
        self.assertIn("server.py", modules)
        with zipfile.ZipFile(io.BytesIO(build())) as archive:
            for name in modules:
                self.assertIn("weizhuo/" + name, archive.namelist())
