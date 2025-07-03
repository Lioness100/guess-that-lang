import unittest

from prepare import get_lexer_by_name, snippet, unique


class Preparation(unittest.TestCase):
    def parse(self, code, lang="Java", **kwargs):
        return snippet(code, get_lexer_by_name(lang.lower(), stripnl=False), lang, **kwargs)

    def test_comments(self):
        text = '// a\n/* hello\nworld */\nx(); // drop\nString s = "http://x";\n'
        self.assertEqual(self.parse(text), 'String s = "http://x";')
        self.assertEqual(self.parse("/// doc\nfn f() {}", "Rust"), "fn f() {}")
        self.assertEqual(self.parse("# header\n\nx = 2 # y", "Python"), "")

    def test_clipping_before_comments(self):
        self.assertEqual(self.parse("αβγδεζηθικλμ // comment", width=20), "αβγδεζηθ...")

    def test_blank_and_limit(self):
        code = "\n \n" + "\n\n\t\n".join(map(str, range(12)))
        self.assertEqual(self.parse(code), "\n\n".join(map(str, range(10))))

    def test_conflicting_labels(self):
        groups = [[("C", "a", "x"), ("C", "b", "x"), ("C", "c", "y")],
                  [("Java", "d", "y")]]
        self.assertEqual(list(unique(groups)), [("C", "a", "x")])
