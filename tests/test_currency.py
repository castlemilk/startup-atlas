"""Currency parsing, USD normalisation and FX fallback (pinned rates)."""

import importlib.util
import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import currency

ROOT = Path(__file__).resolve().parents[1]

# Pinned rates: deterministic, no network. Values chosen to avoid rounding ties.
PINNED = {"to_usd": {"AUD": 0.66, "EUR": 1.10, "GBP": 1.31, "JPY": 0.0063,
                     "SGD": 0.775, "CAD": 0.70, "NZD": 0.55, "USD": 1.0},
          "date": "2026-11-21", "source": "pinned-test"}


def normalise(mention, country=None):
    return currency.normalise_mention(mention, context_country=country,
                                      rate_bundle=PINNED)


def _load_crawl():
    spec = importlib.util.spec_from_file_location(
        "atlas_crawl", ROOT / "scripts" / "crawl.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ParseTests(unittest.TestCase):
    def test_explicit_markers(self):
        self.assertEqual(currency.parse_amount("A$1.05B")["currency"], "AUD")
        self.assertEqual(currency.parse_amount("A$1.05B")["value"], 1050000000.0)
        self.assertEqual(currency.parse_amount("US$900M")["currency"], "USD")
        self.assertEqual(currency.parse_amount("€300M")["currency"], "EUR")
        self.assertEqual(currency.parse_amount("£500K")["currency"], "GBP")
        self.assertEqual(currency.parse_amount("¥100M")["currency"], "JPY")
        self.assertEqual(currency.parse_amount("S$2M")["currency"], "SGD")
        self.assertEqual(currency.parse_amount("A$120k")["value"], 120000.0)
        self.assertEqual(currency.parse_amount("US$1,000")["value"], 1000.0)
        self.assertEqual(currency.parse_amount("USD$3.2 million")["value"], 3200000.0)
        self.assertEqual(currency.parse_amount("82 million dollars")["currency"], "USD")
        self.assertEqual(currency.parse_amount("82 million dollars")["value"], 82000000.0)

    def test_spaced_us_dollar_normalises_without_hq_assumption(self):
        for token in ("US $30 million", "US\u00a0$30m", "US  $30M", "US $30m USD"):
            with self.subTest(token=token):
                result = currency.parse_amount(token, context_country="AU")
                self.assertEqual((result["currency"], result["value"], result["assumption"]),
                                 ("USD", 30_000_000, None))

    def test_trailing_code_resolves_bare_dollar_without_hq_assumption(self):
        # #1885: Fleet Space's "$26.4M (USD)" was read as AUD from its
        # Australia HQ. A trailing code is explicit source evidence.
        for token in ("$26.4M (USD)", "$26.4 million USD", "$10M (AUD)"):
            with self.subTest(token=token):
                result = currency.parse_amount(token, context_country="AU")
                expected = "AUD" if "AUD" in token else "USD"
                self.assertEqual(
                    (result["currency"], result["assumption"]),
                    (expected, None))

    def test_trailing_code_contradicting_marker_stays_ambiguous(self):
        result = currency.parse_amount("A$10M (USD)", context_country="AU")
        self.assertEqual((result["currency"], result["status"]),
                         (None, "ambiguous"))

    def test_spaced_us_dollar_cannot_override_conflicting_currency(self):
        for token in ("US $30m AUD", "US $30 million euros", "US $30m JPY",
                      "US $10m AUD–USD 20m", "US $10m–CAD 20m"):
            with self.subTest(token=token):
                result = currency.parse_amount(token, context_country="US")
                self.assertEqual((result["currency"], result["status"], result["assumption"]),
                                 (None, "ambiguous", None))

    def test_qualifiers_are_preserved_not_flattened(self):
        self.assertEqual(currency.parse_amount("~US$740M")["qualifier"], "approximate")
        self.assertEqual(currency.parse_amount("over A$12B")["qualifier"], "minimum")
        self.assertEqual(currency.parse_amount("up to $5M")["qualifier"], "maximum")
        self.assertIsNone(currency.parse_amount("A$650M")["qualifier"])

    def test_ranges_keep_both_ends(self):
        parsed = currency.parse_amount("$250K–$5M", context_country="AU")
        self.assertEqual(parsed["currency"], "AUD")
        self.assertEqual(parsed["value"], {"low": 250000.0, "high": 5000000.0})
        parsed = currency.parse_amount("between $250K and $5M", context_country="US")
        self.assertEqual(parsed["currency"], "USD")
        self.assertEqual(parsed["value"], {"low": 250000.0, "high": 5000000.0})

    def test_bare_dollar_is_ambiguous_without_context(self):
        parsed = currency.parse_amount("$4.5B")
        self.assertEqual(parsed["status"], "ambiguous")
        self.assertIsNone(parsed["currency"])
        self.assertEqual(parsed["value"], 4500000000.0)

    def test_bare_dollar_resolves_from_context_and_records_the_assumption(self):
        parsed = currency.parse_amount("$4.5B", context_country="AU")
        self.assertEqual(parsed["status"], "parsed")
        self.assertEqual(parsed["currency"], "AUD")
        self.assertIn("AUD", parsed["assumption"])
        # A country with no dollar mapping stays ambiguous.
        self.assertEqual(currency.parse_amount("$4.5B", context_country="DE")["status"],
                         "ambiguous")

    def test_trailing_prose_and_non_amounts(self):
        self.assertEqual(currency.parse_amount("US$1,000 to start")["value"], 1000.0)
        parsed = currency.parse_amount("not an amount")
        self.assertEqual(parsed["status"], "unparsed")
        self.assertIsNone(parsed["value"])


class ConvertTests(unittest.TestCase):
    def test_real_crawled_examples_against_pinned_rates(self):
        # Blackbird Fund VI, Partech Impact Fund, USV fund cycle (21 Nov 2026 batch).
        blackbird = normalise("A$1.05B")
        self.assertEqual(blackbird["status"], "converted")
        self.assertEqual(blackbird["usd"], 693000000.0)
        self.assertEqual(blackbird["usd_display"], "US$693M")
        self.assertEqual((blackbird["rate"], blackbird["rate_date"],
                          blackbird["rate_source"]), (0.66, "2026-11-21", "pinned-test"))
        partech = normalise("€300M")
        self.assertEqual((partech["usd"], partech["usd_display"]), (330000000.0, "US$330M"))
        usv = normalise("$900M", country="US")
        self.assertEqual(usv["status"], "assumed")
        self.assertEqual((usv["usd"], usv["usd_display"]), (900000000.0, "US$900M"))
        airtree = normalise("A$650M")
        self.assertEqual((airtree["usd"], airtree["usd_display"]), (429000000.0, "US$429M"))

    def test_ambiguous_amount_is_never_converted(self):
        record = normalise("$4.5B")
        self.assertEqual(record["status"], "ambiguous")
        self.assertIsNone(record["usd"])
        self.assertIsNone(record["rate"])

    def test_ranges_convert_both_ends(self):
        record = normalise("$250K–$5M", country="AU")
        self.assertEqual(record["status"], "assumed")
        self.assertEqual(record["usd"], {"low": 165000.0, "high": 3300000.0})
        self.assertEqual(record["usd_display"], "US$165K–US$3.3M")

    def test_original_is_always_preserved(self):
        record = normalise("A$1.05B")
        self.assertEqual(record["original"], "A$1.05B")
        self.assertEqual(record["currency"], "AUD")
        self.assertEqual(record["value"], 1050000000.0)

    def test_format_usd(self):
        self.assertEqual(currency.format_usd(695000000), "US$695M")
        self.assertEqual(currency.format_usd(1000), "US$1K")
        self.assertEqual(currency.format_usd(850), "US$850")
        self.assertEqual(currency.format_usd({"low": 250000.0, "high": 5000000.0}),
                         "US$250K–US$5M")


class RatesTests(unittest.TestCase):
    def test_fallback_table_is_dated_and_covers_the_crawl_currencies(self):
        table = currency.load_fallback_table()
        self.assertEqual(table["date"], "2026-11-21")
        self.assertEqual(table["source"], "fallback-table")
        for code in ("AUD", "EUR", "GBP", "JPY", "SGD", "CAD", "NZD", "USD"):
            self.assertIn(code, table["to_usd"])
        self.assertAlmostEqual(table["to_usd"]["AUD"], 0.662)
        self.assertAlmostEqual(table["to_usd"]["EUR"], 1.0975)

    def test_get_rates_falls_back_when_live_fetch_fails(self):
        currency.reset_rates_cache()
        try:
            with patch.object(currency, "fetch_live_rates", return_value=None):
                bundle = currency.get_rates()
            self.assertEqual(bundle["source"], "fallback-table")
            self.assertEqual(bundle["date"], "2026-11-21")
        finally:
            currency.reset_rates_cache()

    def test_live_fetch_inverts_frankfurter_base_usd_rates(self):
        payload = json.dumps(
            {"base": "USD", "date": "2026-11-20",
             "rates": {"AUD": 1.51, "EUR": 0.91}}).encode()

        class FakeResponse(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with patch.object(currency.urllib.request, "urlopen",
                          return_value=FakeResponse(payload)):
            bundle = currency.fetch_live_rates()
        self.assertEqual(bundle["source"], "frankfurter-live")
        self.assertEqual(bundle["date"], "2026-11-20")
        self.assertAlmostEqual(bundle["to_usd"]["AUD"], 1 / 1.51, places=6)
        self.assertAlmostEqual(bundle["to_usd"]["EUR"], 1 / 0.91, places=6)
        self.assertEqual(bundle["to_usd"]["USD"], 1.0)


class CrawlWiringTests(unittest.TestCase):
    def test_crawl_retains_explicit_trailing_currency_without_inference(self):
        crawl = _load_crawl()
        url = "https://example.com/press"
        rows = crawl.extract_amount_mentions(
            ["Amber raises $10 million AUD", "Other report: $78.5 million",
             "Investor announces €49 million Series E"], url, rate_bundle=PINNED)
        self.assertEqual([row["mention"] for row in rows],
                         ["$10 million AUD", "$78.5 million", "€49 million"])
        self.assertEqual([row["normalised"].get("currency") for row in rows],
                         ["AUD", None, "EUR"])

    def test_crawl_captures_parenthesised_trailing_currency(self):
        # #1885: "$26.4M (USD)" — the parenthesised code is part of
        # the mention and resolves it explicitly, with no HQ guess.
        crawl = _load_crawl()
        rows = crawl.extract_amount_mentions(
            ["Fleet Space raises $26.4M (USD) in Series B funding"],
            "https://example.com/press", rate_bundle=PINNED)
        self.assertEqual(rows[0]["mention"], "$26.4M (USD)")
        self.assertEqual(rows[0]["normalised"]["currency"], "USD")
        self.assertIsNone(rows[0]["normalised"]["assumption"])

    def test_issuer_spaced_us_marker_and_lowercase_pronoun(self):
        crawl = _load_crawl()
        url = "https://augustrobotics.com/news/august-robotics-raises-30m-series-b-to-accelerate-autonomous-construction-robotics"
        rows = crawl.extract_amount_mentions(
            ["August Robotics raises $30m Series B", "it has raised a US $30 million Series B equity financing round",
             "they gave us $10 million", "ambiguous report: US $8m JPY", "US fixed investment: $1.2m",
             "the unchanged release states US$05m"], url, rate_bundle=PINNED)
        self.assertEqual([(r["mention"], r["normalised"]["currency"]) for r in rows],
                         [("$30m", None), ("US $30 million", "USD"),
                          ("$10 million", None), ("US $8m JPY", None), ("$1.2m", None), ("US$05m", "USD")])
        self.assertTrue(all(r["normalised"]["assumption"] is None and r["source"] == url for r in rows))

    def test_amount_mentions_carry_a_normalised_record(self):
        crawl = _load_crawl()
        mentions = crawl.extract_amount_mentions(
            ["Fund VI closed at A$1.05B and a $900M round."],
            "https://example.com/", rate_bundle=PINNED)
        self.assertEqual([m["mention"] for m in mentions], ["A$1.05B", "$900M"])
        self.assertEqual(mentions[0]["normalised"]["status"], "converted")
        self.assertEqual(mentions[0]["normalised"]["usd"], 693000000.0)
        # The bare $ stays ambiguous in crawl output: no context is guessed.
        self.assertEqual(mentions[1]["normalised"]["status"], "ambiguous")
        self.assertIsNone(mentions[1]["normalised"]["usd"])
        # The raw mention string is kept verbatim.
        self.assertEqual(mentions[0]["mention"], "A$1.05B")


    def test_late_amount_retains_its_evidence_context(self):
        crawl = _load_crawl()
        source = "https://www.morsemicro.com/news/mikrotik-launches-wi-fi-halow-outdoor-gateway-with-morse-micro-silicon"
        # Crawl receipt retained a capped opening excerpt and the exact token
        # separately; this synthetic line reproduces the recorded offset loss.
        prefix = "Gateway hardware and setup. " * 10
        line = prefix + "Suggested retail price: US$139, excluding shipping."
        rows = crawl.extract_amount_mentions([line, line], source, rate_bundle=PINNED)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["mention"], "US$139,")
        self.assertEqual(rows[0]["source"], source)
        self.assertEqual(rows[0]["normalised"]["value"], 139.0)
        self.assertIn("US$139, excluding shipping.", rows[0]["context"])
        self.assertLessEqual(len(rows[0]["context"]), 240)

    def test_amount_context_keeps_early_and_distinct_late_mentions(self):
        crawl = _load_crawl()
        source = "https://example.com/news"
        short = "Issuer raises $320 million; valuation is $11 billion."
        rows = crawl.extract_amount_mentions([short], source, rate_bundle=PINNED)
        self.assertEqual([r["context"] for r in rows], [short, short])
        self.assertTrue(all(r["normalised"]["status"] == "ambiguous" for r in rows))
        pad = "Technical details. " * 14
        distinct = [pad + "First unit costs US$139, before tax.",
                    pad + "Second unit costs US$139, before delivery."]
        late = crawl.extract_amount_mentions(distinct, source, rate_bundle=PINNED)
        self.assertEqual(len(late), 2)
        self.assertIn("First unit costs US$139, before tax.", late[0]["context"])
        self.assertIn("Second unit costs US$139, before delivery.", late[1]["context"])

    def test_amount_context_boundary_and_oversized_token_stay_bounded(self):
        crawl = _load_crawl()
        source = "https://example.com/news"
        for amount_end in (239, 240, 241):
            token = "US$139"
            prefix = ("x" * (amount_end - len(token) - 1)) + " "
            row = crawl.extract_amount_mentions([prefix + token + " for this item"], source, rate_bundle=PINNED)[0]
            self.assertIn(token, row["context"])
            self.assertLessEqual(len(row["context"]), 240)
        token = "US$" + "1" * 249
        row = crawl.extract_amount_mentions(["intro " + token], source, rate_bundle=PINNED)[0]
        self.assertEqual(row["mention"], token)
        self.assertTrue(row["context"].startswith("US$"))
        self.assertEqual(len(row["context"]), 240)


if __name__ == "__main__":
    unittest.main()


class MnBnMagnitudeTests(unittest.TestCase):
    def test_mn_bn_scale(self):
        # #1729: Darwinbox "$140 Mn" was read unscaled as 140.
        self.assertEqual(currency.parse_amount("$140 Mn")["value"], 140000000.0)
        self.assertEqual(currency.parse_amount("$1.25 Bn")["value"], 1250000000.0)
        self.assertEqual(currency.parse_amount("US$140mn")["value"], 140000000.0)
        self.assertEqual(currency.parse_amount("€300mn")["value"], 300000000.0)
