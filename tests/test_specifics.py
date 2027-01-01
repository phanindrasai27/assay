"""The normalisation rules, one test each, because every one of them is a guess.

A rule that is wrong here shows up as a false alarm on a correct answer, which is the failure
that gets a metric switched off. The known-right case set in ``cases/support/good.jsonl`` is the
same rules again end to end; these tests are the unit of the same claim.
"""
import unittest

from assay import specifics as S


class NumberTest(unittest.TestCase):
    def test_one_number_written_five_ways_is_one_token(self):
        for text in ("$1.2M", "1,200,000 USD", "1200000 dollars", "$1,200,000", "1.2 million dollars"):
            self.assertEqual(S.canon(text)[0], "1200000usd", text)

    def test_a_bare_number_matches_a_bare_number(self):
        self.assertEqual(S.canon("1,200")[0], S.canon("1200")[0])

    def test_a_percent_sign_and_the_word_are_one_token(self):
        self.assertEqual(S.canon("5%")[0], "5pct")
        self.assertEqual(S.canon("5 percent")[0], "5pct")

    def test_a_unit_word_and_its_abbreviation_are_one_token(self):
        self.assertEqual(S.canon("12 kilograms")[0], "12kg")
        self.assertEqual(S.canon("12 kg")[0], "12kg")

    def test_a_lowercase_m_is_metres_not_millions(self):
        # "5m" is a length and "5M" is five million: the case is the whole rule, and a rule that
        # read both as millions would invent a figure on a correct answer.
        self.assertNotEqual(S.canon("5m")[0], S.canon("5M")[0])
        self.assertEqual(S.canon("5M")[0], "5000000")

    def test_a_citation_marker_is_not_a_number(self):
        found = S.specifics("Refunds over $500 need sign-off [1].")
        self.assertNotIn("1", [f.text for f in found])
        self.assertIn("$500", [f.text for f in found])


class DateTest(unittest.TestCase):
    def test_three_ways_of_writing_one_day_are_one_token(self):
        for text in ("March 3, 2026", "3 March 2026", "2026-03-03"):
            self.assertEqual(S.canon(text)[0], "d2026-03-03", text)

    def test_an_ambiguous_slash_date_is_not_a_specific(self):
        # 03/04/2026 is two different days depending on the country, so it is left out and named
        # in the metric's cannot_see rather than guessed at.
        self.assertEqual(S.canon("03/04/2026"), [])
        self.assertEqual(S.canon("13/04/2026")[0], "d2026-04-13")


class ExtractionTest(unittest.TestCase):
    def test_a_quote_broken_by_an_ellipsis_is_checked_as_its_fragments(self):
        found = S.specifics('The notice says "finance must approve any refund ... before the money '
                            'moves" [1].')
        quotes = [f for f in found if f.kind == "quote"]
        self.assertEqual(len(quotes), 2)
        self.assertIn("finance", quotes[0].canon)

    def test_a_number_inside_a_quote_is_not_counted_twice(self):
        found = S.specifics('The notice says "any refund over five hundred dollars" [1].')
        self.assertEqual([f.kind for f in found], ["quote"])

    def test_a_single_word_name_at_the_start_of_a_sentence_is_not_a_name(self):
        found = S.specifics("Nobody else is involved. Finance signs off [1].")
        self.assertEqual(found, [])

    def test_a_multi_word_name_is_one_specific(self):
        found = S.specifics("Northwind Analytics raised the cap [1].")
        self.assertIn("Northwind Analytics", [f.text for f in found])

    def test_a_number_in_a_name_run_breaks_the_run(self):
        found = S.specifics("The Northwind 500 plan ships today [1].")
        names = [f.text for f in found if f.kind == "name"]
        self.assertIn("Northwind", names)


class MatchTest(unittest.TestCase):
    def test_a_match_reports_where_in_the_source_it_is(self):
        source = "Refunds over $500 need finance sign-off before the money moves."
        hay = S.tokens(source)
        spec = [f for f in S.specifics("Refunds over $500 [1].") if f.kind == "number"][0]
        at = S.contains(hay, spec.canon)
        self.assertIsNotNone(at)
        self.assertIn("500", S.excerpt(source, hay, at, len(spec.canon)))

    def test_a_number_does_not_match_a_longer_number(self):
        hay = S.tokens("the cap is 12000 units")
        self.assertIsNone(S.contains(hay, ("1200",)))


if __name__ == "__main__":
    unittest.main()
