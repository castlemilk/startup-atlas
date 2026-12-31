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
    # Bizible round added by C10 slice EK (31 Dec 2026): the source
    # reports a funding round without naming a stage, the same
    # situation as "Funding round (stage not stated)".
    'Funding round (stage not named in source)',
    'Funding round (stage undisclosed)',
    # Biconomy and Big Health rounds added by C10 slice EI (31 Dec 2026):
    # the sources describe strategic rounds whose stage was not disclosed;
    # the spelling itself states no stage was disclosed, exactly like
    # "Funding round (stage undisclosed)".
    'Funding round (strategic, stage undisclosed)',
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
    # Backfill rounds landed 11-12 Dec 2026 (5B, Databricks and Stripe):
    # "Stage undisclosed" states no stage was disclosed, "Strategic
    # funding" describes the investor's intent rather than a priced
    # equity stage, and the normaliser's controlled vocabulary does
    # not extend to "Series I", so all three sit at Unknown.
    'Stage undisclosed',
    'Strategic funding',
    'Series I',
    # Descriptive labels landed by the C10 thin-record slices through
    # 15 Dec 2026 (338 rounds at Unknown failing this guard): the
    # normaliser now reads the stage a label states (leading
    # Seed/Pre-Seed/Angel, an unambiguous Series mention, explicit
    # debt/secondary/merger/public-offering/SPAC/token-sale labels),
    # and the spellings below are the remainder — generic financing
    # descriptors, strategic-investment labels (intent, not a stage),
    # combined rounds stating two stages, mixed equity-and-debt
    # labels, and guarded Series mentions (post-/mislabelled/
    # database-labelled) that state no single priced equity stage.
    # 'Convertible notes (debt)' left this set in the same change: a
    # label that states (debt) states its instrument, exactly like
    # 'Debt facility', so it now normalises to Debt.
    '4.75% Convertible Subordinated Notes due 2006 (Rule 144A)',
    'Additional angel/seed round',
    'Additional financing',
    'Additional funding (first close)',
    'Additional funding (stage unnamed)',
    'Additional funding (undisclosed, no stage label)',
    'Angel / seed round',
    'Angel and Series A (combined total)',
    'Bank funding (type unspecified, pre-Series A)',
    'Combined Series A and Series B',
    'Convertible note',
    'Corporate round (SF Express)',
    # Birchal rounds added by C10 slice EJ (31 Dec 2026): Australian
    # crowd-sourced funding offers are a regulated retail instrument,
    # not a priced equity stage.
    'Crowd-sourced funding (CSF) offer',
    'Current round (amount undisclosed)',
    'Down round (cramdown, no stage announced)',
    'Down round (reported)',
    'Early funding (multiple rounds combined)',
    'Early round (stage not announced)',
    'Early round (unlabelled in source)',
    'Early rounds before Series D (cumulative)',
    'Equity and debt financing',
    'Equity and venture debt financing',
    'Equity financing',
    'Equity funding',
    # Bitwise Asset Management round added by C10 slice EK (31 Dec
    # 2026): the source reports an equity raise without naming a stage.
    'Equity raise (stage not named in source)',
    'Equity investment',
    'Equity offering (SEC Form D)',
    'Extension / strategic raise (unlabelled as reported)',
    'Extension round',
    'Extension to 2023 round',
    'Financing',
    'Financing (debt + equity)',
    'Financing (no letter announced)',
    'Financing (no stage label, amount undisclosed)',
    'Financing (private placement of convertible preferred stock)',
    'Financing round',
    'First external financing',
    'First funding round',
    'First institutional round',
    'First round',
    'First round (as Cohere Networks)',
    'First round (labelled Series A in databases)',
    'First round (later Series A)',
    'First venture round',
    'Follow-on financing (strategic, unlabelled)',
    'Formation round (strategic, unpriced convertible notes)',
    'Funding',
    'Funding (stage undisclosed, cumulative to launch)',
    'Funding round (SEC filing, partial/amended offering)',
    'Funding round (incl. employee cash-out/secondary)',
    'Funding round (no series label announced)',
    'Funding round (post-Series H; often mislabelled Series H)',
    'Funding round (unlabelled)',
    'Funding round (unlabelled; reported elsewhere as Series A-II / Series B)',
    'Funding round incl. loan (stage undisclosed)',
    'Initial funding',
    'Initial funding (AdaptiveBlue)',
    'Initial round',
    'Internal round',
    'Investment',
    'Investment (SoftBank Vision Fund)',
    # Biophoundry round added by C10 slice EJ (31 Dec 2026): the source
    # names the investing fund and no round stage.
    'Investment (Tulane Ventures)',
    'Investment (no stage label announced)',
    'Investment (no stage label announced, undisclosed)',
    'Investment round',
    'Late-stage private investment (preferred stock)',
    'Late-stage private investment (two-part)',
    'Later-stage VC (database-only)',
    'Majority investment',
    'Majority investment (undisclosed)',
    'Matched funding (Maori Development Fund)',
    # ArrowPoint Communications round landed by C10 slice DS
    # (29 Dec 2026): the contemporaneous source's own term for the
    # small December 1998 raise names no priced equity stage.
    'Mini round',
    'New capital (mixed equity, customer-value and warehouse)',
    'New funding (no series label announced)',
    'New funding (unlabelled)',
    'Predecessor (Linguee) pre-seed + seed (undisclosed)',
    # Bluepha round added by C10 slice EO (31 Dec 2026): "Pre-A" is the
    # source's own stage label for the 2018 round (a Chinese Pre-A
    # round); the normaliser maps Pre-Seed and Pre-Series A/B but has
    # no mapping for the bare Pre-A label, so the round sits at Unknown
    # with the faithful spelling approved here.
    'Pre-A',
    'Private equity majority recapitalisation',
    'Private financing',
    'Private investment (tranche of open round)',
    'Private placement',
    'Private placement / PIPE',
    # Biconomy round added by C10 slice EI (31 Dec 2026): a SAFT is a
    # token-forward instrument sold by the company, not a priced equity
    # stage.
    'Private round (SAFT)',
    # bitsCrunch round added by C10 slice EK (31 Dec 2026): the
    # company's own announcement frames a private token round sold by
    # the company itself; a token round is not a priced equity stage.
    'Private token round',
    'Recapitalisation financing',
    'Recapitalisation round',
    # BioSerenity and Birchbox rounds added by C10 slice EJ (31 Dec
    # 2026): recapitalisations change the ownership structure; neither
    # source names a priced equity stage.
    'Recapitalisation (majority stake)',
    'Recapitalisation (takeover investment)',
    'Round (unlabelled)',
    'Second round',
    'Second strategic investment (MEXC Ventures)',
    'Second venture round',
    'Second-round financing',
    'Seed + Series A (combined announcement)',
    'Seed + Series A (combined early funding)',
    'Seed + Series A (combined)',
    'Seed / Series A / strategic (cumulative disclosed total)',
    'Seed and Series A',
    'Seed and Series A (combined announcement)',
    'Seed and Series A (combined)',
    'Seed and private token sale (combined)',
    'Seed/angel',
    'Series A/B combined (disclosed on emergence from stealth)',
    'Shutdown',
    'Step-up funding',
    'Strategic (token-linked contribution)',
    'Strategic collaboration',
    'Strategic convertible preferred investment',
    'Strategic equity investment',
    'Strategic equity investment (Honda)',
    'Strategic equity investment (UBS, undisclosed amount)',
    'Strategic equity round',
    'Strategic extension (undisclosed)',
    'Strategic financing',
    'Strategic investment (CVC, undisclosed)',
    'Strategic investment (Express Employment Professionals)',
    'Strategic investment (MEXC Ventures)',
    'Strategic investment (MUFG, undisclosed)',
    'Strategic investment (Nikkei)',
    'Strategic investment (SoftBank Vision Fund)',
    'Strategic investment (Square)',
    'Strategic investment (Xero)',
    'Strategic investment (as Republic Realm)',
    'Strategic investment (no series label announced)',
    'Strategic investment (ongoing round)',
    'Strategic investment (tranche of open round)',
    'Strategic investment (undisclosed)',
    'Strategic investment (undisclosed, post-Series D)',
    'Strategic investment (with Caffeine Studios JV)',
    'Strategic investments (post-Series C)',
    'Strategic minority investment',
    'Strategic round',
    'Strategic stake (undisclosed)',
    'Synthetic royalty funding agreement (contingent)',
    'Third round',
    'Third venture round',
    'Two early rounds (cumulative)',
    'Venture round',
    'Venture round (database-only)',
    'Venture round (labelled Series B in databases)',
    'Venture round (partially secondary)',
    'Venture round (second funding round)',
    'Venture round (stage not disclosed)',
    'Venture round (stage undisclosed)',
    'Venture round (unlabelled in press)',
    'Venture round (unlabelled)',
    'Venture round, initial close (undisclosed)',
    'Zero Coupon Convertible Subordinated Notes due 2023 (private placement)',
    # Slice AN rounds landed in PR #1725 (16 Dec 2026) while this fix
    # was being prepared: generic/strategic descriptors and a literal
    # 'Unknown', none stating a priced equity stage.
    'Early funding (KfW ERP-Startfonds)',
    'Strategic capital increase',
    'BMW-Daimler Your Now joint venture (strategic)',
    'Strategic investment (Roche)',
    'Strategic convertible note (Exact Sciences)',
    'Strategic equity instrument / convertible note (Roche)',
    'Unknown',
    'Strategic investment (Tata Motors)',
    # D-range C10 slices landed 17 Dec 2026 (Diem, Digg, Diverge
    # Health, Divibank, Divide, Do): every round's own note records
    # that no priced stage was stated — a founding-member commitment
    # (explicitly not a venture round), an inside round, undisclosed
    # backing, an additional round whose database Series A label was
    # not adopted, a QPrize convertible note (like 'Convertible
    # note' above), and incubation with no accelerator terms imputed.
    'Founding-member commitment',
    'Inside venture round',
    'Undisclosed backing',
    'Additional funding round (stage undisclosed)',
    'Convertible note (QPrize)',
    'Incubation / undisclosed backing',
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
        self.assertEqual(backfill.normalise_stage('Pre-Series B'), 'Pre-Series B')
        self.assertEqual(backfill.normalise_stage('Pre-Series B extension'), 'Pre-Series B')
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

    def test_descriptive_labels_read_their_stated_stage(self):
        # C10 thin-record slices landed descriptive labels verbatim;
        # each states its stage inside the label.
        cases = {
            'Seed (undisclosed)': 'Seed',
            'Seed (called Series A at announcement)': 'Seed',
            'Pre-seed (undisclosed)': 'Pre-Seed',
            'Angel': 'Angel',
            'Angel (convertible note)': 'Angel',
            'Series A1': 'Series A',
            'Series A+ (extension)': 'Series A',
            'Equity round (reported as Series D)': 'Series D',
            'Financing (retrospectively Series C)': 'Series C',
            'Strategic investment (Series C continuation, undisclosed)':
                'Series C',
            'Debt facility': 'Debt',
            'Convertible notes (debt)': 'Debt',
            'Employee tender offer (secondary, undisclosed)': 'Secondary',
            'Follow-on public offering': 'Public offering',
            'SPAC merger / PIPE': 'SPAC',
            'CoinList token sale': 'Token sale',
            'All-stock merger with Fivetran (undisclosed)': 'Acquisition',
            'Y Combinator Winter 2019': 'Accelerator',
            'SAFE financing': 'SAFE',
        }
        for label, expected in cases.items():
            with self.subTest(label=label):
                self.assertEqual(backfill.normalise_stage(label), expected)

    def test_combined_and_guarded_labels_stay_unknown(self):
        for label in ('Seed and Series A', 'Angel / seed round',
                      'Combined Series A and Series B',
                      'Funding round (post-Series H; often mislabelled '
                      'Series H)',
                      'Venture round (labelled Series B in databases)',
                      'First round (later Series A)',
                      'Equity and debt financing',
                      'Strategic investment (undisclosed)',
                      'Venture round'):
            with self.subTest(label=label):
                self.assertEqual(backfill.normalise_stage(label), 'Unknown')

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
