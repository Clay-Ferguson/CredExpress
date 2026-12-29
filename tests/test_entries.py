import unittest

from credexpress.entries import matching, maybe_escaped, parse


class Parsing(unittest.TestCase):
    def one(self, line):
        parsed = parse(line)
        self.assertEqual(parsed.malformed, ())
        self.assertEqual(len(parsed.entries), 1)
        entry = parsed.entries[0]
        return entry.service, entry.username, entry.password

    def test_simple_entry(self):
        self.assertEqual(self.one(">My Bank, alice, pw"), ("My Bank", "alice", "pw"))

    def test_only_first_two_commas_split(self):
        self.assertEqual(self.one(">A, b, c,d,, e,"), ("A", "b", "c,d,, e,"))

    def test_quotes_and_backslashes_are_copied_as_written(self):
        self.assertEqual(self.one(r""">A, b, "x\'y\\z"  w""")[2], r'''"x\'y\\z"  w''')

    def test_non_breaking_spaces_survive_even_at_the_ends(self):
        self.assertEqual(self.one(">A, b, \u00a0x\u00a0y\u00a0 ")[2], "\u00a0x\u00a0y\u00a0")

    def test_characters_python_would_break_lines_at_survive(self):
        for char in "\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029":
            with self.subTest(char=hex(ord(char))):
                self.assertEqual(self.one(f">A, b, x{char}y")[2], f"x{char}y")

    def test_marker_must_be_the_first_character(self):
        parsed = parse(" >A, b, c\n# >A, b, c\nA, b, c\n")
        self.assertEqual((parsed.entries, parsed.malformed), ((), ()))

    def test_malformed_lines_are_reported_by_number(self):
        parsed = parse("# x\n>none\n>A, b, c\n>one, comma\n")
        self.assertEqual(parsed.malformed, (2, 4))
        self.assertEqual([entry.line for entry in parsed.entries], [3])

    def test_empty_fields(self):
        self.assertEqual(self.one(">A,,c"), ("A", "", "c"))
        self.assertEqual(parse(">A, b,  ").entries, ())
        self.assertEqual(parse(">A, b,").malformed, ())

    def test_line_endings(self):
        for end in ("\n", "\r\n", "\r"):
            with self.subTest(end=end):
                parsed = parse(f">A, b, c{end}>bad{end}>D, e, f{end}")
                self.assertEqual([entry.password for entry in parsed.entries], ["c", "f"])
                self.assertEqual(parsed.malformed, (2,))

    def test_printing_an_entry_hides_the_password(self):
        self.assertNotIn("FAKE", repr(parse(">A, b, FAKE")))


class Searching(unittest.TestCase):
    entries = parse(">Straße, a, 1\n>My BANK, b, 2\n>Bankrupt, bank, 3\n>Mail, bank, 4").entries

    def found(self, query):
        return [entry.password for entry in matching(self.entries, query)]

    def test_matches_any_part_of_the_service_only(self):
        self.assertEqual(self.found("bank"), ["2", "3"])
        self.assertEqual(self.found("STRASSE"), ["1"])
        self.assertEqual(self.found("nothing"), [])

    def test_empty_search_lists_everything_in_file_order(self):
        self.assertEqual(self.found("  "), ["1", "2", "3", "4"])


class QuotingCheck(unittest.TestCase):
    def test_finds_quotes_backslashes_and_repeated_spaces(self):
        text = (
            ">Clean, a, b c\n>Slash, a, b\\c\n>Single, a'b, c\n"
            '>Double, a, "c"\n>Spaces, a, b  c\n>It\'s fine, a, b\n'
        )
        names = [entry.service for entry in maybe_escaped(parse(text).entries)]
        self.assertEqual(names, ["Slash", "Single", "Double", "Spaces"])
