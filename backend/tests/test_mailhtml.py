import unittest

import mailhtml


BODY = "\n".join([
    "Your NHL roster for Wednesday, December 2", "",
    "WEEK AHEAD: Thu 12/3 to Wed 12/9", "", "Best lineup (2 C).", "", "  Thu 12/3: start A (C), B (C)", "",
    "HOT", "  Sam <Smith>: 5 points", "",
    "SELL HIGH (why it matters)", "  Ann (EDM) has 64 points", "",
    "-- Dixie League --", "Your goalies", "  Igor: about 3 starts", "",
    "Turn this email off any time: http://localhost:5173/account"])


class ToHtml(unittest.TestCase):
    def setUp(self):
        self.out = mailhtml.to_html(BODY)

    def test_title_headings_and_notes(self):
        self.assertIn("Your NHL roster for Wednesday, December 2</h1>", self.out)
        self.assertIn(">Hot<", self.out)
        self.assertIn(">Sell high<", self.out)
        self.assertIn("why it matters", self.out)
        self.assertIn("Thu 12/3 to Wed 12/9", self.out)

    def test_league_label_and_plain_headings(self):
        self.assertIn(">Dixie League<", self.out)
        self.assertIn(">Your goalies<", self.out)

    def test_labelled_rows_are_bold_and_text_is_escaped(self):
        self.assertIn("<strong", self.out)
        self.assertIn("Sam &lt;Smith&gt;", self.out)
        self.assertNotIn("<Smith>", self.out)

    def test_links_and_no_dropped_text(self):
        self.assertIn('<a href="http://localhost:5173/account"', self.out)
        for word in ("Best lineup (2 C).", "64 points", "about 3 starts"):
            self.assertIn(word, self.out)


if __name__ == "__main__":
    unittest.main()
