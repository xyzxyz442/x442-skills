import unittest

from src.text import slugify


class SlugifyTest(unittest.TestCase):
    def test_words(self):
        self.assertEqual(slugify("Hello World"), "hello-world")

    def test_runs_of_other_characters(self):
        self.assertEqual(slugify("a  --  b"), "a-b")

    def test_ends_are_stripped(self):
        self.assertEqual(slugify("  Hi!  "), "hi")
