"""Tests for the human-in-the-loop validation queue (design section 5).

Loads scripts/build-review-queue.py via importlib (the tests/test_graph.py
pattern). All fixtures are built in tempfile dirs; nothing reads the live
crawl artifact or the repo data dir.
"""

from copy import deepcopy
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


queue_mod = load("atlas_review_queue", "scripts/build-review-queue.py")


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class FixtureCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self._testMethodName)
        self._td = __import__("tempfile").TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        base = Path(self._td.name)
        self.data_dir = base / "data"
        self.artifact = base / "artifact"
        self.queue_path = base / "queue.json"
        self.identity_path = base / "identity.json"
        write_json(self.data_dir / "partners-reviewed.json", {
            "Square Peg": {"website": "https://www.squarepegcap.com/",
                           "description": "VC firm."},
            "Airtree": {"website": "https://www.airtree.vc/",
                        "description": "VC firm."},
        })
        write_json(self.data_dir / "partner-leads.json", ["Accel"])
        write_json(self.data_dir / "startup-research.json", {
            "startups": [
                {"name": "Gilmour Space",
                 "website": "https://www.gilmourspace.com/"},
                {"name": "Canva", "website": "https://www.canva.com/"},
            ]})
        write_json(self.data_dir / "graph.json", {
            "version": 1, "entities": [], "edges": [
                {"from": "partner:airtree", "to": "startup:canva",
                 "kind": "supports", "description": "Listed in portfolio",
                 "source": "https://www.airtree.vc/companies",
                 "confidence": 0.30},
                {"from": "partner:square-peg", "to": "startup:canva",
                 "kind": "supports", "description": "Listed in portfolio",
                 "source": "https://www.squarepegcap.com/portfolio",
                 "confidence": 0.80},
            ], "funding_rounds": [], "articles": []})
        write_json(self.artifact / "latest-partners.json", {
            "candidates": [
                {"name": "Square Peg Capital", "reported_type": "Venture Capital",
                 "provider": "Test", "source_url": "https://example.com/dir",
                 "website_candidate": "", "existing_lead_exact": False},
                {"name": "Airtree", "reported_type": "Venture Capital",
                 "provider": "Test", "source_url": "https://example.com/dir",
                 "website_candidate": "", "existing_lead_exact": False},
            ]})
        write_json(self.artifact / "latest-profiles.json", {
            "candidates": [
                {"partner": "Airtree", "kind": "companies",
                 "name": "Gilmour Space Technologies",
                 "candidate_url": "https://www.airtree.vc/portfolio/gilmour",
                 "source_url": "https://www.airtree.vc/portfolio"},
                {"partner": "Airtree", "kind": "companies", "name": "Canva",
                 "candidate_url": "https://www.airtree.vc/portfolio/canva",
                 "source_url": "https://www.airtree.vc/portfolio"},
                {"partner": "Square Peg", "kind": "companies",
                 "name": "NewCo One",
                 "candidate_url": "https://example.com/newco-one",
                 "source_url": "https://example.com/portfolio"},
            ]})
        write_json(self.artifact / "latest-news.json", {
            "candidates": [
                {"startup": "Airwallex",
                 "title": "Airwallex secures $320 million in Series H funding",
                 "url": "https://example.com/news/airwallex-series-h",
                 "discovered_from": "https://example.com/newsroom",
                 "published_hint": "2026-11-20",
                 "checked_at": "2026-11-23T07:14:55+00:00",
                 "amount_mentions": [
                     {"mention": "$320 million",
                      "normalised": {"value": 320000000.0,
                                     "currency": None}},
                     {"mention": "$11 billion",
                      "normalised": {"value": 11000000000.0,
                                     "currency": None}},
                 ]},
                {"startup": "Bugcrowd",
                 "title": "Bugcrowd launches a new product",
                 "url": "https://example.com/news/bugcrowd-launch",
                 "discovered_from": "https://example.com/newsroom",
                 "published_hint": "", "checked_at": "2026-11-23T07:14:57+00:00",
                 "amount_mentions": []},
            ]})

    def build(self, run="44"):
        return queue_mod.build(self.artifact, run, self.queue_path,
                               self.data_dir)


class GuardTests(unittest.TestCase):
    def test_self_merge_is_never_plausible(self):
        self.assertFalse(queue_mod.merge_is_plausible(
            "partner:greylock", "partner:greylock"))

    def test_generic_token_only_match_is_not_plausible(self):
        self.assertFalse(queue_mod.merge_is_plausible(
            "partner:1616-ventures", "partner:645-ventures"))
        self.assertFalse(queue_mod.merge_is_plausible(
            "partner:acir-foundation", "partner:foundation"))

    def test_distinctive_token_match_is_plausible(self):
        self.assertTrue(queue_mod.merge_is_plausible(
            "partner:square-peg-capital", "partner:square-peg"))
        self.assertTrue(queue_mod.merge_is_plausible(
            "startup:gilmour-space-technologies",
            "startup:gilmour-space"))

    def test_slug_containment_match_is_plausible(self):
        self.assertTrue(queue_mod.merge_is_plausible(
            "partner:box-group", "partner:boxgroup"))
        self.assertTrue(queue_mod.merge_is_plausible(
            "partner:ycombinator", "partner:y-combinator"))

    def test_website_naming_another_company_is_flagged(self):
        # #1474: Carbogenics queued with Carcinotech's website.
        self.assertTrue(queue_mod.website_belongs_to_other_company(
            "carbogenics", "https://www.carcinotech.com/",
            {"carbogenics", "carcinotech"}))
        # Two-label suffixes resolve to the registrable label.
        self.assertTrue(queue_mod.website_belongs_to_other_company(
            "carbogenics", "https://www.carcinotech.co.uk/",
            {"carcinotech"}))

    def test_news_host_and_domain_units(self):
        # #1385 units: publication-host detection (subdomains and
        # two-label suffixes), generic host labels, website-domain
        # normalisation (scheme/www/bare domain), and the
        # same-domain + name-variant conjunction.
        self.assertTrue(queue_mod.is_news_publication_url(
            "http://blogs.wsj.com/digits/2013/03/23/x/"))
        self.assertTrue(queue_mod.is_news_publication_url(
            "https://www.smh.com.au/business/x"))
        self.assertFalse(queue_mod.is_news_publication_url(
            "https://www.capimoney.com/"))
        self.assertTrue(queue_mod.is_news_host_lead_name(
            "blogs", ["http://blogs.wsj.com/digits/x"]))
        self.assertTrue(queue_mod.is_news_host_lead_name(
            "wsj", ["https://www.wsj.com/articles/x"]))
        self.assertFalse(queue_mod.is_news_host_lead_name(
            "WiFiSLAM", ["http://blogs.wsj.com/digits/x"]))
        self.assertTrue(queue_mod.is_subdomain_token_name(
            "blogs", ["https://startx.com/companies"]))
        self.assertTrue(queue_mod.is_subdomain_token_name(
            "news", ["https://startx.com/companies"]))
        self.assertEqual(
            queue_mod.normalise_website_domain("capimoney.com"),
            "capimoney.com")
        self.assertEqual(queue_mod.normalise_website_domain(
            "https://www.capimoney.com/"), "capimoney.com")
        self.assertEqual(queue_mod.normalise_website_domain(
            "http://capimoney.com:8080/about"), "capimoney.com")
        self.assertNotEqual(queue_mod.normalise_website_domain(
            "https://app.capimoney.com/"), "capimoney.com")
        self.assertTrue(queue_mod.same_domain_name_variant(
            "capi", "capimoney.com",
            "capi-money", "https://www.capimoney.com/"))
        self.assertFalse(queue_mod.same_domain_name_variant(
            "acme", "https://shared.example.com",
            "globex", "https://www.shared.example.com/"))
        self.assertFalse(queue_mod.same_domain_name_variant(
            "capi", "https://capi.example.com",
            "capi-money", "https://www.capimoney.com/"))

    def test_own_or_abbreviated_website_is_not_flagged(self):
        self.assertFalse(queue_mod.website_belongs_to_other_company(
            "carbogenics", "https://www.carbogenics.com/",
            {"carbogenics", "carcinotech"}))
        # Abbreviated/rebranded domains never exact-match another
        # company's slug, so they stay queued for human review.
        self.assertFalse(queue_mod.website_belongs_to_other_company(
            "amber-therapeutics", "https://amber-tx.com/",
            {"amber-therapeutics", "beacon-therapeutics"}))
        self.assertFalse(queue_mod.website_belongs_to_other_company(
            "carbogenics", "", {"carcinotech"}))


class BuildTests(FixtureCase):
    def test_generic_only_merge_is_not_queued(self):
        # "Apex Ventures" shares only the generic token "ventures" with
        # the reviewed "Index Ventures": the matcher scores it in the
        # review band, but the queue guard drops it.
        reviewed = json.loads(
            (self.data_dir / "partners-reviewed.json").read_text())
        reviewed["Index Ventures"] = {"website": "https://indexventures.com/",
                                      "description": "VC firm."}
        write_json(self.data_dir / "partners-reviewed.json", reviewed)
        partners = json.loads(
            (self.artifact / "latest-partners.json").read_text())
        partners["candidates"].append(
            {"name": "Apex Ventures", "reported_type": "Venture Capital",
             "provider": "Test", "source_url": "https://example.com/dir",
             "website_candidate": "", "existing_lead_exact": False})
        write_json(self.artifact / "latest-partners.json", partners)
        _, added, _ = self.build()
        self.assertFalse(any(e["id"] == "merge:partner:apex-ventures"
                             for e in added))

    def test_self_merge_is_not_queued(self):
        # "Greylock" is a registry entity (via identity.json) but not a
        # lead or reviewed partner, so the matcher proposes it against
        # itself; the guard drops the self-merge.
        write_json(self.data_dir / "identity.json", {
            "version": 1, "generated_at": "2026-11-23T00:00:00Z",
            "source_revision": None,
            "entities": {
                "partner:greylock": {
                    "name": "Greylock", "kind": "partner", "aliases": [],
                    "identity_key": "greylock.com",
                    "identity_basis": "website-host", "merged_from": [],
                    "updated_at": "2026-11-23T00:00:00Z"}},
            "merges": []})
        partners = json.loads(
            (self.artifact / "latest-partners.json").read_text())
        partners["candidates"].append(
            {"name": "Greylock", "reported_type": "Venture Capital",
             "provider": "Test", "source_url": "https://example.com/dir",
             "website_candidate": "", "existing_lead_exact": False})
        write_json(self.artifact / "latest-partners.json", partners)
        _, added, _ = self.build()
        self.assertFalse(any(e["id"] == "merge:partner:greylock"
                             for e in added))

    def test_producers_emit_expected_kinds(self):
        queue, added, skipped = self.build()
        by_kind = {}
        for entry in added:
            by_kind.setdefault(entry["kind"], []).append(entry)
        # Two review-band merges: Square Peg Capital + Gilmour Space Tech.
        self.assertEqual(len(by_kind.get("merge", [])), 2)
        self.assertTrue(all(0.65 <= e["confidence"] <= 0.90
                            for e in by_kind["merge"]))
        # One low-confidence edge (0.30); the 0.80 edge is not queued.
        self.assertEqual(len(by_kind.get("edge", [])), 1)
        self.assertEqual(by_kind["edge"][0]["confidence"], 0.30)
        # One draft funding fact (Airwallex Series H); the product
        # launch has no funding signal and is not queued.
        self.assertEqual(len(by_kind.get("fact", [])), 1)
        draft = by_kind["fact"][0]["draft_round"]
        self.assertEqual(draft["startup"], "Airwallex")
        self.assertEqual(draft["amount"], 320000000.0)
        self.assertEqual(draft["stage"], "Series H")
        self.assertEqual(draft["date"], "2026-11-20")
        # One startup-lead (NewCo One); Canva is already in the index
        # and Gilmour Space Technologies is proposed as a merge, not a lead.
        self.assertEqual(len(by_kind.get("startup-lead", [])), 1)
        self.assertEqual(by_kind["startup-lead"][0]["subject"],
                         "startup:newco-one")
        self.assertEqual(skipped, 0)

    def _bio_row(self, name, company, url, reason):
        return {"partner": company, "company": company,
                "kind": "professional-bio", "name": name,
                "candidate_url": "https://example.com/team",
                "source_url": "https://example.com/team",
                "checked_at": "2026-11-25T21:10:00+00:00",
                "role": "Co-founder", "bio": "Builds things.",
                "social_candidates": [],
                "headshot_candidate": {
                    "candidate_url": url,
                    "source_url": "https://example.com/team",
                    "status": "not_fetched", "review_required": True,
                    "reason": reason}}

    def test_headshots_come_from_company_profiles_artifact(self):
        # professional-bio rows are emitted by the company-profiles
        # mode, not profiles mode: the producer must read that artifact
        # or no headshot can ever queue (round-2 critique F1).
        write_json(self.artifact / "latest-company-profiles.json", {
            "candidates": [
                self._bio_row("Melanie Perkins", "Canva",
                              "https://example.com/melanie.jpg",
                              "Rights and image review required"),
                self._bio_row("Casey Ellis", "Bugcrowd",
                              "https://cdn.example.net/casey.jpg",
                              "External asset host requires separate review"),
                # A bio row without a headshot candidate is not queued.
                {"company": "Canva", "kind": "professional-bio",
                 "name": "No Photo", "source_url": "https://example.com/t"},
            ]})
        queue, added, skipped = self.build()
        headshots = [e for e in added if e["kind"] == "headshot"]
        self.assertEqual(len(headshots), 2)
        by_subject = {e["subject"]: e for e in headshots}
        same_host = by_subject["person:melanie-perkins"]
        self.assertEqual(same_host["confidence"], 0.80)
        self.assertEqual(same_host["headshot"]["candidate_url"],
                         "https://example.com/melanie.jpg")
        self.assertEqual(same_host["headshot"]["company"], "Canva")
        external = by_subject["person:casey-ellis"]
        self.assertEqual(external["confidence"], 0.50)

    def test_headshots_deduped_across_artifacts(self):
        row = self._bio_row("Melanie Perkins", "Canva",
                            "https://example.com/melanie.jpg",
                            "Rights and image review required")
        write_json(self.artifact / "latest-company-profiles.json",
                   {"candidates": [row]})
        write_json(self.artifact / "latest-profiles.json", {
            "candidates": [
                *json.loads((self.artifact / "latest-profiles.json")
                            .read_text(encoding="utf-8"))["candidates"],
                row]})
        queue, added, skipped = self.build()
        headshots = [e for e in added if e["kind"] == "headshot"]
        self.assertEqual(len(headshots), 1)

    def test_headshots_skip_founders_with_recorded_photo(self):
        # Coverage rule: a founder who already records a photo_url in
        # the reviewed data is not a gap and must never queue, however
        # often the crawl re-captures a candidate for them. A founder
        # with no recorded photo still queues.
        write_json(self.data_dir / "startup-research.json", {
            "startups": [
                {"name": "Gilmour Space",
                 "website": "https://www.gilmourspace.com/"},
                {"name": "Canva", "website": "https://www.canva.com/",
                 "founders": [{"name": "Melanie Perkins",
                               "photo_url":
                                   "https://example.com/melanie.png"}]},
            ]})
        write_json(self.artifact / "latest-company-profiles.json", {
            "candidates": [
                self._bio_row("Melanie Perkins", "Canva",
                              "https://example.com/melanie.jpg",
                              "Rights and image review required"),
                self._bio_row("Casey Ellis", "Bugcrowd",
                              "https://cdn.example.net/casey.jpg",
                              "External asset host requires separate review"),
            ]})
        queue, added, skipped = self.build()
        headshots = [e for e in added if e["kind"] == "headshot"]
        self.assertEqual([e["subject"] for e in headshots],
                         ["person:casey-ellis"])

    def test_headshots_come_from_portraits_artifact(self):
        # The portraits mode carries the same bio rows plus staging;
        # when it is the only artifact present (company-profiles step
        # failed or was reused), headshots must still queue.
        write_json(self.artifact / "latest-portraits.json", {
            "candidates": [
                self._bio_row("Melanie Perkins", "Canva",
                              "https://example.com/melanie.jpg",
                              "Rights and image review required"),
            ]})
        queue, added, skipped = self.build()
        headshots = [e for e in added if e["kind"] == "headshot"]
        self.assertEqual(len(headshots), 1)
        self.assertEqual(headshots[0]["subject"], "person:melanie-perkins")

    def test_dedup_on_rerun(self):
        _, added_first, _ = self.build()
        queue, added_second, skipped_second = self.build()
        self.assertEqual(len(added_second), 0)
        self.assertGreater(skipped_second, 0)
        self.assertEqual(len(queue["entries"]), len(added_first))

    def test_rejected_entry_never_reproposed_for_identical_evidence(self):
        queue, added, _ = self.build()
        lead = next(e for e in added
                    if e["kind"] == "startup-lead"
                    and e["subject"] == "startup:newco-one")
        queue_mod.decide(queue, lead["id"], "rejected", "tester",
                         "not a real startup")
        queue_mod.save_queue(queue, self.queue_path)
        queue2, added2, _ = self.build()
        self.assertFalse(any(e["id"] == lead["id"] for e in added2))
        self.assertFalse(any(e["kind"] == "startup-lead"
                             for e in added2))
        self.assertEqual(
            next(e for e in queue2["entries"]
                 if e["id"] == lead["id"])["status"], "rejected")

    def test_rejected_entry_reproposed_when_evidence_changes(self):
        queue, added, _ = self.build()
        lead = next(e for e in added
                    if e["kind"] == "startup-lead"
                    and e["subject"] == "startup:newco-one")
        queue_mod.decide(queue, lead["id"], "rejected", "tester",
                         "not a real startup")
        queue_mod.save_queue(queue, self.queue_path)
        profiles = json.loads(
            (self.artifact / "latest-profiles.json").read_text())
        for row in profiles["candidates"]:
            if row["name"] == "NewCo One":
                row["source_url"] = "https://example.com/other-portfolio"
        write_json(self.artifact / "latest-profiles.json", profiles)
        _, added2, _ = self.build()
        reproposed = [e for e in added2 if e["kind"] == "startup-lead"]
        self.assertEqual(len(reproposed), 1)
        self.assertNotEqual(reproposed[0]["id"], lead["id"])

    def test_startup_lead_cap_of_100(self):
        rows = []
        for i in range(150):
            rows.append({"partner": "Airtree", "kind": "companies",
                         "name": f"CapTest {i:03d}",
                         "candidate_url": f"https://example.com/cap{i}",
                         "source_url": "https://example.com/portfolio"})
        write_json(self.artifact / "latest-profiles.json",
                   {"candidates": rows})
        # Reviewed startup-research still excludes only Canva/Gilmour.
        _, added, _ = self.build()
        leads = [e for e in added if e["kind"] == "startup-lead"]
        self.assertEqual(len(leads), 100)

    def test_polluted_lead_names_are_cleaned_to_company_name(self):
        # #462: run-44 style labels bake a theme heading and/or the
        # company's marketing description into the name. The queue key
        # must be the company name only, derived from the profile URL.
        rows = [
            {"partner": "Main Sequence", "kind": "companies",
             "name": "Decarbonise the planet Avarni AI-powered carbon "
                     "management for your supply chain",
             "candidate_url": "https://www.mseq.vc/portfolio/avarni",
             "source_url": "https://www.mseq.vc/portfolio"},
            {"partner": "Brandon Capital", "kind": "companies",
             "name": "Currus Biologics Developing the next generation "
                     "of CAR T-cell therapies to treat solid cancers",
             "candidate_url":
                 "https://brandoncapital.vc/portfolio/currus-biologics/",
             "source_url": "https://brandoncapital.vc/investment-portfolio/"},
            # A genuinely long name whose slug words do not appear in
            # the text is left untouched.
            {"partner": "Airtree", "kind": "companies",
             "name": "Some Very Long Named Australian Technology "
                     "Company Holdings Group",
             "candidate_url": "https://example.com/portfolio/other-co",
             "source_url": "https://example.com/portfolio"},
        ]
        write_json(self.artifact / "latest-profiles.json",
                   {"candidates": rows})
        _, added, _ = self.build()
        leads = {e["subject_key"] for e in added
                 if e["kind"] == "startup-lead"}
        self.assertEqual(leads, {
            "avarni", "currus-biologics",
            "some-very-long-named-australian-technology-company-holdings-group",
        })

    def test_theme_pages_are_not_startup_leads(self):
        # #460: Madrona's Companies nav lists theme pages (AI &
        # Intelligent Apps, Consumer & Marketplace, ...) that profile
        # other companies. A name built only from taxonomy words is a
        # theme label, never a company lead.
        rows = [
            {"partner": "Madrona", "kind": "companies",
             "name": "AI-Enabled Biotech",
             "candidate_url":
                 "https://www.madrona.com/companies/ai-enabled-biotech/",
             "source_url": "https://www.madrona.com/companies/"},
            {"partner": "Madrona", "kind": "companies",
             "name": "Consumer & Marketplace",
             "candidate_url":
                 "https://www.madrona.com/companies/consumer-marketplace/",
             "source_url": "https://www.madrona.com/companies/"},
            {"partner": "Madrona", "kind": "companies",
             "name": "Data & Infrastructure",
             "candidate_url":
                 "https://www.madrona.com/companies/data-infrastructure/",
             "source_url": "https://www.madrona.com/companies/"},
            # A real company on the same listing still leads.
            {"partner": "Madrona", "kind": "companies",
             "name": "Vilya",
             "candidate_url": "https://www.madrona.com/companies/vilya/",
             "source_url": "https://www.madrona.com/companies/"},
        ]
        write_json(self.artifact / "latest-profiles.json",
                   {"candidates": rows})
        _, added, _ = self.build()
        leads = {e["subject_key"] for e in added
                 if e["kind"] == "startup-lead"}
        self.assertEqual(leads, {"vilya"})

    def test_theme_category_pages_are_not_merges(self):
        # #1254: produce_merges had no theme guard at all, so
        # Madrona's category rows queued as merges — "AI & Intelligent
        # Apps" (a #460 theme label) and the single token "Security",
        # which is_theme_label misses because it needs two tokens.
        # Registry names the matcher would otherwise propose against
        # are added so the guard, not a lack of candidates, is what
        # keeps the category rows out.
        research = json.loads(
            (self.data_dir / "startup-research.json").read_text())
        research["startups"] += [
            {"name": "Security First",
             "website": "https://www.securityfirst.example/"},
            {"name": "AI Apps",
             "website": "https://www.ai-apps.example/"},
        ]
        write_json(self.data_dir / "startup-research.json", research)
        rows = [
            {"partner": "Madrona", "kind": "companies",
             "name": "Security",
             "candidate_url": "https://www.madrona.com/companies/security/",
             "source_url": "https://www.madrona.com/companies/"},
            {"partner": "Madrona", "kind": "companies",
             "name": "AI & Intelligent Apps",
             "candidate_url":
                 "https://www.madrona.com/companies/ai-intelligent-apps/",
             "source_url": "https://www.madrona.com/companies/"},
            # A real company row on the same listing still proposes.
            {"partner": "Airtree", "kind": "companies",
             "name": "Gilmour Space Technologies",
             "candidate_url": "https://www.airtree.vc/portfolio/gilmour",
             "source_url": "https://www.airtree.vc/portfolio"},
        ]
        write_json(self.artifact / "latest-profiles.json",
                   {"candidates": rows})
        entries = queue_mod.produce_merges(
            self.artifact, self.data_dir, "44")
        subjects = {e["subject"] for e in entries}
        self.assertNotIn("startup:security", subjects)
        self.assertNotIn("startup:ai-intelligent-apps", subjects)
        self.assertIn("startup:gilmour-space-technologies", subjects)

    def test_is_theme_or_category_label_unit(self):
        guard = queue_mod.is_theme_or_category_label
        self.assertTrue(guard("Security"))
        self.assertTrue(guard("AI & Intelligent Apps"))
        self.assertTrue(guard("Data & Infrastructure"))
        # Real single-word companies are not taxonomy words.
        self.assertFalse(guard("Clerk"))
        self.assertFalse(guard("Cohesity"))
        self.assertFalse(guard("Vilya"))
        # The two-token guard used for leads is unchanged (#460).
        self.assertFalse(queue_mod.is_theme_label("Security"))

    def test_listing_page_subject_is_not_a_startup_lead(self):
        # #460: the Partech "Full Profile" lead aggregated ~30
        # different companies' profile URLs as one subject's evidence.
        rows = [
            {"partner": "Partech", "kind": "companies",
             "name": "Full Profile",
             "candidate_url":
                 f"https://partechpartners.com/companies/company-{i}",
             "source_url": "https://partechpartners.com/companies"}
            for i in range(12)
        ]
        # The same company listed by several partners, one profile URL
        # each, is a genuine lead and survives the guard.
        for partner in ("Airtree", "Blackbird", "Square Peg"):
            rows.append(
                {"partner": partner, "kind": "companies",
                 "name": "Multi Partner Co",
                 "candidate_url":
                     f"https://{partner.lower().replace(' ', '')}.example"
                     "/portfolio/multi-partner-co",
                 "source_url":
                     f"https://{partner.lower().replace(' ', '')}.example"
                     "/portfolio"})
        write_json(self.artifact / "latest-profiles.json",
                   {"candidates": rows})
        _, added, _ = self.build()
        leads = {e["subject_key"] for e in added
                 if e["kind"] == "startup-lead"}
        self.assertEqual(leads, {"multi-partner-co"})

    def test_ui_label_is_not_a_startup_lead(self):
        # #501: a single "Full Profile" card slipped past the #460
        # listing guard (too few URLs to look like a listing scrape)
        # and queued as startup-lead:full-profile with the card's
        # company page as its website. UI link text is not a name:
        # the rows are dropped (fresh crawls slug-derive the real
        # company name at extraction), and a real lead alongside
        # them still queues.
        rows = [
            {"partner": "Partech", "kind": "companies",
             "name": "Full Profile",
             "candidate_url": "https://partechpartners.com/companies/co2-ai",
             "source_url": "https://partechpartners.com/companies"},
            {"partner": "Partech", "kind": "companies",
             "name": "( FULL PROFILE )",
             "candidate_url": "https://partechpartners.com/companies",
             "source_url": "https://partechpartners.com/companies"},
            {"partner": "Partech", "kind": "companies",
             "name": "Co2 Ai",
             "candidate_url": "https://partechpartners.com/companies/co2-ai",
             "source_url": "https://partechpartners.com/companies"},
        ]
        write_json(self.artifact / "latest-profiles.json",
                   {"candidates": rows})
        _, added, _ = self.build()
        leads = {e["subject_key"] for e in added
                 if e["kind"] == "startup-lead"}
        self.assertEqual(leads, {"co2-ai"})

    def test_neighbour_website_is_dropped_from_lead(self):
        # #1474: a multi-company portfolio page paired Carbogenics
        # with neighbouring entry Carcinotech's website. The lead
        # still queues, but without the other company's website;
        # Carcinotech keeps its own.
        rows = [
            {"partner": "Edinburgh Innovations", "kind": "companies",
             "name": "Carbogenics",
             "candidate_url": "https://edinburgh-innovations.ed.ac.uk/occ/carbogenics",
             "source_url": "https://edinburgh-innovations.ed.ac.uk/venture-investment/university-portfolio",
             "website": "https://www.carcinotech.com/"},
            {"partner": "Edinburgh Innovations", "kind": "companies",
             "name": "Carcinotech",
             "candidate_url": "https://edinburgh-innovations.ed.ac.uk/occ/carcinotech",
             "source_url": "https://edinburgh-innovations.ed.ac.uk/venture-investment/university-portfolio",
             "website": "https://www.carcinotech.com/"},
        ]
        write_json(self.artifact / "latest-profiles.json",
                   {"candidates": rows})
        _, added, _ = self.build()
        leads = {e["subject_key"]: e for e in added
                 if e["kind"] == "startup-lead"}
        self.assertEqual(set(leads), {"carbogenics", "carcinotech"})
        self.assertIsNone(leads["carbogenics"]["mentions"]["website"])
        self.assertEqual(leads["carcinotech"]["mentions"]["website"],
                         "https://www.carcinotech.com/")

    def test_news_host_lead_is_not_queued(self):
        # #1385 item 1: the StartX companies page linked a 2013 WSJ
        # Digits article; slugifying its host queued startup-lead:
        # blogs with the article as its website. The fake lead must
        # not queue, while a real company whose evidence includes
        # press coverage and whose website is its own still does.
        rows = [
            {"partner": "StartX", "kind": "companies", "name": "blogs",
             "candidate_url": "https://startx.com/companies",
             "source_url": "https://startx.com/companies",
             "website": "http://blogs.wsj.com/digits/2013/03/23/"
                        "apple-acquires-indoor-location-company-wifislam/"},
            {"partner": "StartX", "kind": "companies", "name": "news",
             "candidate_url": "https://startx.com/companies",
             "source_url": "https://startx.com/companies"},
            {"partner": "StartX", "kind": "companies",
             "name": "WiFiSLAM",
             "candidate_url": "https://startx.com/companies/wifislam",
             "source_url": "https://startx.com/companies",
             "website": "https://www.wifislam.example/"},
            # Real name, but the harvested "website" is the press
            # article: lead queues, website drops (evidence, not
            # the company's own site).
            {"partner": "StartX", "kind": "companies",
             "name": "IndoorCo",
             "candidate_url": "https://startx.com/companies/indoorco",
             "source_url": "https://startx.com/companies",
             "website": "https://www.wsj.com/articles/indoorco-raises"},
        ]
        write_json(self.artifact / "latest-profiles.json",
                   {"candidates": rows})
        _, added, _ = self.build()
        leads = {e["subject_key"]: e for e in added
                 if e["kind"] == "startup-lead"}
        self.assertEqual(set(leads), {"wifislam", "indoorco"})
        self.assertEqual(leads["wifislam"]["mentions"]["website"],
                         "https://www.wifislam.example/")
        self.assertIsNone(leads["indoorco"]["mentions"]["website"])

    def test_same_domain_name_variants_collapse_to_one_lead(self):
        # #1385 item 3: capi (capimoney.com) and capi-money
        # (https://www.capimoney.com/) are one company, Capi Money.
        # Same normalised domain + variant names collapse to the
        # better-named lead (capi-money matches the domain label),
        # absorbing the other's partners. Genuinely different names
        # on one shared domain are NOT collapsed.
        rows = [
            {"partner": "firstminute capital", "kind": "companies",
             "name": "Capi",
             "candidate_url": "https://vcinfo.io/investors/firstminute",
             "source_url": "https://vcinfo.io/investors/firstminute",
             "website": "capimoney.com"},
            {"partner": "Y Combinator", "kind": "companies",
             "name": "Capi Money",
             "candidate_url": "https://www.ycombinator.com/companies/capi-money",
             "source_url": "https://www.ycombinator.com/companies",
             "website": "https://www.capimoney.com/"},
            {"partner": "Example", "kind": "companies",
             "name": "Acme",
             "candidate_url": "https://example.vc/portfolio/acme",
             "source_url": "https://example.vc/portfolio",
             "website": "https://shared.example.com/"},
            {"partner": "Example", "kind": "companies",
             "name": "Globex",
             "candidate_url": "https://example.vc/portfolio/globex",
             "source_url": "https://example.vc/portfolio",
             "website": "https://www.shared.example.com"},
        ]
        write_json(self.artifact / "latest-profiles.json",
                   {"candidates": rows})
        _, added, _ = self.build()
        leads = {e["subject_key"]: e for e in added
                 if e["kind"] == "startup-lead"}
        self.assertEqual(set(leads), {"capi-money", "acme", "globex"})
        self.assertEqual(
            leads["capi-money"]["mentions"]["partners"],
            ["Y Combinator", "firstminute capital"])
        self.assertEqual(leads["capi-money"]["mentions"]["website"],
                         "https://www.capimoney.com/")

    def test_same_domain_variant_in_later_run_is_not_requeued(self):
        # #1385 item 3, cross-run: capi-money queued by one run
        # blocks the capi variant harvested by a later run (the two
        # real leads came from different harvests), while a
        # different name on the same domain still queues.
        def lead(key, website):
            entry = queue_mod._new_entry(
                f"startup-lead:{key}", "startup-lead",
                f"startup:{key}", key, [], ["https://example.vc/"],
                0.4, "run")
            entry["mentions"] = {"partners": [], "website": website}
            return entry

        queue = {"version": 1, "entries": []}
        self.assertTrue(queue_mod.add_entry(
            queue, lead("capi-money", "https://www.capimoney.com/")))
        self.assertFalse(queue_mod.add_entry(
            queue, lead("capi", "capimoney.com")))
        self.assertTrue(queue_mod.add_entry(
            queue, lead("globex", "https://capimoney.com/")))

    def test_harvest_artifacts_are_not_startup_leads(self):
        # #1083: three artifact shapes rejected in agent review —
        # a subdomain token as the company name (app.finvoice.co),
        # an OCR-mangled duplicate of a separately leaded company
        # ("ApoIIo.io" for Apollo), and legacy mega-cap names from
        # investor portfolio walls (AOL, Apple). A real lead on the
        # same listings still queues.
        rows = [
            {"partner": "StartX", "kind": "companies",
             "name": "app",
             "candidate_url": "https://app.finvoice.co",
             "source_url": "https://startx.com/companies"},
            {"partner": "SV Angel", "kind": "companies",
             "name": "ApoIIo.io",
             "candidate_url": "https://www.apollo.io",
             "source_url": "https://svangel.com/portfolio"},
            {"partner": "SV Angel", "kind": "companies",
             "name": "Apollo",
             "candidate_url": "https://www.apollo.io",
             "source_url": "https://svangel.com/portfolio"},
            {"partner": "Kleiner Perkins", "kind": "companies",
             "name": "AOL",
             "candidate_url": "https://www.aol.com",
             "source_url": "https://www.kleinerperkins.com/portfolio"},
            {"partner": "Matrix", "kind": "companies",
             "name": "Apple",
             "candidate_url": "https://www.apple.com",
             "source_url": "https://matrix.vc/portfolio"},
            {"partner": "StartX", "kind": "companies",
             "name": "Finvoice",
             "candidate_url": "https://app.finvoice.co",
             "source_url": "https://startx.com/companies"},
        ]
        write_json(self.artifact / "latest-profiles.json",
                   {"candidates": rows})
        _, added, _ = self.build()
        leads = {e["subject_key"] for e in added
                 if e["kind"] == "startup-lead"}
        self.assertEqual(leads, {"apollo", "finvoice"})

    def test_exit_status_tag_is_not_part_of_lead_name(self):
        # #1434: HTGF portfolio titles tag exited holdings in the
        # title ("c-LEcta (Exit)", "Fidlock (Exit)"); slugifying the
        # tag queued malformed leads (c-lecta-exit, fidlock-exit).
        # The lead keys on the company name alone, and a company
        # genuinely named with "Exit" still queues under its name.
        rows = [
            {"partner": "HTGF", "kind": "companies",
             "name": "Fidlock (Exit)",
             "candidate_url":
                 "https://www.htgf.de/en/portfolio/htgffamily/fidlock-2/",
             "source_url": "https://www.htgf.de/en/portfolio/"},
            {"partner": "HTGF", "kind": "companies",
             "name": "c-LEcta (Exited)",
             "candidate_url":
                 "https://www.htgf.de/en/portfolio/htgffamily/c-lecta-2/",
             "source_url": "https://www.htgf.de/en/portfolio/"},
            {"partner": "Example", "kind": "companies",
             "name": "Exit Games",
             "candidate_url": "https://example.vc/portfolio/exit-games",
             "source_url": "https://example.vc/portfolio"},
        ]
        write_json(self.artifact / "latest-profiles.json",
                   {"candidates": rows})
        _, added, _ = self.build()
        leads = {e["subject_key"] for e in added
                 if e["kind"] == "startup-lead"}
        self.assertEqual(leads, {"fidlock", "c-lecta", "exit-games"})

    def test_strip_status_tag_unit(self):
        strip = queue_mod.strip_status_tag
        self.assertEqual(strip("Fidlock (Exit)"), "Fidlock")
        self.assertEqual(strip("CCI Custom Cells Itzehoe (exit)"),
                         "CCI Custom Cells Itzehoe")
        self.assertEqual(strip("Exit Games"), "Exit Games")
        self.assertEqual(strip("Exit"), "Exit")
        self.assertEqual(strip("(Exit)"), "(Exit)")

    def test_subdomain_and_megacap_units(self):
        self.assertTrue(queue_mod.is_subdomain_token_name(
            "app", ["https://app.finvoice.co"]))
        self.assertTrue(queue_mod.is_subdomain_token_name(
            "Portal", ["https://example.com/portal"]))
        self.assertFalse(queue_mod.is_subdomain_token_name(
            "Finvoice", ["https://app.finvoice.co"]))
        self.assertFalse(queue_mod.is_subdomain_token_name(
            "App Academy", ["https://www.appacademy.io"]))
        self.assertTrue(queue_mod.is_legacy_megacap("Apple"))
        self.assertTrue(queue_mod.is_legacy_megacap("AOL"))
        self.assertFalse(queue_mod.is_legacy_megacap("Applecart"))
        self.assertEqual(queue_mod.confusable_key("apoiio-io"), "apollo")
        self.assertEqual(queue_mod.confusable_key("apollo"), "apollo")

    def test_is_ui_label_unit(self):
        self.assertTrue(queue_mod.is_ui_label("Full Profile"))
        self.assertTrue(queue_mod.is_ui_label("( FULL PROFILE )"))
        self.assertTrue(queue_mod.is_ui_label("Learn More"))
        self.assertFalse(queue_mod.is_ui_label("Full Circle"))
        self.assertFalse(queue_mod.is_ui_label("Profile Software"))

    def test_same_name_distinct_companies_are_split(self):
        # #487: two different Sydney startups share the name Alloy.
        # Blackbird's profile slug is alloy-index (Alloy, formerly
        # Index); Square Peg's is alloy (the robot-data company).
        # Keying leads on the name alone merged them into one lead.
        rows = [
            {"partner": "Blackbird Ventures", "kind": "companies",
             "name": "Alloy",
             "candidate_url":
                 "https://www.blackbird.vc/portfolio/alloy-index",
             "source_url": "https://www.blackbird.vc/portfolio"},
            {"partner": "Square Peg", "kind": "companies",
             "name": "Alloy",
             "candidate_url": "https://www.squarepeg.vc/portfolio/alloy",
             "source_url": "https://www.squarepeg.vc/portfolio"},
        ]
        write_json(self.artifact / "latest-profiles.json",
                   {"candidates": rows})
        _, added, _ = self.build()
        leads = {e["subject_key"]: e for e in added
                 if e["kind"] == "startup-lead"}
        self.assertEqual(set(leads), {"alloy", "alloy-index"})
        self.assertEqual(leads["alloy"]["mentions"]["partners"],
                         ["Square Peg"])
        self.assertEqual(leads["alloy-index"]["mentions"]["partners"],
                         ["Blackbird Ventures"])
        self.assertIn("https://www.squarepeg.vc/portfolio/alloy",
                      leads["alloy"]["evidence"])
        self.assertNotIn("https://www.blackbird.vc/portfolio/alloy-index",
                         leads["alloy"]["evidence"])
        self.assertIn("https://www.blackbird.vc/portfolio/alloy-index",
                      leads["alloy-index"]["evidence"])

    def test_same_company_slug_variants_stay_one_lead(self):
        # #487 guard-rail: generic-suffix slug variants of one company
        # (foo vs foo-labs) are one identity, not two leads, and the
        # multi-partner mention still merges.
        rows = [
            {"partner": partner, "kind": "companies", "name": "Foo",
             "candidate_url": f"https://{host}/portfolio/{suffix}",
             "source_url": f"https://{host}/portfolio"}
            for partner, host, suffix in (
                ("Airtree", "airtree.example", "foo"),
                ("Blackbird Ventures", "blackbird.example", "foo-labs"),
                ("Square Peg", "squarepeg.example", "foo"))
        ]
        write_json(self.artifact / "latest-profiles.json",
                   {"candidates": rows})
        _, added, _ = self.build()
        leads = [e for e in added if e["kind"] == "startup-lead"]
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0]["subject_key"], "foo")
        self.assertEqual(len(leads[0]["mentions"]["partners"]), 3)

    def test_lead_website_is_never_the_partner_profile_url(self):
        # #641: candidate_url is the partner's portfolio/profile page
        # for the company, not the company's own website. Run-49 leads
        # carried it as mentions.website (e.g. a Partech /companies/
        # page), which would publish the VC page as the company site.
        rows = [
            {"partner": "Partech", "kind": "companies", "name": "Alassio",
             "candidate_url": "https://partechpartners.com/companies/alassio",
             "source_url": "https://partechpartners.com/companies"},
            {"partner": "Brandon Capital", "kind": "companies",
             "name": "AstronauTx",
             "candidate_url": "https://brandoncapital.vc/portfolio/astronautx/",
             "source_url": "https://brandoncapital.vc/portfolio"},
        ]
        write_json(self.artifact / "latest-profiles.json",
                   {"candidates": rows})
        _, added, _ = self.build()
        leads = [e for e in added if e["kind"] == "startup-lead"]
        self.assertEqual(len(leads), 2)
        for lead in leads:
            self.assertIsNone(lead["mentions"]["website"])
            # The profile URL stays available as evidence.
            self.assertTrue(any("portfolio" in url or "companies" in url
                                for url in lead["evidence"]))

    def test_lead_website_accepts_explicit_company_website(self):
        # A row that carries the company's own outbound website (host
        # distinct from the mentioning partner's pages) keeps it; one
        # that merely restates the partner host does not.
        rows = [
            {"partner": "Partech", "kind": "companies", "name": "Alassio",
             "candidate_url": "https://partechpartners.com/companies/alassio",
             "source_url": "https://partechpartners.com/companies",
             "website": "https://alassio.fr"},
            {"partner": "Partech", "kind": "companies", "name": "Fakeweb",
             "candidate_url": "https://partechpartners.com/companies/fakeweb",
             "source_url": "https://partechpartners.com/companies",
             "website": "https://partechpartners.com/companies/fakeweb"},
        ]
        write_json(self.artifact / "latest-profiles.json",
                   {"candidates": rows})
        _, added, _ = self.build()
        by_key = {e["subject_key"]: e for e in added
                  if e["kind"] == "startup-lead"}
        self.assertEqual(by_key["alassio"]["mentions"]["website"],
                         "https://alassio.fr")
        self.assertIsNone(by_key["fakeweb"]["mentions"]["website"])

    def test_company_website_unit(self):
        website = queue_mod._company_website
        row = {"candidate_url": "https://partechpartners.com/companies/x",
               "source_url": "https://partechpartners.com/companies"}
        self.assertEqual(website(row), "")
        self.assertEqual(website(dict(row, website="https://x.example")), "https://x.example")
        self.assertEqual(
            website(dict(row, website="https://partechpartners.com/x")), "")

    def test_candidate_identity_unit(self):
        identity = queue_mod._candidate_identity
        self.assertEqual(
            identity("https://www.blackbird.vc/portfolio/alloy-index"),
            "alloy-index")
        self.assertEqual(
            identity("https://www.squarepeg.vc/portfolio/alloy"), "alloy")
        self.assertEqual(identity("https://example.com/portfolio/foo-labs"),
                         "foo")
        self.assertEqual(identity("https://example.com/portfolio/foo-2"),
                         "foo")
        self.assertIsNone(identity("https://example.com/"))
        self.assertIsNone(identity(""))
        self.assertIsNone(identity(None))

    def test_is_theme_label_unit(self):
        is_theme = queue_mod.is_theme_label
        self.assertTrue(is_theme("AI & Intelligent Apps"))
        self.assertTrue(is_theme("Data & Infrastructure"))
        self.assertFalse(is_theme("Vilya"))
        self.assertFalse(is_theme("NewCo One"))
        # One taxonomy word plus a distinctive word is a name.
        self.assertFalse(is_theme("Data Zoo"))
        # A single taxonomy word alone is not enough to fire.
        self.assertFalse(is_theme("Fintech"))

    def test_clean_lead_name_unit(self):
        clean = queue_mod.clean_lead_name
        self.assertEqual(
            clean("Decarbonise the planet MGA Thermal Continuous "
                  "renewable thermal energy to decarbonise industry",
                  "https://www.mseq.vc/portfolio/mga-thermal"),
            "Mga Thermal")
        # Short names and slug-free labels pass through unchanged.
        self.assertEqual(clean("Avarni", "https://www.mseq.vc/portfolio/avarni"),
                         "Avarni")
        self.assertEqual(
            clean("A long label with no slug words in it at all whatsoever",
                  "https://example.com/portfolio/zzz"),
            "A long label with no slug words in it at all whatsoever")
        self.assertEqual(clean("Anything Long " * 5, ""), "Anything Long " * 5)

    def test_summary_contains_entry_counts(self):
        queue, added, skipped = self.build()
        summary = queue_mod.build_summary(queue, added, skipped, "44")
        self.assertIn("run 44", summary)
        self.assertIn("merge", summary)
        self.assertIn("startup-lead", summary)
        self.assertIn(str(len(added)), summary)
        self.assertIn("merge:partner:square-peg-capital", summary)

    def test_edge_without_confidence_is_scored_not_guessed(self):
        # A single secondary source scores 0.50, so it is not queued.
        graph = json.loads((self.data_dir / "graph.json").read_text())
        for edge in graph["edges"]:
            edge.pop("confidence", None)
        write_json(self.data_dir / "graph.json", graph)
        _, added, _ = self.build()
        self.assertEqual([e for e in added if e["kind"] == "edge"], [])


class NewsDraftTests(FixtureCase):
    """F6: draft rounds need an attributed startup, and investors come
    only from the article's own round sentences."""

    def _append_news(self, candidate):
        news = json.loads(
            (self.artifact / "latest-news.json").read_text())
        news["candidates"].append(candidate)
        write_json(self.artifact / "latest-news.json", news)

    def _drafts(self, added):
        return [e["draft_round"] for e in added
                if e["kind"] == "fact" and "draft_round" in e]

    def test_saved_growth_funding_package_does_not_become_one_round(self):
        # Exact reduced observations from the 2018 CloudBees newsroom HTML:
        # SHA256 0a7ae196a7f2af060be4f7632214279175212a980561f8c7a90c5b544f5af555.
        # The lead and the financing continuation are split by investor links.
        url = ("https://www.cloudbees.com/newsroom/"
               "cloudbees-raises-62-million-growth-funding-devops-market-soars")
        first = (", the enterprise DevOps leader, today announced it has successfully "
                 "closed $62 million in growth funding. The funding round was made up "
                 "of $37 million of equity led by")
        second = "and $25 million of growth financing from"

        def mention(text, value, context, source=url, currency=None):
            return {"mention": text, "context": context, "source": source,
                    "normalised": {"value": value, "currency": currency}}

        item = {"startup": "CloudBees", "attribution": "source-newsroom",
                "url": url, "title": "CloudBees Raises $62 Million in Growth Funding "
                "as DevOps Market Soars",
                "evidence": {"benefits": [{"text": "CloudBees — " + first, "source": url}]},
                "amount_mentions": [mention("$62 Million", 62e6, ""),
                                    mention("$37 million", 37e6, first),
                                    mention("$25 million", 25e6, second)]}

        def drafts(candidate):
            write_json(self.artifact / "latest-news.json", {"candidates": [candidate]})
            return queue_mod.produce_facts(self.artifact, self.data_dir, "saved-split")

        self.assertEqual(drafts(item), [])
        for label, modify in (
            ("distinct equity headline", lambda x: x.update(title=(
                "CloudBees Raises $37 million in Series D Funding"))),
            ("unrelated amount cannot complete a split",
             lambda x: x["amount_mentions"][2].update(context=(
                 "and $25 million of equity from other investors"))),
            ("unreconciled amounts stay reviewable",
             lambda x: x["amount_mentions"][2]["normalised"].update(value=24e6)),
            ("unrelated intervening amount breaks the continuation",
             lambda x: x["amount_mentions"].insert(2, mention("$90 million", 90e6,
                                                             "A separate $90 million deal."))),
            ("foreign excerpt cannot suppress",
             lambda x: x["amount_mentions"][2].update(source=url + "-other")),
            ("different denominations cannot reconcile",
             lambda x: x["amount_mentions"][2]["normalised"].update(currency="AUD")),
            ("corrected claim is not a confirmed split",
             lambda x: x["evidence"]["benefits"][0].update(
                 text="CloudBees — " + first.replace("was made up", "was not made up"))),
            ("third-party source remains in the ordinary review lane",
             lambda x: x.update(attribution="name-in-title")),
        ):
            with self.subTest(label=label):
                candidate = deepcopy(item)
                modify(candidate)
                entries = drafts(candidate)
                self.assertEqual(len(entries), 1)
                self.assertEqual(entries[0]["draft_round"]["amount"],
                                 37e6 if label == "distinct equity headline" else 62e6)

    def test_saved_checkr_announcement_does_not_repeat_a_reviewed_round(self):
        # Reduced from the issuer HTML saved 2026-12-08:
        # SHA256 0265b2365437505ff0a027412232bcaba42df262258076bef47713f8fec1aab0.
        # The same release is the catalogue source for Checkr's Series D.
        url = "https://checkr.com/blog/checkr-raises-160-million-in-series-d-funding"
        item = {
            "startup": "Checkr", "source_name": "Checkr",
            "attribution": "source-newsroom",
            "title": "Checkr Raises $160 Million in Series D Funding | Checkr Blog",
            "url": url, "published_hint": "2019-09-18",
            "publication_date_state": "reported",
            "amount_mentions": [{"mention": "$160 Million",
                                 "normalised": {"value": 160000000, "currency": None}}],
        }
        stored = {"source": url, "stage": "Series D", "amount": 160000000,
                  "currency": "USD", "announced_on": "2019-09-18"}
        def drafts(candidate, rows):
            write_json(self.artifact / "latest-news.json", {"candidates": [candidate]})
            write_json(self.data_dir / "startup-research.json", {"startups": rows})
            return queue_mod.produce_facts(self.artifact, self.data_dir, "checkr-replay")

        def company(rounds, **fields):
            return [{"name": "Checkr", "funding_rounds": rounds, **fields}]

        self.assertEqual(drafts(item, company([stored])), [])
        self.assertEqual(drafts(dict(item, already_recorded=False), company([stored])), [])
        for label, candidate, rows in (
            ("new catalogue round", item, company([])),
            ("article only", dict(item, already_recorded=True,
                                  already_recorded_as="article"),
             company([], articles=[{"url": url}])),
            ("stale flag", dict(item, already_recorded=True,
                                already_recorded_as="funding-round-source"), []),
            ("other company", item, [{"name": "Other", "funding_rounds": [stored]}]),
            ("other URL", dict(item, url=url + "-correction"), company([stored])),
            ("changed date", dict(item, published_hint="2019-09-19"), company([stored])),
            ("missing announcement", item, company([dict(stored, announced_on=None,
                                                         event_on="2019-09-18")])),
            ("changed amount", item, company([dict(stored, amount=159000000)])),
            ("changed stage", item, company([dict(stored, stage="Series C")])),
            ("changed currency", dict(item, amount_mentions=[{
                "mention": "$160 Million", "normalised": {
                    "value": 160000000, "currency": "AUD"}}]), company([stored])),
        ):
            with self.subTest(label=label):
                self.assertEqual(len(drafts(candidate, rows)), 1)

        # A novel participant is still a review lead for the existing round.
        draft = queue_mod._draft_round(item)
        self.assertFalse(queue_mod._repeats_reviewed_series(
            dict(draft, participants=["New Investor"]), {"Checkr": [stored]}))

    def _series_f_candidate(self, evidence_text):
        return {
            "startup": "Airwallex",
            "title": "Airwallex raises $200 million in Series F funding",
            "url": "https://example.com/news/airwallex-series-f",
            "discovered_from": "https://example.com/trade-press",
            "published_hint": "2026-11-21",
            "checked_at": "2026-11-23T07:15:00+00:00",
            "amount_mentions": [
                {"mention": "$200 million",
                 "normalised": {"value": 200000000.0, "currency": None}}],
            "evidence": {"funding_stage": [
                {"text": evidence_text,
                 "source": "https://example.com/news/airwallex-series-f"}]}}

    def test_funding_publication_provenance_never_uses_fetch_or_conflict(self):
        for hint, state in (("", "missing"), ("2025-02-30", "reported"),
                            ("2026-11-21", "conflict"), ("2026-11-21Tjunk", "reported")):
            draft = self._series_f_candidate("")
            draft.update(published_hint=hint, publication_date_state=state)
            emitted = queue_mod._draft_round(draft)
            self.assertIsNone(emitted["date"])
            self.assertIsNone(emitted["date_basis"])
        emitted = queue_mod._draft_round(self._series_f_candidate(""))
        self.assertEqual(emitted["date_basis"], "article-publication")

    def test_round_draft_skips_valuation_only_headline(self):
        draft = self._series_f_candidate("")
        draft["title"] = "Airwallex Series F funding follows $200 million valuation"
        self.assertIsNone(queue_mod._draft_round(draft))

    def test_round_draft_does_not_price_a_fundraise_target(self):
        # Reduced from the 29 October 2026 issuer release; it announces
        # an initial close without a price, not CAD 7B already raised.
        candidate = dict(self._series_f_candidate(""), startup="Cohere")
        target = {"mention": "$7 Billion", "normalised": {"value": 7000000000}}
        close = {"mention": "US$500 Million",
                 "normalised": {"value": 500000000, "currency": "USD"}}
        for words in ("Targeting CAD ", "with a target of CAD ",
                      "with a maximum of ", "up to "):
            with self.subTest(words=words):
                row = dict(candidate, title="Cohere Announces Series E Fundraise "
                           + words + "$7 Billion", amount_mentions=[target])
                self.assertIsNone(queue_mod._draft_round(row))
        row = dict(candidate, title="Cohere Targets Series E: up to $7 Billion; "
                   "Closes US$500 Million First Tranche", amount_mentions=[target, close])
        self.assertEqual(queue_mod._draft_round(row)["amount"], 500000000)
        self.assertEqual(queue_mod._draft_round(row)["currency"], "USD")
        # A target market elsewhere does not govern the closing amount.
        row["title"] = ("Cohere Closes US$500 Million in Series E Funding, "
                        "Targeting a New Market")
        self.assertEqual(queue_mod._draft_round(row)["amount"], 500000000)
        row["startup"] = "Unrelated Publisher"
        self.assertIsNone(queue_mod._draft_round(row))

    def test_alluxio_cumulative_financing_is_not_a_new_round(self):
        # Reduced from the issuer's April 16, 2020 announcement (#1269).
        # $23M is lifetime funding and $15.5M is the combined Series B.
        # The reviewed $7M increment requires the prior $8.5M round; a
        # headline candidate must not invent it or draft either total.
        url = (
            "https://www.globenewswire.com/news-release/2020/04/16/2017253/0/en/"
            "alluxio-expands-funding-to-23m-to-increase-investment-in-"
            "hybrid-cloud-data-orchestration.html"
        )
        candidate = {
            "startup": "Alluxio",
            "title": (
                "Alluxio Expands Funding to $23M to Increase Investment in "
                "Hybrid Cloud Data Orchestration"
            ),
            "url": url,
            "published_hint": "2020-04-16",
            "amount_mentions": [
                {"mention": "$23M",
                 "normalised": {"value": 23000000, "currency": None}},
                {"mention": "$15.5 million",
                 "normalised": {"value": 15500000, "currency": None}},
            ],
        }
        self.assertIsNone(queue_mod._draft_round(candidate))

        # Nearby positive from the saved Aidoc newsroom candidate. An
        # explicitly announced round is still reviewable; the body-only
        # amount and ambiguous bare dollar do not supply extra facts.
        positive = dict(
            candidate,
            startup="Aidoc",
            title=("Aidoc Raises $150 Million Series E Led by Goldman Sachs "
                   "to Scale Clinical AI for Earlier, Safer Diagnoses"),
            url="https://www.aidoc.com/about/news/"
                "aidoc-raises-150-million-series-e-led-by-goldman-sachs-to-"
                "scale-clinical-ai-for-earlier-safer-diagnoses/",
            published_hint="2026-04-29",
            amount_mentions=[
                {"mention": "$500 million",
                 "normalised": {"value": 500000000, "currency": None}},
                {"mention": "$150 Million",
                 "normalised": {"value": 150000000, "currency": None}},
            ],
        )
        self.assertEqual(queue_mod._draft_round(positive), {
            "startup": "Aidoc", "stage": "Series E", "amount": 150000000,
            "currency": None, "date": "2026-04-29",
            "date_basis": "article-publication", "source_url": positive["url"],
            # #1732: a bare "$" with no HQ context is explicitly
            # ambiguous on the draft, not a silent null.
            "currency_basis":
                "bare $ ambiguous: no HQ-country context recorded",
        })

    def _partly_news_candidate(self):
        # Reduced from the issuer candidate in saved news runs 60 and 61.
        url = ("https://www.partly.com/us/articles/"
               "partly-raises-series-b-to-bring-frontier-ai-to-the-repair-industry")
        source = {"id": "partly-news", "name": "Partly",
                  "url": "https://www.partly.com/blog"}
        write_json(self.data_dir / "startup-news-sources.json", {"sources": [source]})
        return {
            "startup": "Partly", "title": "Partly raises Series B for frontier AI in repair",
            "source_id": source["id"], "attribution": "source-newsroom",
            "url": url, "discovered_from": "https://www.partly.com/us/articles",
            "published_hint": "2026-06-15", "publication_date_state": "reported",
            "amount_mentions": [
                {"mention": "$50M", "source": url,
                 "normalised": {"value": 50000000, "currency": None}},
                {"mention": "$48 billion", "source": url,
                 "normalised": {"value": 48000000000, "currency": None}},
            ],
            "evidence": {"funding_stage": [
                {"source": url, "text": "Austin, TX, 15 June 2026. Partly today announced "
                 "the close of a $50M Series B funding round led by DST Global Partners."},
                {"source": url, "text": "A $48 billion US market."},
            ]},
        }

    def test_dated_issuer_body_amount_queues_only_one_pending_fact(self):
        candidate = self._partly_news_candidate()
        self.assertIsNone(queue_mod._draft_round(candidate))  # old headline lane
        self._append_news(candidate)
        # Even if a future config enables automatic funding fact approval.
        write_json(self.data_dir / "review-gating.json", {
            "enabled": True, "kinds": {"fact": {
                "auto_approve_at": 0.40, "require_complete_draft": False,
            }},
        })
        _, added, _ = self.build()
        drafts = [e for e in added if e.get("subject") == "startup:partly"]
        self.assertEqual(len(drafts), 1)
        self.assertEqual(drafts[0]["status"], "pending")
        self.assertEqual(drafts[0]["draft_round"], {
            "startup": "Partly", "amount": 50000000, "currency": None,
            "stage": "Series B", "date": "2026-06-15",
            "date_basis": "article-publication", "source_url": candidate["url"],
            "amount_basis": "dated-issuer-lead",
        })
        _, repeated, _ = self.build("45")
        self.assertFalse(any(e.get("subject") == "startup:partly" for e in repeated))

    def test_dated_issuer_body_amount_rejects_ambiguous_or_unbound_evidence(self):
        candidate = self._partly_news_candidate()
        cases = []
        for field, value in (
            ("source_id", "unknown"), ("startup", "Different Co"),
            ("attribution", "article-title"), ("publication_date_state", "conflict"),
            ("published_hint", "2026-06-14"),
            ("url", "https://example.com/round"), ("url", candidate["url"].replace("https:", "http:")),
            ("title", "Partly closes Series C"), ("title", "Partly closes Series B extension"),
            ("title", "Partly recalls Series B"), ("title", "Partly raises Series B after Series A"),
        ):
            cases.append(((field, value), dict(candidate, **{field: value})))
        for needle, replacement in (
            ("announced the close of", "did not announce"),
            ("announced the close of", "announced lifetime funding of"),
            ("15 June 2026", "15 June 2025"),
            ("round led by", "round extension led by"),
            ("$50M Series B", "$50M Series A"),
        ):
            changed = deepcopy(candidate)
            excerpts = changed["evidence"]["funding_stage"]
            excerpts[0]["text"] = excerpts[0]["text"].replace(needle, replacement)
            cases.append((replacement, changed))
        for key in ("amount_mentions", "evidence"):
            changed = deepcopy(candidate)
            items = changed[key] if key == "amount_mentions" else changed[key]["funding_stage"]
            items[0]["source"] = "https://example.com/misattributed"
            cases.append((key, changed))
        conflict = deepcopy(candidate)
        conflicting = deepcopy(conflict["evidence"]["funding_stage"][0])
        conflicting["text"] = conflicting["text"].replace("$50M", "$48 billion")
        conflict["evidence"]["funding_stage"].append(conflicting)
        cases.append(("conflicting amount", conflict))
        for label, item in cases:
            with self.subTest(label=label):
                write_json(self.artifact / "latest-news.json", {"candidates": [item]})
                self.assertEqual(queue_mod.produce_facts(self.artifact, self.data_dir, "44"), [])

    def test_unattributed_news_item_produces_no_draft(self):
        # The crawl leaves startup empty when no tracked startup can be
        # named; a round without a company is not a fact.
        self._append_news({
            "startup": None, "attribution": "unattributed",
            "source_name": "Startup Daily",
            "title": "Zephyr Labs raises $3 million seed round",
            "url": "https://example.com/news/zephyr-seed",
            "discovered_from": "https://example.com/trade-press",
            "published_hint": "2026-11-21",
            "checked_at": "2026-11-23T07:16:00+00:00",
            "amount_mentions": [
                {"mention": "$3 million",
                 "normalised": {"value": 3000000.0, "currency": None}}]})
        _, added, _ = self.build()
        amounts = [d["amount"] for d in self._drafts(added)]
        self.assertNotIn(3000000.0, amounts)
        self.assertTrue(all(d["startup"] for d in self._drafts(added)))

    def _numeric_candidate(self, attribution="article-evidence"):
        # #1254: a Procore article whose "$100 million" the crawl
        # attributed to the tracked startup literally named "100".
        candidate = {
            "startup": "100",
            "title": "Procore raises $100 million in Series D funding",
            "url": "https://example.com/news/procore-series-d",
            "discovered_from": "https://example.com/trade-press",
            "published_hint": "2026-11-21",
            "checked_at": "2026-11-23T07:16:00+00:00",
            "amount_mentions": [
                {"mention": "$100 million",
                 "normalised": {"value": 100000000.0, "currency": None}}],
            "evidence": {"funding_stage": [
                {"text": "Procore has raised $100 million in a "
                         "Series D round joined by 100 companies.",
                 "source": "https://example.com/news/procore-series-d"}]}}
        if attribution is not None:
            candidate["attribution"] = attribution
        return candidate

    def _value_drafts(self, added):
        return [e["draft_value"] for e in added
                if e["kind"] == "fact" and "draft_value" in e]

    def test_numeric_startup_fact_skipped_without_newsroom_basis(self):
        # #1254: article-title/article-evidence attribution — and a
        # missing attribution, treated conservatively — never queue
        # a funding fact for a purely numeric startup name.
        for attribution in ("article-evidence", "article-title", None):
            with self.subTest(attribution=attribution):
                self._append_news(self._numeric_candidate(attribution))
                _, added, _ = self.build()
                self.assertEqual(
                    [d for d in self._drafts(added)
                     if d["startup"] == "100"], [])
                # Reset the artifact for the next attribution variant.
                news = json.loads(
                    (self.artifact / "latest-news.json").read_text())
                news["candidates"] = [
                    c for c in news["candidates"]
                    if c.get("startup") != "100"]
                write_json(self.artifact / "latest-news.json", news)

    def test_numeric_startup_fact_kept_from_own_newsroom(self):
        # #1254: the company's own newsroom is the one basis that may
        # attribute a fact to a purely numeric startup name.
        self._append_news(self._numeric_candidate("source-newsroom"))
        _, added, _ = self.build()
        drafts = [d for d in self._drafts(added) if d["startup"] == "100"]
        self.assertEqual(len(drafts), 1)
        self.assertEqual(drafts[0]["amount"], 100000000.0)

    def test_numeric_startup_value_fact_skipped_without_newsroom_basis(self):
        # #1254: the same defence in produce_value_facts.
        candidate = self._numeric_candidate("article-evidence")
        candidate["title"] = "Procore hits $2 billion valuation"
        candidate["amount_mentions"] = [
            {"mention": "$2 billion",
             "normalised": {"value": 2000000000.0, "currency": None}}]
        self._append_news(candidate)
        _, added, _ = self.build()
        self.assertEqual(
            [d for d in self._value_drafts(added)
             if d["startup"] == "100"], [])

    def test_numeric_startup_value_fact_kept_from_own_newsroom(self):
        candidate = self._numeric_candidate("source-newsroom")
        candidate["title"] = "Procore hits $2 billion valuation"
        candidate["amount_mentions"] = [
            {"mention": "$2 billion",
             "normalised": {"value": 2000000000.0, "currency": None}}]
        self._append_news(candidate)
        _, added, _ = self.build()
        drafts = [d for d in self._value_drafts(added)
                  if d["startup"] == "100"]
        self.assertEqual(len(drafts), 1)
        self.assertEqual(drafts[0]["amount"], 2000000000.0)

    def _common_word_candidate(self, title, evidence_text):
        # #1441: Procore's $75M press release queued as a draft
        # round for the tracked startup "Around" because lowercase
        # "around" appeared in its evidence prose.
        return {
            "startup": "Around",
            "attribution": "article-evidence",
            "title": title,
            "url": "https://www.procore.com/press/procore-closes-75m-funding",
            "discovered_from": "https://www.procore.com/press",
            "published_hint": "2026-11-21",
            "checked_at": "2026-11-23T07:16:00+00:00",
            "amount_mentions": [
                {"mention": "$75 Million",
                 "normalised": {"value": 75000000.0, "currency": None}}],
            "evidence": {"funding_stage": [
                {"text": evidence_text,
                 "source": "https://www.procore.com/press/"
                           "procore-closes-75m-funding"}]}}

    def test_common_word_fact_skipped_on_lowercase_prose(self):
        self._append_news(self._common_word_candidate(
            "Procore Closes $75 Million Funding Round",
            "Procore closed a $75 million round valuing the "
            "company at around $3 billion."))
        _, added, _ = self.build()
        self.assertEqual(
            [d for d in self._drafts(added)
             if d["startup"] == "Around"], [])

    def test_common_word_fact_kept_in_exact_brand_form(self):
        self._append_news(self._common_word_candidate(
            "Around Closes $75 Million Funding Round",
            "Around closed a $75 million round."))
        _, added, _ = self.build()
        drafts = [d for d in self._drafts(added)
                  if d["startup"] == "Around"]
        self.assertEqual(len(drafts), 1)
        self.assertEqual(drafts[0]["amount"], 75000000.0)

    def test_common_word_value_fact_skipped_on_lowercase_prose(self):
        candidate = self._common_word_candidate(
            "Procore hits $75 Million valuation",
            "Procore was valued at around $75 million.")
        self._append_news(candidate)
        _, added, _ = self.build()
        self.assertEqual(
            [d for d in self._value_drafts(added)
             if d["startup"] == "Around"], [])

    def test_named_lead_and_participants_are_extracted(self):
        # "Square Peg" and "Airtree" are recorded investors in the
        # fixture data dir (partners-reviewed.json).
        self._append_news(self._series_f_candidate(
            "The Series F round was led by Square Peg, with "
            "participation from Airtree."))
        _, added, _ = self.build()
        draft = next(d for d in self._drafts(added)
                     if d["amount"] == 200000000.0)
        self.assertEqual(draft["lead_investor"], "Square Peg")
        self.assertEqual(draft["participants"], ["Airtree"])
        self.assertEqual(draft["investors_source"],
                         "crawl-extracted (unverified)")

    def test_boilerplate_backer_list_is_not_extracted(self):
        # The sentence names recorded investors and carries round
        # words, but it is about-the-company boilerplate ("existing
        # investors"), not this round's syndicate.
        self._append_news(self._series_f_candidate(
            "The company's existing investors include Square Peg and "
            "Airtree, both long-standing backers since the seed round."))
        _, added, _ = self.build()
        draft = next(d for d in self._drafts(added)
                     if d["amount"] == 200000000.0)
        self.assertNotIn("lead_investor", draft)
        self.assertNotIn("participants", draft)
        self.assertNotIn("investors_source", draft)

    def test_article_about_another_company_produces_no_draft(self):
        # #1000: the source article is about Refilled; the crawl
        # attributed it to MGA Thermal, which the article never names.
        self._append_news({
            "startup": "MGA Thermal",
            "title": "Thirst quenched: office drinks dispenser "
                     "Refilled taps $5.6 million Series A",
            "url": "https://example.com/news/refilled-series-a",
            "discovered_from": "https://example.com/trade-press",
            "published_hint": "2026-11-13",
            "checked_at": "2026-11-23T07:16:00+00:00",
            "amount_mentions": [
                {"mention": "$5.6 million",
                 "normalised": {"value": 5600000.0, "currency": None}}],
            "evidence": {"funding_stage": [
                {"text": "Refilled has raised a $5.6 million Series A "
                         "round led by OIF Ventures.",
                 "source": "https://example.com/news/refilled-series-a"}]}})
        _, added, _ = self.build()
        amounts = [d["amount"] for d in self._drafts(added)]
        self.assertNotIn(5600000.0, amounts)

    def test_headline_contradicted_lead_is_dropped(self):
        # #1000: the headline names Zephyr Capital as lead; an
        # evidence sentence naming a different recorded investor
        # cannot override the article's own headline, and the whole
        # extraction is dropped rather than half-trusted.
        candidate = self._series_f_candidate(
            "The Series F round was led by Square Peg, with "
            "participation from Airtree.")
        candidate["title"] = ("Airwallex raises $200 million in "
                              "Series F funding led by Zephyr Capital")
        self._append_news(candidate)
        _, added, _ = self.build()
        draft = next(d for d in self._drafts(added)
                     if d["amount"] == 200000000.0)
        self.assertNotIn("lead_investor", draft)
        self.assertNotIn("participants", draft)
        self.assertNotIn("investors_source", draft)

    def test_headline_confirmed_lead_is_kept(self):
        candidate = self._series_f_candidate(
            "The Series F round was led by Square Peg, with "
            "participation from Airtree.")
        candidate["title"] = ("Airwallex raises $200 million in "
                              "Series F funding led by Square Peg")
        self._append_news(candidate)
        _, added, _ = self.build()
        draft = next(d for d in self._drafts(added)
                     if d["amount"] == 200000000.0)
        self.assertEqual(draft["lead_investor"], "Square Peg")
        self.assertEqual(draft["participants"], ["Airtree"])

    def test_unrecorded_investor_name_is_not_extracted(self):
        # "Zephyr Capital" is named as lead in the article's own words
        # but is not an investor Atlas records, so it cannot be
        # checked and is left for human research.
        self._append_news(self._series_f_candidate(
            "The Series F round was led by Zephyr Capital."))
        _, added, _ = self.build()
        draft = next(d for d in self._drafts(added)
                     if d["amount"] == 200000000.0)
        self.assertNotIn("lead_investor", draft)

    # --- #1732 fact-extraction defects -------------------------------

    def _investors(self, *names):
        return {name.casefold(): name for name in names}

    def _fact_item(self, startup, title, mention, value, currency,
                   hint, evidence):
        return {
            "startup": startup, "title": title,
            "url": "https://example.com/news/item",
            "published_hint": hint,
            "publication_date_state": "reported" if hint else "missing",
            "amount_mentions": [{"mention": mention, "normalised": {
                "value": value, "currency": currency}}],
            "evidence": {"funding_stage": [{
                "text": evidence,
                "source": "https://example.com/news/item"}]}}

    def test_dateline_supplies_date_markup_lacks(self):
        # Cyera (#1732): the source states 27 Jun 2023 in its wire
        # dateline but carries no usable page markup date.
        item = self._fact_item(
            "Cyera", "Cyera Raises $100M Series B", "$100M", 100000000.0,
            None, "",
            "SAN MATEO, Calif., June 27, 2023 /PRNewswire/ -- Cyera "
            "today announced a $100 million Series B investment led "
            "by Accel.")
        draft = queue_mod._draft_round(
            item, self._investors("Accel"), "United States")
        self.assertEqual(draft["date"], "2023-06-27")
        self.assertEqual(draft["date_basis"], "article-dateline")
        self.assertEqual(draft["currency"], "USD")
        self.assertIn("assumed", draft["currency_basis"])

    def test_dateline_beats_republication_markup_date(self):
        # CX2 (#1732): markup publish date is the newsroom page's
        # republication timestamp; the article's own dateline is the
        # announcement date and wins.
        item = self._fact_item(
            "CX2", "CX2 Announces $31M Series A", "$31M", 31000000.0,
            None, "2025-11-05",
            "EL SEGUNDO, Calif., May 13, 2025 -- CX2 today announced "
            "a $31M Series A led by Accel.")
        draft = queue_mod._draft_round(
            item, self._investors("Accel"), "United States")
        self.assertEqual(draft["date"], "2025-05-13")
        self.assertEqual(draft["date_basis"], "article-dateline")

    def test_day_month_dateline_and_alias_leads_collapse(self):
        # Distance Technologies (#1732): "24 September, 2024" dateline
        # missed, and GV / GV (Google Ventures) / Google Ventures /
        # Google queued as four leads for one firm.
        item = self._fact_item(
            "Distance Technologies",
            "Distance Technologies Closes €10M Seed Round, Led by GV "
            "(Google Ventures)",
            "€10M", 10000000.0, "EUR", "",
            "24 September, 2024 – Helsinki – Distance Technologies "
            "today announced it has closed a Seed round of €10M. "
            "GV led this seed round.")
        draft = queue_mod._draft_round(item, self._investors(
            "GV", "GV (Google Ventures)", "Google Ventures", "Google"),
            "Finland")
        self.assertEqual(draft["date"], "2024-09-24")
        self.assertEqual(draft["currency"], "EUR")
        self.assertNotIn("currency_basis", draft)
        self.assertEqual(draft["lead_investor"], "GV")
        self.assertNotIn("lead_investors", draft)

    def test_participant_bio_and_alias_noise_not_extracted(self):
        # Dagger (#1732): "Google"/"Google Cloud" came from a
        # participant's former-employer bio; "Redpoint" duplicated
        # "Redpoint Ventures".
        item = self._fact_item(
            "Dagger", "Announcing our $20M Series A from Redpoint "
            "Ventures", "$20M", 20000000.0, None, "",
            "Dagger today announce the closing of a $20 million "
            "Series A investment led by Redpoint Ventures, with "
            "participation from Y Combinator, Nat Friedman (former "
            "CEO, Github), Brian Stevens (former CTO, Google Cloud "
            "and former CTO, Red Hat).")
        draft = queue_mod._draft_round(item, self._investors(
            "Redpoint Ventures", "Redpoint", "Y Combinator",
            "Nat Friedman", "Brian Stevens", "Google", "Google Cloud"),
            "United States")
        self.assertEqual(draft["lead_investor"], "Redpoint Ventures")
        self.assertNotIn("lead_investors", draft)
        self.assertEqual(draft["participants"], [
            "Y Combinator", "Nat Friedman", "Brian Stevens"])

    def test_co_lead_window_stops_at_new_investors(self):
        # DOSS (#1732): co-leads are Madrona and Premji Invest; the
        # "as new investors" and "continued investment from" clauses
        # name participants, not more leads.
        item = self._fact_item(
            "DOSS", "DOSS Raises $55M Series B", "$55M", 55000000.0,
            None, "2026-03-24",
            "DOSS raised a $55M Series B, co-led by Madrona and "
            "Premji Invest, with Greyhound, Commerce Ventures, and "
            "Intuit Ventures as new investors, and continued "
            "investment from General Catalyst, Contrary Capital, "
            "Mintaka, and Pathlight VC.")
        draft = queue_mod._draft_round(item, self._investors(
            "Madrona", "Premji Invest", "Greyhound", "Commerce "
            "Ventures", "Intuit Ventures", "General Catalyst",
            "Contrary", "Contrary Capital", "Mintaka", "Pathlight VC"),
            "United States")
        self.assertEqual(draft["lead_investors"],
                         ["Madrona", "Premji Invest"])
        self.assertEqual(draft["participants"], [
            "Greyhound", "Commerce Ventures", "Intuit Ventures",
            "General Catalyst", "Contrary Capital", "Mintaka",
            "Pathlight VC"])

    def test_bare_dollar_resolved_from_recorded_hq_country(self):
        # #1732: produce_facts threads the recorded HQ country into
        # the draft, so a US firm's bare "$" resolves to USD with the
        # assumption stamped (docs/CURRENCY.md).
        research = json.loads(
            (self.data_dir / "startup-research.json").read_text())
        research["startups"].append(
            {"name": "Airwallex", "hq_country": "United States"})
        write_json(self.data_dir / "startup-research.json", research)
        self._append_news(self._series_f_candidate(
            "Airwallex raised a $200 million Series F round."))
        _, added, _ = self.build()
        draft = next(d for d in self._drafts(added)
                     if d["amount"] == 200000000.0)
        self.assertEqual(draft["currency"], "USD")
        self.assertEqual(
            draft["currency_basis"],
            "bare $ read as USD from United States HQ context "
            "(assumed)")

    def test_explicit_parenthesised_currency_overrides_hq_assumption(self):
        # Fleet Space Series B (#1885): the source states "$26.4M
        # (USD)" explicitly; the draft recorded AUD from the firm's
        # Australia HQ. The source's own currency wins.
        item = self._fact_item(
            "Fleet Space Technologies",
            "Fleet Space Technologies Raises $26.4M Series B",
            "$26.4M", 26400000.0, None, "2021-09-14",
            "Fleet Space Technologies today announced it has raised "
            "$26.4M (USD) in Series B funding.")
        draft = queue_mod._draft_round(item, {}, "Australia")
        self.assertEqual(draft["currency"], "USD")
        self.assertNotIn("currency_basis", draft)

    def test_explicit_body_currency_overrides_wrong_hq_assumption(self):
        # Fluency Pre-Seed (#1885): the headline carries a bare "$"
        # but the release body states "A$1.5 million"; the draft
        # recorded USD from a (wrong) United States HQ record.
        item = self._fact_item(
            "Fluency", "Fluency Raises $1.5M Pre-Seed",
            "$1.5M", 1500000.0, None, "2025-04-29",
            "MELBOURNE, 29 April 2025 — Fluency has raised A$1.5 "
            "million in pre-seed funding.")
        draft = queue_mod._draft_round(item, {}, "United States")
        self.assertEqual(draft["currency"], "AUD")
        self.assertNotIn("currency_basis", draft)

    def test_common_noun_arm_is_not_the_investor_arm(self):
        # Fleet Space Series D (#1885): "led by Teachers' Venture
        # Growth, the late-stage venture and growth investment arm
        # of Ontario Teachers' Pension Plan" queued lead_investor
        # "Arm" — a lowercase common noun, not the firm.
        item = self._fact_item(
            "Fleet Space Technologies",
            "Fleet Space Technologies Raises A$150M Series D",
            "A$150M", 150000000.0, "AUD", "2024-12-11",
            "Fleet Space Technologies today announced its A$150M "
            "Series D was led by Teachers' Venture Growth, the "
            "late-stage venture and growth investment arm of "
            "Ontario Teachers' Pension Plan.")
        draft = queue_mod._draft_round(
            item, self._investors("Teachers' Venture Growth", "Arm"),
            "Australia")
        self.assertEqual(
            draft["lead_investor"], "Teachers' Venture Growth")
        self.assertNotIn("Arm", draft.get("participants") or [])

    def test_bare_dollar_stays_explicitly_ambiguous_without_hq_rule(self):
        # Dotfile (#1732) is Paris-HQ: a bare "$" cannot resolve from
        # French context, and the draft must say so.
        item = self._fact_item(
            "Dotfile", "Dotfile Raises $12M Series A", "$12M",
            12000000.0, None, "2026-01-15",
            "Dotfile today announced a $12M Series A.")
        draft = queue_mod._draft_round(item, {}, "France")
        self.assertIsNone(draft["currency"])
        self.assertEqual(
            draft["currency_basis"],
            "bare $ ambiguous: France HQ context does not resolve it")


class PersonLinkedinTests(FixtureCase):
    """#366 slice 3: same-LinkedIn-key person pairs queue as merges."""

    def _person_registry(self, entities, merges=()):
        write_json(self.data_dir / "identity.json", {
            "version": 1, "generated_at": "2026-11-25T00:00:00Z",
            "source_revision": None, "entities": entities,
            "merges": list(merges)})

    def _person(self, name, key):
        return {"name": name, "kind": "person", "aliases": [],
                "identity_key": key, "identity_basis": "linkedin-url",
                "merged_from": [], "updated_at": "2026-11-25T00:00:00Z"}

    def test_linkedin_key_normalisation_is_shared(self):
        key = queue_mod.linkedin_key
        self.assertEqual(
            key("https://au.linkedin.com/in/Jane-Example/?trk=public"),
            "linkedin.com/in/jane-example")
        self.assertEqual(key("https://www.linkedin.com/company/acme"), "")
        self.assertEqual(key("https://example.com/in/jane"), "")
        self.assertEqual(key(""), "")

    def test_cross_firm_crawl_pair_with_exact_key_is_queued(self):
        # The registry already holds the same LinkedIn key under a
        # different name spelling; the crawl sees the URL (locale
        # subdomain + tracking params) at two firms. Previously the
        # exact match was dropped as "auto-merge, not queued",
        # although no path applies merges from unreviewed crawl rows.
        self._person_registry({
            "person:j-example": self._person(
                "J Example", "linkedin.com/in/jane-example")})
        rows = [
            {"partner": "Airtree", "kind": "people", "name": "Jane Example",
             "candidate_url": "https://au.linkedin.com/in/jane-example/",
             "source_url": "https://www.airtree.vc/team"},
            {"partner": "Square Peg", "kind": "people",
             "name": "Jane Example",
             "candidate_url":
                 "https://www.linkedin.com/in/jane-example?trk=public",
             "source_url": "https://www.squarepegcap.com/team"},
        ]
        write_json(self.artifact / "latest-profiles.json",
                   {"candidates": rows})
        _, added, _ = self.build()
        merges = [e for e in added if e["kind"] == "merge"
                  and e["subject"] == "person:jane-example"]
        self.assertEqual(len(merges), 1)
        self.assertEqual(merges[0]["confidence"], 1.0)
        self.assertEqual(merges[0]["subject_key"],
                         "linkedin.com/in/jane-example")
        self.assertIn("linkedin", merges[0]["candidates"][0]["basis"])

    def test_registry_same_key_different_name_pair_is_queued(self):
        self._person_registry({
            "person:jane-example": self._person(
                "Jane Example", "linkedin.com/in/jane-example"),
            "person:j-example": self._person(
                "J Example", "linkedin.com/in/jane-example")})
        _, added, _ = self.build()
        merges = [e for e in added if e["kind"] == "merge"
                  and e["subject_key"] == "linkedin.com/in/jane-example"]
        self.assertEqual(len(merges), 1)
        self.assertEqual(merges[0]["confidence"], 1.0)
        pair = {merges[0]["subject"], merges[0]["candidates"][0]["id"]}
        self.assertEqual(pair, {"person:jane-example", "person:j-example"})

    def test_registry_seed_merged_pair_is_not_queued(self):
        canonical = self._person("Jane Example",
                                 "linkedin.com/in/jane-example")
        canonical["merged_from"] = ["person:jane-example--airtree"]
        self._person_registry(
            {"person:jane-example": canonical,
             "person:jane-example--airtree": self._person(
                 "Jane Example", "linkedin.com/in/jane-example")},
            merges=[{"from": "person:jane-example--airtree",
                     "to": "person:jane-example", "basis": "linkedin-url",
                     "decided_by": "seed:reviewed-data",
                     "decided_at": "2026-11-25T00:00:00Z"}])
        _, added, _ = self.build()
        self.assertFalse(any(
            e["kind"] == "merge"
            and e["subject_key"] == "linkedin.com/in/jane-example"
            for e in added))


class DecideTests(FixtureCase):
    def test_approve_and_reject_transitions(self):
        queue, added, _ = self.build()
        merge = next(e for e in added if e["kind"] == "merge")
        decided = queue_mod.decide(queue, merge["id"], "approved", "ben",
                                   "same firm", self.identity_path)
        self.assertEqual(decided["status"], "approved")
        self.assertEqual(decided["decided_by"], "ben")
        self.assertEqual(decided["decision_note"], "same firm")
        self.assertIsNotNone(decided["decided_at"])
        fact = next(e for e in added if e["kind"] == "fact")
        queue_mod.decide(queue, fact["id"], "rejected", "ben", "no source")
        self.assertEqual(fact["status"], "rejected")

    def test_decide_rejects_bad_input(self):
        queue, added, _ = self.build()
        entry = added[0]
        with self.assertRaises(ValueError):
            queue_mod.decide(queue, "merge:nope", "approved", "ben")
        with self.assertRaises(ValueError):
            queue_mod.decide(queue, entry["id"], "maybe", "ben")
        queue_mod.decide(queue, entry["id"], "approved", "ben",
                         identity_path=self.identity_path)
        with self.assertRaises(ValueError):
            queue_mod.decide(queue, entry["id"], "rejected", "ben")

    def test_approved_merge_writes_identity_registry(self):
        queue, added, _ = self.build()
        merge = next(e for e in added if e["kind"] == "merge")
        winner = merge["candidates"][0]["id"]
        queue_mod.decide(queue, merge["id"], "approved", "ben",
                         "same firm", self.identity_path)
        registry = json.loads(self.identity_path.read_text())
        self.assertIn(merge["subject"],
                      registry["entities"][winner]["merged_from"])
        self.assertTrue(any(m["from"] == merge["subject"]
                            and m["to"] == winner
                            and m["decided_by"] == "ben"
                            for m in registry["merges"]))

    def test_defer_records_who_and_why_and_applies_nothing(self):
        queue, added, _ = self.build()
        merge = next(e for e in added if e["kind"] == "merge")
        deferred = queue_mod.decide(queue, merge["id"], "deferred", "ben",
                                    "need a second source for the firm",
                                    self.identity_path)
        self.assertEqual(deferred["status"], "deferred")
        self.assertEqual(deferred["decided_by"], "ben")
        self.assertEqual(deferred["decision_note"],
                         "need a second source for the firm")
        self.assertIsNotNone(deferred["decided_at"])
        # A deferral is not an approval: no registry write happens.
        self.assertFalse(self.identity_path.exists())

    def test_deferred_entry_can_be_decided_for_real(self):
        queue, added, _ = self.build()
        fact = next(e for e in added if e["kind"] == "fact")
        queue_mod.decide(queue, fact["id"], "deferred", "ben",
                         "awaiting the press release")
        decided = queue_mod.decide(queue, fact["id"], "approved", "ben",
                                   "press release confirms it")
        self.assertEqual(decided["status"], "approved")
        self.assertEqual(decided["decision_note"],
                         "press release confirms it")
        with self.assertRaises(ValueError):
            queue_mod.decide(queue, fact["id"], "deferred", "ben")

    def test_deferred_blocks_same_evidence_but_not_new_evidence(self):
        queue, added, _ = self.build()
        lead = next(e for e in added if e["kind"] == "startup-lead")
        queue_mod.decide(queue, lead["id"], "deferred", "ben",
                         "need more evidence")
        same = dict(lead, id="startup-lead:again", status="pending",
                    decided_by=None, decided_at=None, decision_note=None)
        self.assertFalse(queue_mod.add_entry(queue, same))
        refreshed = dict(same, id="startup-lead:refreshed",
                         evidence_fingerprint="different-fingerprint")
        self.assertTrue(queue_mod.add_entry(queue, refreshed))

    def test_approved_fact_does_not_edit_reviewed_files(self):
        before = (self.data_dir / "startup-research.json").read_text()
        queue, added, _ = self.build()
        fact = next(e for e in added if e["kind"] == "fact")
        queue_mod.decide(queue, fact["id"], "approved", "ben",
                         "verified", self.identity_path)
        self.assertEqual(fact["status"], "approved")
        self.assertEqual(fact["decided_by"], "ben")
        self.assertEqual(
            (self.data_dir / "startup-research.json").read_text(), before)
        self.assertFalse(self.identity_path.exists())


class WorkflowWiringTests(unittest.TestCase):
    def test_crawl_workflow_builds_the_queue_into_the_artifact(self):
        workflow = (ROOT / ".github" / "workflows"
                    / "partner-research.yml").read_text()
        self.assertIn("scripts/build-review-queue.py", workflow)
        self.assertIn("--queue research/crawl/review-queue.json", workflow)
        self.assertIn("--summary-md research/crawl/review-queue-summary.md",
                      workflow)

    def test_company_profiles_mode_is_wired_into_the_workflow(self):
        # Issue #535: the deep company-profiles mode runs for every
        # approved company seed in the scheduled workflow, appears in the
        # run summary, and is registered in every mode list that the
        # progress/bookkeeping consumers read.
        workflow = (ROOT / ".github" / "workflows"
                    / "partner-research.yml").read_text()
        self.assertIn(
            "crawl.py company-profiles "
            "--approved data/company-profile-seeds.csv", workflow)
        self.assertIn("'company-profiles', 'portraits'", workflow)
        self.assertIn(
            "'company-profiles'",
            (ROOT / "scripts" / "crawl_progress.py").read_text())
        self.assertIn(
            "'company-profiles': 'data/company-profile-seeds.csv'",
            (ROOT / "scripts" / "record_crawl_runs.py").read_text())
        self.assertIn(
            "'company-profiles'",
            (ROOT / "backend" / "mcp" / "crawl-status.mjs").read_text())

    def test_profiles_limit_is_derived_from_the_seed_csv(self):
        workflow = (ROOT / ".github" / "workflows"
                    / "partner-research.yml").read_text()
        self.assertNotIn("--limit 32", workflow)
        self.assertIn("partner-logo-seeds.csv", workflow)
        self.assertIn('--limit "$seeds"', workflow)


class SocialProducerTests(unittest.TestCase):
    """F5: crawled socials queue as ``social`` entries for known people.

    Until this producer existed the crawl captured socials in two
    places — professional-bio ``social_candidates`` and profiles-mode
    ``social`` rows — and nothing consumed either, so every recorded
    social came from a manual batch.
    """

    def setUp(self):
        self._td = __import__("tempfile").TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        base = Path(self._td.name)
        self.data_dir = base / "data"
        self.artifact = base / "artifact"
        write_json(self.data_dir / "startup-research.json", {
            "startups": [{
                "name": "Canva",
                "founders": [
                    {"name": "Melanie Perkins"},
                    {"name": "Cliff Obrecht",
                     "linkedin":
                         "https://www.linkedin.com/in/cliffobrecht"},
                ]}]})
        write_json(self.data_dir / "partner-profiles.json", {
            "Airtree": {"people": [
                {"name": "Elicia McDonald", "role": "CEO & Partner",
                 "socials": [{"label": "X",
                              "url": "https://twitter.com/eliciam",
                              "source": "https://www.airtree.vc/team"}]}]}})

    def produce(self):
        return queue_mod.produce_socials(self.artifact, self.data_dir, "48")

    def _bio_row(self, name, company, social_candidates):
        return {"company": company, "kind": "professional-bio",
                "name": name,
                "candidate_url": "https://example.com/team",
                "source_url": "https://example.com/team",
                "social_candidates": social_candidates}

    def _social_row(self, partner, name, url):
        return {"partner": partner, "kind": "social",
                "page_kind": "team", "name": name,
                "candidate_url": url,
                "source_url": "https://example.com/team",
                "review_required": True}

    def test_structured_candidate_queues(self):
        write_json(self.artifact / "latest-company-profiles.json", {
            "candidates": [self._bio_row(
                "Melanie Perkins", "Canva",
                ["https://www.linkedin.com/in/melanieperkins"])]})
        entries = self.produce()
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["kind"], "social")
        self.assertEqual(entry["id"],
                         "social:canva:melanie-perkins:linkedin")
        self.assertEqual(entry["subject"], "person:melanie-perkins")
        self.assertEqual(entry["status"], "pending")
        # Structured sameAs evidence from the company's own page is
        # the strongest crawl signal, but still conservative.
        self.assertEqual(entry["confidence"], 0.70)
        social = entry["social"]
        self.assertEqual(social["platform"], "linkedin")
        self.assertEqual(social["candidate_urls"],
                         ["https://www.linkedin.com/in/melanieperkins"])
        self.assertEqual(social["sources"], {
            "https://www.linkedin.com/in/melanieperkins":
                "https://example.com/team"})
        self.assertIsNone(social["conflict"])
        self.assertIn("https://www.linkedin.com/in/melanieperkins",
                      entry["evidence"])
        self.assertIn("https://example.com/team", entry["evidence"])

    def test_structured_candidate_queues_from_portraits_artifact(self):
        # The portraits artifact carries the same professional-bio
        # rows; social evidence must queue from it even when the
        # company-profiles artifact is absent.
        write_json(self.artifact / "latest-portraits.json", {
            "candidates": [self._bio_row(
                "Melanie Perkins", "Canva",
                ["https://au.linkedin.com/in/melanieperkins"])]})
        entries = self.produce()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["id"],
                         "social:canva:melanie-perkins:linkedin")
        self.assertEqual(entries[0]["social"]["candidate_urls"],
                         ["https://au.linkedin.com/in/melanieperkins"])

    def test_recorded_linkedin_respelled_is_not_requeued(self):
        # Locale subdomain + trailing slash: the identity key is the
        # same, so the recorded profile must not look new.
        write_json(self.artifact / "latest-company-profiles.json", {
            "candidates": [self._bio_row(
                "Cliff Obrecht", "Canva",
                ["https://au.linkedin.com/in/cliffobrecht/"])]})
        self.assertEqual(self.produce(), [])

    def test_conflicting_linkedin_is_flagged_distinctly(self):
        write_json(self.artifact / "latest-company-profiles.json", {
            "candidates": [self._bio_row(
                "Cliff Obrecht", "Canva",
                ["https://www.linkedin.com/in/cliff-obrecht-1a2b3c"])]})
        entries = self.produce()
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertTrue(entry["subject_key"].endswith(":conflict"))
        self.assertEqual(entry["social"]["conflict"], {
            "recorded_urls": ["https://www.linkedin.com/in/cliffobrecht"]})
        self.assertEqual(entry["social"]["candidate_urls"],
                         ["https://www.linkedin.com/in/cliff-obrecht-1a2b3c"])
        self.assertEqual(entry["confidence"], 0.50)

    def test_profiles_social_row_queues(self):
        write_json(self.artifact / "latest-profiles.json", {
            "candidates": [self._social_row(
                "Airtree", "Elicia McDonald",
                "https://au.linkedin.com/in/eliciamcdonald")]})
        entries = self.produce()
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["id"],
                         "social:airtree:elicia-mcdonald:linkedin")
        self.assertEqual(entry["confidence"], 0.50)
        self.assertEqual(entry["social"]["via"], ["labelled-link"])

    def test_profiles_social_row_already_recorded_is_skipped(self):
        # Recorded as twitter.com/eliciam; the crawl's www. + trailing
        # slash spelling is the same profile.
        write_json(self.artifact / "latest-profiles.json", {
            "candidates": [self._social_row(
                "Airtree", "Elicia McDonald",
                "https://www.twitter.com/eliciam/")]})
        self.assertEqual(self.produce(), [])

    def test_unattributable_social_rows_are_skipped(self):
        write_json(self.artifact / "latest-profiles.json", {
            "candidates": [
                # A firm's own footer link: anchor text is not a person.
                self._social_row("Airtree", "LinkedIn",
                                 "https://www.linkedin.com/company/airtree"),
                self._social_row("Airtree", "Unknown Person",
                                 "https://twitter.com/unknownperson"),
            ]})
        self.assertEqual(self.produce(), [])

    def test_socials_deduped_across_artifacts(self):
        url = "https://www.linkedin.com/in/melanieperkins"
        write_json(self.artifact / "latest-company-profiles.json", {
            "candidates": [self._bio_row("Melanie Perkins", "Canva", [url])]})
        write_json(self.artifact / "latest-profiles.json", {
            "candidates": [self._social_row("Airtree", "Melanie Perkins",
                                            url)]})
        entries = self.produce()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["social"]["candidate_urls"], [url])
        # The structured sighting sets the group's confidence.
        self.assertEqual(entries[0]["confidence"], 0.70)
        self.assertEqual(entries[0]["social"]["via"],
                         ["labelled-link", "structured"])

    def test_ambiguous_name_is_skipped(self):
        write_json(self.data_dir / "startup-research.json", {
            "startups": [
                {"name": "Canva", "founders": [{"name": "Melanie Perkins"}]},
                {"name": "OtherCo",
                 "founders": [{"name": "Melanie Perkins"}]},
            ]})
        write_json(self.artifact / "latest-profiles.json", {
            "candidates": [self._social_row(
                "Airtree", "Melanie Perkins",
                "https://www.linkedin.com/in/melanieperkins")]})
        self.assertEqual(self.produce(), [])

    def test_socials_never_auto_approve_under_shipped_config(self):
        write_json(self.artifact / "latest-company-profiles.json", {
            "candidates": [
                self._bio_row("Melanie Perkins", "Canva",
                              ["https://www.linkedin.com/in/melanieperkins"]),
                self._bio_row("Cliff Obrecht", "Canva",
                              ["https://www.linkedin.com/in/cliff-obrecht-x"]),
            ]})
        entries = self.produce()
        self.assertEqual(len(entries), 2)
        gating = queue_mod._review_gating
        self.assertIsNotNone(gating)
        config = json.loads(
            (ROOT / "data" / "review-gating.json").read_text())
        queue = {"version": 1, "entries": entries}
        decided = gating.apply_gating(queue, config)
        self.assertEqual(decided, [])
        self.assertTrue(all(e["status"] == "pending" for e in entries))
        # Conflicts sort ahead of plain proposals on the worklist.
        self.assertEqual(entries[0]["social"]["conflict"], {
            "recorded_urls": ["https://www.linkedin.com/in/cliffobrecht"]})



class ExtractionDefect1729LeadTests(unittest.TestCase):
    def test_category_words_are_not_leads(self):
        guard = queue_mod.is_theme_or_category_label
        for name in ("FAQ", "Ecosystem", "Enterprise", "Fintech",
                     "Frontier Tech", "frontier-tech"):
            self.assertTrue(guard(name), name)
        # Genuine common-word companies from the same pages survive.
        for name in ("DEV", "Electric", "Elion", "Inversion", "Frontier"):
            self.assertFalse(guard(name), name)

    def test_source_mismatch_needs_title_naming(self):
        item = {"startup": "Agent", "source_name": "Cypress",
                "attribution": "article-evidence",
                "title": "Announcing our $9.3M Series A"}
        self.assertTrue(
            queue_mod.source_mismatch_without_title_naming(item))
        item["title"] = "Agent raises $9.3M Series A"
        self.assertFalse(
            queue_mod.source_mismatch_without_title_naming(item))
        item = {"startup": "Cypress", "source_name": "Cypress",
                "attribution": "article-evidence",
                "title": "Announcing our $9.3M Series A"}
        self.assertFalse(
            queue_mod.source_mismatch_without_title_naming(item))

if __name__ == "__main__":
    unittest.main()


class CompanyLogoReviewSummaryTests(FixtureCase):
    def test_common_fabric_staged_capture_reaches_report_not_public_queue(self):
        from hashlib import sha256
        from types import SimpleNamespace
        from scripts import crawl
        home = 'https://commonfabric.com/'
        logo = home+'icon-512.png'
        markup = ('<head><script type="application/ld+json">'
                  '{"@type":"Organization","name":"Common Fabric",'
                  '"url":"https://commonfabric.com/","logo":"https://commonfabric.com/icon-512.png"}'
                  '</script><meta property="og:image" content="/preview.png"></head>')
        page = dict(crawl.extract_page(markup.encode(), home, company_name='Common Fabric'),
                    final_url=home, status='ok')
        pages = [
            {'name':'Common Fabric','pages':[page]},
            {'name':'Captured not ready','pages':[dict(page, final_url='https://held.example/')]},
            {'name':'Fetch failed','pages':[dict(page, status='failed')]},
            {'name':'No mark','pages':[dict(page, logo_candidates=[{'kind':'social-image'}])]},
            {'name':'Metadata only','pages':[dict(page, final_url='https://other.example/')]},
        ]
        body = b'\x89PNG\r\n\x1a\n'  # Transport recognition fixture, never a publishable asset.
        class Transport:
            def request(self, url, host, **kwargs):
                assert url == logo and host == 'commonfabric.com', (url, host)
                return 200, {}, body, url
        assets = crawl.stage_logo_candidates(pages[:1],
            SimpleNamespace(out=self.artifact, logo_limit=1), Transport(), subject='company')
        assets += [{'company':'Captured not ready','page':'https://held.example/',
                    'kind':'structured-logo','status':'skipped','review_required':True},
                   {'company':'Metadata only','page':'https://other.example/',
                    'kind':'social-image','status':'captured','review_required':True,'sha256':'f'*64}]
        write_json(self.artifact / "latest-company-profiles.json",
                   {'results':pages,'company_logo_candidates':assets})
        write_json(self.data_dir / 'graph.json', {'entities':[
            *[{'kind':'startup','name':r['name']} for r in pages],
            {'kind':'startup','name':'No seed'},
            {'kind':'startup','name':'Already published','logo':logo,'logo_source':home}],
            'edges':[]})
        summary_path = self.artifact/'review-queue-summary.md'
        queue, _, _ = queue_mod.build(self.artifact, '58', self.queue_path, self.data_dir, summary_path)
        report = summary_path.read_text()
        assert 'Recorded logo plus source: 1/7 startups' in report
        assert f'Captured, needs identity and use review: 1\n  - Common Fabric (SHA-256 `{sha256(body).hexdigest()}`)' in report
        assert 'Candidate fetch did not complete: 1\n  - Captured not ready' in report
        assert 'Discovered, not staged in this run: 1\n  - Metadata only' in report
        assert 'No logo candidate observed: 1\n  - No mark' in report
        assert 'No successful homepage fetch: 1\n  - Fetch failed' in report
        assert 'Not included in this crawl: 1\n  - No seed' in report
        assert 'Already published' not in report.split('## Company LinkedIn', 1)[0] and logo not in report
        assert not any('Common Fabric' in str(entry) for entry in queue['entries'])


    def test_company_wordmark_external_host_hold_is_distinct_from_other_nonfetches(self):
        from types import SimpleNamespace
        from scripts import crawl
        home = 'https://www.amber.com.au/'
        # Reduced markup from Amber's saved homepage: mobile navigation and
        # desktop navigation name the same linked image on the separate CDN.
        logo = ('https://cdn.prod.website-files.com/65bcfbd87eded73b1edd9413/'
                '65bcfdc9d78f09c7ba620068_amber-logo.svg')
        page = dict(crawl.extract_page(
            f'<nav><a href="/"><img class="nav_logo" src="{logo}"></a></nav>'.encode(),
            home, company_name='Amber Electric'), final_url=home, status='ok')
        amber = {'name': 'Amber Electric', 'pages': [page], 'asset_hosts': []}

        class Offline:
            def request(self, *args, **kwargs):
                raise AssertionError("external hold must not fetch")

        assets = crawl.stage_logo_candidates([amber],
            SimpleNamespace(out=self.artifact, logo_limit=1), Offline(), subject='company')
        assert len(assets) == 1 and assets[0]['status'] == 'not_fetched'
        assert assets[0]['reason'] == 'External asset host requires separate review'
        assets += [
            {**assets[0], 'company': 'Icon only', 'kind': 'site-icon'},
            {**assets[0], 'company': 'Limit reached', 'reason': 'Per-site candidate limit reached'},
            {**assets[0], 'company': 'Rendered already'},
            {**assets[0], 'company': 'Unbound asset', 'page': 'https://other.example/'},
            {**assets[0], 'company': 'Partner tile', 'evidence': {'home_link': False}},
        ]
        controls = ('Icon only', 'Limit reached', 'Rendered already', 'Unbound asset', 'Partner tile')
        write_json(self.artifact / 'latest-company-profiles.json',
                   {'results': [amber, *[{**amber, 'name': name} for name in controls]],
                    'company_logo_candidates': assets})
        write_json(self.data_dir / 'graph.json', {'entities': [
            {'kind': 'startup', 'name': 'Amber Electric'},
            *[{'kind': 'startup', 'name': name} for name in controls if name != 'Rendered already'],
            {'kind': 'startup', 'name': 'Rendered already', 'logo': './assets/logos/example.svg', 'logo_source': home},
        ]})
        report = queue_mod.company_logo_review_summary(self.artifact, self.data_dir)
        assert 'Logo asset host needs review: 1\n  - Amber Electric' in report
        assert 'Candidate not fetched: 3\n  - Icon only\n  - Limit reached\n  - Partner tile' in report
        assert 'Discovered, not staged in this run: 1\n  - Unbound asset' in report
        assert 'Recorded logo plus source: 1/6 startups' in report
        assert 'Rendered already' not in report and logo not in report


class CompanyFetchDispositionTests(FixtureCase):
    def test_saved_skykraft_size_limit_is_not_429_missing_or_a_logo_candidate(self):
        # Minimal replay of Skykraft's homepage observation in crawl 46850370801.
        home = "https://www.skykraft.com.au/"
        def result(name, reason):
            return {"name": name, "pages": [
                {"url": home, "status": "skipped", "reason": reason}]}
        rows = [
            result("Skykraft", "response exceeds size limit"),
            result("Rate limited", "rate limited (429); host paused for this run"),
            result("Access refused", "HTTP 403"),
            result("DNS", "DNS lookup failed: https://opaque.example/private"),
            result("Unknown", "https://opaque.example/private"),
            result("Already reviewed", "response exceeds size limit"),
            {"name": "Healthy", "pages": [
                {"status": "ok", "final_url": home,
                 "reason": "response exceeds size limit", "logo_candidates": []}]},
        ]
        write_json(self.artifact / "latest-company-profiles.json",
                   {"results": rows, "company_logo_candidates": []})
        write_json(self.data_dir / "graph.json", {"entities": [
            {"name": name, "kind": "startup", "website": home,
             **({"logo": home+"logo.png", "logo_source": home, "socials": [
                 {"url": "https://www.linkedin.com/company/example/", "source": home}]}
                if name == "Already reviewed" else {})}
            for name in [r["name"] for r in rows] + ["No crawl seed"]
        ]})
        for render in (queue_mod.company_logo_review_summary,
                       queue_mod.company_linkedin_review_summary):
            report = render(self.artifact, self.data_dir)
            assert "Skykraft (response exceeded the crawl size limit)" in report
            assert "Rate limited (rate limited (HTTP 429); host paused)" in report
            assert "Access refused (access refused (HTTP 403))" in report
            assert "DNS (DNS lookup failed)" in report
            assert "Unknown\n" in report and "opaque.example" not in report
            assert "Already reviewed" not in report
            assert report.count("response exceeded the crawl size limit") == 1
            assert "Not included in this crawl: 1\n  - No crawl seed" in report
            assert "candidate observed: 1\n  - Healthy" in report


class CompanyLinkedInReviewSummaryTests(FixtureCase):
    def test_exposes_saved_company_link_without_person_posts_or_out_of_scope_pages(self):
        home = 'https://www.advancednavigation.com/'
        press = home + 'press-kit/'
        other = 'https://other.example/'
        link = 'https://www.linkedin.com/company/advanced-navigation/'
        def case(name, site=home, status='ok', scoped=False):
            result = {'name':name, 'pages':[{'status':status, 'final_url':site}]}
            if scoped:
                result['crawl_scope'] = {'document_only':True}
            return result
        def candidate(name, url=link, page=home, label='LinkedIn'):
            return {'company':name,'kind':'social','review_required':True,
                    'candidate_url':url,'source_url':page,'name':label}
        real = case('Advanced Navigation')
        real['pages'].append({'status':'ok','final_url':press})
        data = [real, case('Employee only'), case('External result',site=other),
                case('Different label'), case('Ambiguous'), case('Fetch failed',status='error'),
                case('Scoped',scoped=True), case('Already recorded')]
        write_json(self.artifact / 'latest-company-profiles.json', {
            'results':data,
            'candidates':[
                candidate('Advanced Navigation', label='Advanced Navigation LinkedIn Link'),
                candidate('Advanced Navigation', 'https://au.linkedin.com/company/advanced-navigation?trk=footer', press),
                candidate('Employee only', 'https://www.linkedin.com/in/chris-adnav'),
                candidate('Employee only', 'https://www.linkedin.com/posts/some-post'),
                candidate('Employee only', 'https://www.linkedin.com.evil.example/company/spoof'),
                candidate('External result', page=other),
                candidate('Different label', label='A portfolio company'),
                candidate('Ambiguous'), candidate('Ambiguous', 'https://www.linkedin.com/company/another-business'),
                candidate('Fetch failed'), candidate('Scoped'),
                candidate('Already recorded'),
            ],
        })
        entities = [{'kind':'startup','name':name,'website':home} for name in
                    [r['name'] for r in data] + ['No crawl selection']]
        entities[-2]['socials'] = [{'url':link,'source':home}]
        write_json(self.data_dir / 'graph.json', {'entities':entities,'edges':[]})
        summary_path = self.artifact / 'review-queue-summary.md'
        queue, _, _ = queue_mod.build(self.artifact, '58', self.queue_path, self.data_dir, summary_path)
        report = summary_path.read_text().split('## Company LinkedIn', 1)[1]
        assert 'Recorded company LinkedIn plus source: 1/9 startups.' in report
        assert 'Company profile candidate, review needed: 1\n  - Advanced Navigation' in report
        assert 'Multiple company profiles, review needed: 1\n  - Ambiguous' in report
        assert 'No eligible company profile candidate observed: 2\n  - Different label\n  - Employee only' in report
        assert 'No successful issuer-page fetch: 2\n  - External result\n  - Fetch failed' in report
        assert 'Not included in this crawl: 2\n  - No crawl selection\n  - Scoped' in report
        assert link not in report and 'Already recorded' not in report
        assert not any('Advanced Navigation' in str(entry) for entry in queue['entries'])
