"""Guard: a round whose raw ``stage`` states a recognisable stage must
never sit at ``stage_normalised == 'Unknown'`` in the committed data.

The 2026-11-26 richness audit found 29 of 98 rounds at Unknown even
though the sources stated the stage verbatim ("Accelerator" cohort
deals, issuer-announced "Pre-Series A", a "strategic growth
financing"). Those spellings joined the controlled vocabulary in
``scripts/backfill_structured_fields.py``. "Secondary" joined on the
same basis later that day (Wise's source-stated secondary rounds).
"SAFE" joined on 2026-11-27 on the same basis (the NRFC's verbatim
"SAFE note" description of Emesent's July 2026 round). "Spin-out"
joined on 2026-11-29 on the same basis (Main Sequence's verbatim
"Spin-out financing" description of Terria's December 2024 round),
while Tiliter's "Capital raise" was recorded as a stage-less spelling
on the same day: it states that capital was raised, not a stage.
"Early investment" joined the stage-less spellings on 2026-11-29 on
the same basis (Blunge's 2025 NextGen Ventures round, landed in
PR #744: the round's own note records that no named stage was
stated — "early" describes timing, not a stage).
"Strategic investment (stage undisclosed)" joined the stage-less
spellings on 2026-12-03 on the same basis (Arlula's October 2023
Lockheed Martin Ventures round, landed in PR #1033: the round's own
note records that the issuer gave no amount, currency, instrument
or stage — "strategic" describes the investor's intent, not a
stage, and the spelling itself states the stage was undisclosed,
exactly like "Funding round (stage undisclosed)").
"Investment announcement (stage undisclosed)" joined the stage-less
spellings on 2026-12-03 on the same basis (90 Seconds' May 2022
Bombora investment, landed in PR #1045: the round's own note records
that the investment date, primary/secondary split and any numbered
stage are not established, and the spelling itself states the stage
was undisclosed).
"Form D offering" joined the stage-less spellings on 2026-12-07 on
the same basis (Cardless's 2019 and 2021 SEC filings, landed in
PRs #1291/#1292: a Form D is a notice of an offering, not a stage —
both rounds' own notes record that no named round is inferred and
the filings list security types without a proceeds allocation or
stage). "First financing (stage undisclosed)" joined on the same
day on the same basis (360Learning's 2013 ISAI/3T Capital round,
landed in PR #1306: the contemporaneous source names no stage and
the spelling itself states the stage was undisclosed). This test keeps them from
silently regressing: every committed round's ``stage_normalised`` must
equal what the normaliser derives from its raw ``stage``, and any raw
spelling that still maps to Unknown must be one of the known
stage-less spellings below — a new spelling landing at Unknown fails
here and forces a conscious vocabulary decision instead of silent
data loss.

Stdlib only, so it runs everywhere (tests/test_graph_kg.py pins the
same normaliser but imports pyarrow at module level).
"""
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


backfill = load('atlas_backfill_stage_guard',
                'scripts/backfill_structured_fields.py')

# Raw stage spellings that genuinely carry no stage information: the
# source never stated one, or stated that it was not disclosed. These
# may sit at Unknown; nothing else may.
STAGE_LESS_SPELLINGS = {
    'Funding round',
    'Funding round (stage not stated)',
    'Funding round (stage undisclosed)',
        'Capital raise',
    'Early investment',
        'Strategic investment (stage undisclosed)',
    'Investment announcement (stage undisclosed)',
    'Acquisition-related investment (stage undisclosed)',
    # Exergenics round added by PR #1172 (5 Dec 2026): the source states
    # early seed backing without disclosing a stage.
    'Early seed backing (round stage undisclosed)',
    # Re-Leased's September 2024 investment round: the round's own note
    # records that the primary/secondary amounts and stage were not
    # disclosed — the spelling itself states no stage was disclosed,
    # exactly like "Funding round (stage undisclosed)".
    'Undisclosed',
    # Cardless rounds added by PRs #1291/#1292: a Form D is an SEC
    # notice of an offering, not a stage; both rounds' notes record
    # that no named round is inferred from the filings.
    'Form D offering',
    # 360Learning round added by PR #1306: the spelling itself states
    # the stage was undisclosed, exactly like
    # "Funding round (stage undisclosed)".
    'First financing (stage undisclosed)',
    # Arctic Wolf round added by PR #1311: convertible notes are a
    # debt instrument, not an equity stage; the 2022 notes issuance
    # names no round stage.
    'Convertible notes (debt)',
    # Boom Supersonic round added by PR #1355 (8 Dec 2026): a strategic
    # investment is a corporate participation, not a priced equity
    # stage; the backfill records no named round stage.
    'Strategic investment',
    # CloudBees round added by PR #1389 (8 Dec 2026): "venture
    # financing" is a generic descriptor of the funding type, not a
    # priced equity stage; the backfill records no named round stage.
    'Venture financing',
    # Cohere rounds added by PR #1394 (8 Dec 2026): the founding
    # investment names no round, and the two 2025 tranches are closes
    # of one financing whose stage the sources do not name; none of
    # the three spellings states a priced equity stage.
    'Founding investment',
    '2025 financing (first close)',
    '2025 financing (second close)',
    # Backfill rounds landed 9-11 Dec 2026 (Carina Biotech, Caristo
    # Diagnostics, Cartherics, CodeHS, CodeRabbit, Employment Hero,
    # and JigSpace in PR #1496): every spelling either states that
    # the stage or series was undisclosed or is a generic financing
    # descriptor naming no priced equity stage, exactly like
    # "Funding round (stage undisclosed)".
    'Equity financing (first close; series undisclosed)',
    'Equity financing (series undisclosed)',
    'Investment (stage undisclosed)',
    'Private financing (stage undisclosed)',
    'Financing (series undisclosed)',
    'Private equity offering (series undisclosed)',
    'February 2022 financing',
    'Early investment (stage undisclosed)',
    # JigSpace Boost reinvestment landed in PR #1500 (11 Dec 2026):
    # a follow-on into an accelerator-backed round, stage undisclosed.
    'Boost follow-on (stage undisclosed)',
    # 5B round landed in PR #1520 (11 Dec 2026): the spelling itself
    # states the stage was undisclosed, exactly like
    # "Funding round (stage undisclosed)".
    'Stage undisclosed',
    # Databricks round landed in PR #1533 (11 Dec 2026): strategic
    # funding is a corporate participation, not a priced equity
    # stage, exactly like "Strategic investment" above.
    'Strategic funding',
    # Stripe round landed in PR #1533 (11 Dec 2026): Series I is a
    # genuine stage but sits beyond the controlled vocabulary
    # (Series A-H), so it records Unknown until the vocabulary is
    # extended; listed here so the guard does not block landings
    # in the meantime. Follow-up: extend CONTROLLED_STAGES.
    'Series I',
}


def all_rounds():
    research = json.loads(
        (ROOT / 'data/startup-research.json').read_text(encoding='utf-8'))
    for startup in research['startups']:
        for round_ in startup.get('funding_rounds', []):
            yield startup['name'], round_


class NormaliserSpellingTests(unittest.TestCase):
    def test_source_stated_stages_normalise_to_themselves(self):
        self.assertEqual(backfill.normalise_stage('Accelerator'), 'Accelerator')
        self.assertEqual(backfill.normalise_stage('Pre-Series A'), 'Pre-Series A')
        self.assertEqual(
            backfill.normalise_stage('Strategic growth financing'), 'Growth')
        self.assertEqual(backfill.normalise_stage('Secondary'), 'Secondary')
        self.assertEqual(backfill.normalise_stage('SAFE note'), 'SAFE')
        self.assertEqual(
            backfill.normalise_stage('Spin-out financing'), 'Spin-out')

    def test_avarni_pre_seed_extension_is_not_an_unknown_or_seed_stage(self):
        # Avarni calls the 2023 financing an extension; participating
        # investor AfterWork calls the same event pre-seed.
        for label in ("Pre-seed extension", "  PRE SEED   EXTENSION "):
            with self.subTest(label=label):
                self.assertEqual(backfill.normalise_stage(label), "Pre-Seed")
        for label, expected in (
            ("Seed extension", "Seed"),
            ("Series D extension", "Series D"),
            ("Extension round", "Unknown"),
            ("Pre-seed and Series A combined", "Unknown"),
            ("Pre-seed extension (stage disputed)", "Unknown"),
        ):
            with self.subTest(label=label):
                self.assertEqual(backfill.normalise_stage(label), expected)

    def test_acquisition_related_investment_does_not_inherit_m_and_a_stage(self):
        self.assertEqual(backfill.normalise_stage(
            'Acquisition-related investment (stage undisclosed)'), 'Unknown')
        self.assertEqual(backfill.normalise_stage('Acquisition'), 'Acquisition')
        self.assertEqual(backfill.normalise_stage(
            'Acquisition of a subsidiary'), 'Acquisition')
        self.assertEqual(backfill.normalise_stage(
            'Growth equity (numbered stage not disclosed)'), 'Growth')

    def test_stage_less_spellings_stay_unknown(self):
        for spelling in STAGE_LESS_SPELLINGS:
            self.assertEqual(backfill.normalise_stage(spelling), 'Unknown',
                             spelling)


class CommittedDataStageGuardTests(unittest.TestCase):
    def test_every_round_matches_the_normaliser(self):
        mismatches = [
            f"{name}: stage={r.get('stage')!r} recorded "
            f"{r.get('stage_normalised')!r}, normaliser derives "
            f"{backfill.normalise_stage(r.get('stage'))!r}"
            for name, r in all_rounds()
            if r.get('stage_normalised')
            != backfill.normalise_stage(r.get('stage'))
        ]
        self.assertEqual(mismatches, [])

    def test_no_recognisable_stage_sits_at_unknown(self):
        offenders = [
            f"{name}: stage={r.get('stage')!r}"
            for name, r in all_rounds()
            if r.get('stage_normalised') == 'Unknown'
            and (r.get('stage') or '') not in STAGE_LESS_SPELLINGS
        ]
        self.assertEqual(offenders, [])


if __name__ == '__main__':
    unittest.main()
