import os
import tempfile
import unittest

from pythonator.lineedit import LineEditor, complete_prefix


class CompletePrefixTests(unittest.TestCase):
    def test_unique_match_replaces_prefix(self):
        replacement, matches = complete_prefix("sq", ["sqrt", "sign"])
        self.assertEqual(replacement, "sqrt")
        self.assertEqual(matches, ["sqrt"])

    def test_multiple_matches_extend_to_common_prefix(self):
        replacement, matches = complete_prefix("s", ["sin", "sign"])
        self.assertEqual(replacement, "si")
        self.assertEqual(matches, ["sign", "sin"])

    def test_no_match_leaves_prefix_untouched(self):
        replacement, matches = complete_prefix("zz", ["sin"])
        self.assertEqual(replacement, "zz")
        self.assertEqual(matches, [])

    def test_exact_name_is_a_match(self):
        replacement, _matches = complete_prefix("mean", ["mean", "median"])
        self.assertEqual(replacement, "mean")


class ReadKeyTests(unittest.TestCase):
    def editor_with(self, data: bytes) -> tuple[LineEditor, int]:
        read_fd, write_fd = os.pipe()
        os.write(write_fd, data)
        os.close(write_fd)
        editor = LineEditor(os.path.join(tempfile.gettempdir(), "pythonator_history_test"))
        editor.fd = read_fd
        return editor, read_fd

    def test_multibyte_utf8_round_trips(self):
        editor, fd = self.editor_with("é".encode())
        try:
            self.assertEqual(editor.read_key(), ("char", "é"))
        finally:
            os.close(fd)

    def test_four_byte_utf8_round_trips(self):
        editor, fd = self.editor_with("😀".encode())
        try:
            self.assertEqual(editor.read_key(), ("char", "😀"))
        finally:
            os.close(fd)

    def test_ascii_still_reads(self):
        editor, fd = self.editor_with(b"a")
        try:
            self.assertEqual(editor.read_key(), ("char", "a"))
        finally:
            os.close(fd)

    def test_tab_key_is_recognized(self):
        editor, fd = self.editor_with(b"\t")
        try:
            self.assertEqual(editor.read_key(), ("tab", ""))
        finally:
            os.close(fd)

    def test_ctrl_h_is_backspace(self):
        # ^H is the classic stty erase key; it used to be ignored like other
        # unhandled control bytes.
        editor, fd = self.editor_with(b"\x08")
        try:
            self.assertEqual(editor.read_key(), ("backspace", ""))
        finally:
            os.close(fd)

    def test_malformed_utf8_is_ignored_not_fatal(self):
        # Stray continuation bytes are dropped without crashing, and the
        # stream stays in sync for the following valid character.
        editor, fd = self.editor_with(b"\x80\x80a")
        try:
            self.assertEqual(editor.read_key(), ("ignore", ""))
            self.assertEqual(editor.read_key(), ("char", "a"))
        finally:
            os.close(fd)


if __name__ == "__main__":
    unittest.main()
