"""成员目录只做本机测试，不访问真实模型和私人偏好。"""
import unittest
from pathlib import Path
from unittest.mock import patch

import server
from engine import Council
from member_directory import DEMO, Directory
from providers import D, G, P, Rejected


class DirectoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.directory = Directory()
        for name, value in (("directory", self.directory), ("room", Council({})),
                            ("serving", False)):
            guard = patch.object(server, name, value)
            guard.start()
            self.addCleanup(guard.stop)
        self.req = dict(op="quote", mode="live", pair="deepseek", text="讨论", fen=50)

    async def test_public(self):
        result = await server.dispatch(dict(op="directory"))
        self.assertEqual(len(result["items"]), 4)
        for item in result["items"]:
            self.assertFalse(any(item["permissions"].values()))
            self.assertNotIn("keys", item)
            self.assertEqual(item["pricing"], "unknown" if item["client"] in ("acp-stdio","codex-cli") else "metered")

    def test_stale_and_invalid(self):
        self.directory.save(["meter:" + D], [])
        for disabled, previous in (([], []), (["未知"], ["meter:" + D])):
            with self.assertRaises(Rejected):
                self.directory.save(disabled, previous)
        self.assertEqual(self.directory.disabled, {"meter:" + D})

    def test_reload(self):
        with patch.object(Path, "exists", return_value=False):
            directory = Directory("reports")
        with patch.object(Path, "mkdir"), patch.object(Path, "write_text") as write, \
                patch.object(Path, "replace") as commit:
            directory.save(["meter:" + P], [])
            commit.assert_called_once_with(directory.path)
        with patch.object(Path, "exists", return_value=True), \
                patch.object(Path, "read_text", return_value=write.call_args.args[0]):
            self.assertEqual(Directory("reports").disabled, directory.disabled)

    def test_corrupt_settings(self):
        with patch.object(Path, "exists", return_value=True), \
                patch.object(Path, "read_text", return_value="{"):
            directory = Directory("reports")
        self.assertTrue(directory.warning)
        with self.assertRaises(Rejected):
            directory.require([D])

    async def test_recheck_before_credentials(self):
        quote = await server.dispatch(self.req)
        self.directory.save(["meter:" + P], [])
        with patch.object(server, "credentials") as keys, self.assertRaises(Rejected):
            await server.dispatch(dict(self.req, op="start", confirm=True,
                                       token=quote["token"], expires=quote["expires"]))
        keys.assert_not_called()
        economy = await server.dispatch(dict(self.req, tier="economy"))
        self.assertEqual(economy["models"], (D,))

    async def test_disabled_backup(self):
        self.directory.save(["meter:" + P], [])
        with self.assertRaises(Rejected):
            await server.dispatch(dict(self.req, pair="mixed"))
        with self.assertRaises(Rejected):
            await server.dispatch(dict(self.req, pair="mixed", fallback=True))

    async def test_legacy_demo_rejected(self):
        for mode in ("demo", None):
            with self.assertRaises(Rejected):
                await server.dispatch(dict(op="start", text="测试", mode=mode))
        self.assertFalse(server.room.active)

    async def test_preserve_meeting(self):
        current = Council(dict.fromkeys((P, D)))
        current.phase = "等你继续"
        with patch.object(server, "room", current):
            await server.dispatch(dict(op="save_directory", previous=[], disabled=["meter:" + P]))
            self.assertEqual(list(current.members), [P, D])
            self.assertTrue(current.active)

    def test_legacy_preferences(self):
        with patch.object(Path, "exists", return_value=True), patch.object(
            Path, "read_text", return_value='{"disabled":["local:模拟甲","meter:' + D + '"]}'
        ):
            self.assertEqual(Directory("reports").disabled, {"meter:" + D})
