#!/usr/bin/env python3
"""
Extended integration and unit tests for Coding Harness AI (Phases 0-5).

Complements `tests/run.py` without modifying any upstream test cases.
Run from repository root:
    python tests/test_integration.py
"""

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

from framework import Ctx, all_text, load_command, tool_result_for  # noqa: E402
from harness.config import HarnessConfig  # noqa: E402
from harness.context import _safe_mid_loop_cut_index  # noqa: E402
from harness.permissions import PermissionManager  # noqa: E402
from harness.subagents import run_subagent_task  # noqa: E402
from harness.tools import build_toolset, execute_tool  # noqa: E402
from mock_server import error, text, tool_calls  # noqa: E402


class TestHarnessExtended(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.command = load_command()

    def _ctx(self):
        ctx = Ctx(self.command, verbose=False)
        self.addCleanup(ctx.cleanup)
        return ctx

    def test_missing_env_config_exits_nonzero_without_traceback(self):
        ctx = self._ctx()
        ctx.run(["-p", "hi"], [text("ok")], env={"LLM_BASE_URL": "", "LLM_MODEL": ""})
        ctx.finished(expect_success=False)
        self.assertNotEqual(ctx.returncode, 0)
        self.assertIn("error", ctx.output.lower())

    def test_http_400_and_500_handled_cleanly(self):
        for status in (400, 500):
            ctx = self._ctx()
            ctx.run(["-p", "hi"], [error(status, f"Bad {status}")])
            ctx.finished(expect_success=False)
            self.assertNotEqual(ctx.returncode, 0)
            self.assertIn(str(status), ctx.output)

    def test_path_traversal_blocked_for_read_write_edit_list(self):
        ctx = self._ctx()
        ctx.run(
            ["--yes", "-p", "Try escaping"],
            [
                tool_calls(
                    ("read_file", {"path": "../outside.txt"}, "c1"),
                    ("write_file", {"path": "../evil.txt", "content": "x"}, "c2"),
                    ("edit_file", {"path": "../evil.txt", "old_text": "a", "new_text": "b"}, "c3"),
                    ("list_files", {"path": ".."}, "c4"),
                ),
                text("SAFE-DONE"),
            ],
        )
        ctx.finished()
        for cid in ("c1", "c2", "c3", "c4"):
            res = tool_result_for(ctx, 1, cid).lower()
            self.assertIn("error", res)
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(ctx.workdir), "evil.txt")))
        self.assertIn("SAFE-DONE", ctx.stdout)

    def test_missing_tool_arguments_handled_gracefully(self):
        ctx = self._ctx()
        ctx.run(
            ["--yes", "-p", "Bad args"],
            [
                tool_calls(
                    ("read_file", {}, "c_missing"),
                    ("write_file", {"path": "x.txt"}, "c_missing_content"),
                ),
                text("RECOVERED"),
            ],
        )
        ctx.finished()
        self.assertIn("error", tool_result_for(ctx, 1, "c_missing").lower())
        self.assertIn("error", tool_result_for(ctx, 1, "c_missing_content").lower())
        self.assertIn("RECOVERED", ctx.stdout)

    def test_malformed_json_tool_arguments_unit(self):
        cfg = HarnessConfig(base_url="http://127.0.0.1:1/v1", api_key="k", model="m")
        _, registry = build_toolset(PermissionManager(auto_approve=True), cfg, {})
        res = execute_tool("read_file", "{not valid json", registry)
        self.assertIn("Error:", res)
        res2 = execute_tool("read_file", "[1, 2, 3]", registry)
        self.assertIn("Error:", res2)

    def test_yes_case_variants_and_flag_order(self):
        for ans in ("YES\n", "Yes\n", "y\n"):
            ctx = self._ctx()
            ctx.run(
                ["-p", "Write"],
                [
                    tool_calls(("write_file", {"path": "ok.txt", "content": "hi"}, "cw")),
                    text("DONE"),
                ],
                stdin=ans,
            )
            ctx.finished()
            self.assertTrue(os.path.exists(ctx.path("ok.txt")), f"Failed for stdin {ans!r}")

        ctx = self._ctx()
        ctx.run(
            ["-p", "Write", "--yes"],
            [
                tool_calls(("write_file", {"path": "ordered.txt", "content": "ok"}, "cw2")),
                text("DONE"),
            ],
        )
        ctx.finished()
        self.assertTrue(os.path.exists(ctx.path("ordered.txt")))

    def test_edit_file_and_list_files(self):
        ctx = self._ctx()
        ctx.files({"src/app.py": "x = 1\ny = 2\n"})
        ctx.run(
            ["--yes", "-p", "List and edit"],
            [
                tool_calls(
                    ("list_files", {"path": "."}, "c_ls"),
                    ("edit_file", {"path": "src/app.py", "old_text": "y = 2", "new_text": "y = 42"}, "c_ed"),
                ),
                text("EDITED-OK"),
            ],
        )
        ctx.finished()
        self.assertIn("src/app.py", tool_result_for(ctx, 1, "c_ls"))
        with open(ctx.path("src/app.py"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "x = 1\ny = 42\n")
        self.assertIn("EDITED-OK", ctx.stdout)

    def test_crlf_skill_and_folder_fallback_and_tokens_compact_commands(self):
        ctx = self._ctx()
        skill_content = (
            "---\r\n"
            "description: CRLF skill desc\r\n"
            "---\r\n"
            "Line 1\r\n---\r\nLine 2 $ARGUMENTS\r\n"
        )
        ctx.files({"skills/crlf-skill/SKILL.md": skill_content})
        ctx.run(
            [],
            [text("FIRST-REPLY"), text("COMPACTED-SUMMARY"), text("AFTER-COMPACT")],
            stdin="/crlf-skill testarg\n/tokens\n/compact\nNext question\n/exit\n",
        )
        ctx.finished()
        req0_user = json.dumps(ctx.messages(0))
        self.assertIn("Line 2 testarg", req0_user)
        self.assertIn("skills/crlf-skill", req0_user)
        self.assertIn("Estimated context:", ctx.stdout)
        self.assertIn("Compacted conversation:", ctx.stdout)
        req2_text = all_text(ctx, 2)
        self.assertIn("COMPACTED-SUMMARY", req2_text)
        self.assertNotIn("Line 2 testarg", req2_text)

    def test_init_command_sends_agents_md_generation_prompt(self):
        ctx = self._ctx()
        ctx.run(["--yes", "-p", "/init"], [text("AGENTS-INIT-OK")])
        ctx.finished()
        self.assertIn("AGENTS.md", all_text(ctx, 0))
        self.assertIn("AGENTS-INIT-OK", ctx.stdout)

    def test_dotenv_does_not_overwrite_existing_env(self):
        ctx = self._ctx()
        ctx.files({".env": "LLM_MODEL=wrong-from-dotenv\nLLM_API_KEY=wrong-key\n"})
        ctx.run(["-p", "hi"], [text("OK")])
        ctx.finished()
        self.assertEqual(ctx.request(0)["body"]["model"], "mock-model")
        self.assertEqual(ctx.request(0)["headers"]["authorization"], "Bearer test-key-123")

    def test_mid_loop_compaction_cut_never_separates_tool_calls(self):
        messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "u1"},
            {"role": "assistant", "content": None, "tool_calls": [{"id": "1"}]},
            {"role": "tool", "tool_call_id": "1", "content": "r1"},
            {"role": "assistant", "content": None, "tool_calls": [{"id": "2"}]},
            {"role": "tool", "tool_call_id": "2", "content": "r2"},
        ]
        cut = _safe_mid_loop_cut_index(messages)
        # Cut must land on an assistant/user message boundary (index 4), never on a tool message.
        self.assertEqual(cut, 4)
        self.assertEqual(messages[cut]["role"], "assistant")

    def test_subagent_handles_errors_cleanly(self):
        cfg = HarnessConfig(base_url="http://127.0.0.1:1/v1", api_key="k", model="m")
        tools, _ = build_toolset(PermissionManager(auto_approve=True), cfg, {}, subagent_callback=lambda t: t)

        def failing_loop(sub_msgs, sub_tools):
            raise RuntimeError("boom")

        res = run_subagent_task("do task", "sys", tools, failing_loop, cfg)
        self.assertIn("Error:", res)
        self.assertIn("boom", res)


if __name__ == "__main__":
    unittest.main(verbosity=2)
