import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


er = load('atlas_entity_resolution', 'scripts/entity_resolution.py')


def tiny_registry():
    """A small hand-built registry (not the seeded one) for matching tests."""
    return {'version': 1, 'generated_at': '2026-11-23T00:00:00Z',
            'source_revision': 'test', 'entities': {
                'startup:canva': {'name': 'Canva', 'kind': 'startup',
                                  'aliases': ['Canva Pty Ltd'],
                                  'identity_key': 'canva.com',
                                  'identity_basis': 'website-host',
                                  'merged_from': [],
                                  'updated_at': '2026-11-23T00:00:00Z'},
                'partner:airtree': {'name': 'Airtree', 'kind': 'partner',
                                    'aliases': [],
                                    'identity_key': 'airtree.vc',
                                    'identity_basis': 'website-host',
                                    'merged_from': [],
                                    'updated_at': '2026-11-23T00:00:00Z'},
                'partner:unreviewed': {'name': 'Unreviewed', 'kind': 'partner',
                                       'aliases': [],
                                       'identity_key': None,
                                       'identity_basis': 'name-only',
                                       'merged_from': [],
                                       'updated_at': '2026-11-23T00:00:00Z'},
                'person:jane-example': {'name': 'Jane Example',
                                        'kind': 'person', 'aliases': [],
                                        'identity_key': 'linkedin.com/in/jane-example',
                                        'identity_basis': 'linkedin-url',
                                        'merged_from': [],
                                        'updated_at': '2026-11-23T00:00:00Z'},
            }, 'merges': []}


class NormaliserTests(unittest.TestCase):
    def test_host_normalisation_strips_www_trailing_dot_and_case(self):
        self.assertEqual(er.normalise_host('https://www.Canva.com/'), 'canva.com')
        self.assertEqual(er.normalise_host('canva.com.'), 'canva.com')
        self.assertEqual(er.normalise_host('https://airtree.vc/path?q=1'), 'airtree.vc')
        self.assertEqual(er.normalise_host(''), '')
        self.assertEqual(er.normalise_host(None), '')

    def test_linkedin_normalisation_collapses_locale_and_strips_query(self):
        self.assertEqual(
            er.normalise_linkedin('https://au.linkedin.com/in/billbartee'),
            'linkedin.com/in/billbartee')
        self.assertEqual(
            er.normalise_linkedin('https://www.linkedin.com/in/DidierElzinga/?trk=public'),
            'linkedin.com/in/didierelzinga')
        self.assertEqual(
            er.normalise_linkedin('https://www.linkedin.com/in/michael-de-nil/'),
            'linkedin.com/in/michael-de-nil')

    def test_linkedin_company_normalisation(self):
        self.assertEqual(
            er.normalise_linkedin_company(
                'https://www.linkedin.com/company/Forerunner-Ventures/'),
            'linkedin.com/company/forerunner-ventures')
        self.assertEqual(
            er.normalise_linkedin_company(
                'https://au.linkedin.com/company/canva?trk=public'),
            'linkedin.com/company/canva')
        self.assertEqual(
            er.linkedin_external_id('https://linkedin.com/in/jane'),
            'linkedin.com/in/jane')
        self.assertEqual(
            er.linkedin_external_id('https://linkedin.com/company/example'),
            'linkedin.com/company/example')

    def test_linkedin_company_normalisation_rejects_other_urls(self):
        self.assertEqual(
            er.normalise_linkedin_company('https://linkedin.com/in/jane'), '')
        self.assertEqual(
            er.normalise_linkedin_company('https://example.com/company/x'), '')
        self.assertEqual(er.normalise_linkedin_company(''), '')
        self.assertEqual(er.normalise_linkedin_company(None), '')

    def test_linkedin_normalisation_rejects_non_profile_urls(self):
        self.assertEqual(er.normalise_linkedin('https://linkedin.com/company/example'), '')
        self.assertEqual(er.normalise_linkedin('https://example.com/in/jane'), '')
        self.assertEqual(er.normalise_linkedin(''), '')
        self.assertEqual(er.normalise_linkedin(None), '')

    def test_slug_reuses_make_graph_rules(self):
        self.assertEqual(er.slug('Café & Co.'), 'cafe-co')
        self.assertEqual(er.slug('LaunchVic'), 'launchvic')


class MatchingTests(unittest.TestCase):
    def test_exact_host_match_auto_merges(self):
        candidates = er.match_candidates(
            'Canva', 'https://www.canva.com/', 'startup', tiny_registry())
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]['id'], 'startup:canva')
        self.assertEqual(candidates[0]['score'], 1.0)
        self.assertEqual(candidates[0]['basis'], 'identity-key')
        self.assertTrue(candidates[0]['auto_merge'])

    def test_linkedin_match_across_partners_auto_merges(self):
        # Same LinkedIn URL seen at a second firm is the same person,
        # even when the name spelling differs slightly.
        candidates = er.match_candidates(
            'Jane  Example', 'https://linkedin.com/in/jane-example',
            'person', tiny_registry())
        self.assertEqual(candidates[0]['id'], 'person:jane-example')
        self.assertEqual(candidates[0]['score'], 1.0)
        self.assertTrue(candidates[0]['auto_merge'])

    def test_name_only_never_auto_merges(self):
        # An exact name match against a name-only entry is a review
        # proposal at most: no shared identity key, no auto-merge.
        candidates = er.match_candidates(
            'Unreviewed', None, 'partner', tiny_registry())
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]['id'], 'partner:unreviewed')
        self.assertLess(candidates[0]['score'], er.AUTO_MERGE_THRESHOLD)
        self.assertFalse(candidates[0]['auto_merge'])

    def test_name_similarity_alone_is_review_band_only(self):
        candidates = er.match_candidates(
            'Canva Pty Ltd', None, 'startup', tiny_registry())
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]['id'], 'startup:canva')
        self.assertGreaterEqual(candidates[0]['score'], er.REVIEW_MIN_SCORE)
        self.assertLess(candidates[0]['score'], er.AUTO_MERGE_THRESHOLD)
        self.assertFalse(candidates[0]['auto_merge'])

    def test_unrelated_name_produces_no_proposal(self):
        self.assertEqual(
            er.match_candidates('Zebra Finch', None, 'startup', tiny_registry()),
            [])

    def test_matching_is_scoped_to_kind(self):
        # 'Airtree' the startup must not match the partner of the same name.
        self.assertEqual(
            er.match_candidates('Airtree', None, 'startup', tiny_registry()),
            [])


class MergeTests(unittest.TestCase):
    def test_merge_record_round_trip(self):
        registry = tiny_registry()
        registry['entities']['person:jane-example--airtree'] = {
            'name': 'Jane Example', 'kind': 'person', 'aliases': [],
            'identity_key': 'linkedin.com/in/jane-example',
            'identity_basis': 'linkedin-url', 'merged_from': [],
            'updated_at': '2026-11-23T00:00:00Z'}
        er.apply_merge(registry, 'person:jane-example--airtree',
                       'person:jane-example', basis='linkedin-url',
                       decided_by='review-queue',
                       decided_at='2026-11-23T01:00:00Z')
        winner = registry['entities']['person:jane-example']
        self.assertEqual(winner['merged_from'],
                         ['person:jane-example--airtree'])
        self.assertEqual(registry['merges'], [{
            'from': 'person:jane-example--airtree',
            'to': 'person:jane-example', 'basis': 'linkedin-url',
            'decided_by': 'review-queue',
            'decided_at': '2026-11-23T01:00:00Z'}])
        loser = registry['entities']['person:jane-example--airtree']
        self.assertEqual(loser['merged_into'], 'person:jane-example')
        self.assertEqual(
            er.resolve_canonical_id(registry, 'person:jane-example--airtree'),
            'person:jane-example')
        self.assertEqual(
            er.resolve_canonical_id(registry, 'person:jane-example'),
            'person:jane-example')

    def test_merge_rejects_unknown_ids_self_merge_and_double_merge(self):
        registry = tiny_registry()
        with self.assertRaises(ValueError):
            er.apply_merge(registry, 'person:missing', 'person:jane-example',
                           'linkedin-url', 'review-queue')
        with self.assertRaises(ValueError):
            er.apply_merge(registry, 'person:jane-example',
                           'person:jane-example', 'linkedin-url', 'review-queue')
        registry['entities']['person:jane-example--airtree'] = {
            'name': 'Jane Example', 'kind': 'person', 'aliases': [],
            'identity_key': 'linkedin.com/in/jane-example',
            'identity_basis': 'linkedin-url', 'merged_from': [],
            'updated_at': '2026-11-23T00:00:00Z'}
        er.apply_merge(registry, 'person:jane-example--airtree',
                       'person:jane-example', 'linkedin-url', 'review-queue')
        with self.assertRaises(ValueError):
            er.apply_merge(registry, 'person:jane-example--airtree',
                           'person:jane-example', 'linkedin-url', 'review-queue')

    def test_merge_inherits_loser_aliases(self):
        registry = tiny_registry()
        registry['entities']['person:jane-example--airtree'] = {
            'name': 'J. Example', 'kind': 'person', 'aliases': ['Janey'],
            'identity_key': 'linkedin.com/in/jane-example',
            'identity_basis': 'linkedin-url', 'merged_from': [],
            'updated_at': '2026-11-23T00:00:00Z'}
        er.apply_merge(registry, 'person:jane-example--airtree',
                       'person:jane-example', 'linkedin-url', 'review-queue')
        winner = registry['entities']['person:jane-example']
        self.assertIn('J. Example', winner['aliases'])
        self.assertIn('Janey', winner['aliases'])


class UnmergeTests(unittest.TestCase):
    """#68 (DATA-02): a merge is reversible, exactly and durably."""

    def _merged_registry(self):
        registry = tiny_registry()
        registry['entities']['person:jane-example--airtree'] = {
            'name': 'J. Example', 'kind': 'person', 'aliases': ['Janey'],
            'identity_key': 'linkedin.com/in/jane-example',
            'identity_basis': 'linkedin-url', 'merged_from': [],
            'updated_at': '2026-11-23T00:00:00Z'}
        er.apply_merge(registry, 'person:jane-example--airtree',
                       'person:jane-example', basis='linkedin-url',
                       decided_by='review-queue',
                       decided_at='2026-11-23T01:00:00Z')
        return registry

    def test_unmerge_reverses_a_merge_exactly(self):
        registry = self._merged_registry()
        winner = registry['entities']['person:jane-example']
        # Precondition: the merge added both aliases, and its record
        # says exactly which ones it added.
        self.assertEqual(winner['aliases'], ['J. Example', 'Janey'])
        self.assertEqual(registry['merges'][0]['aliases_added'],
                         ['J. Example', 'Janey'])
        er.apply_unmerge(registry, 'person:jane-example--airtree',
                         decided_by='tester',
                         decided_at='2026-11-24T01:00:00Z',
                         reason='Scoped profile is a different person')
        self.assertEqual(registry['merges'], [])
        self.assertEqual(winner['merged_from'], [])
        self.assertEqual(winner['aliases'], [])
        loser = registry['entities']['person:jane-example--airtree']
        self.assertNotIn('merged_into', loser)
        self.assertEqual(
            er.resolve_canonical_id(
                registry, 'person:jane-example--airtree'),
            'person:jane-example--airtree')
        # The reversal is preserved as an audit record carrying the
        # original merge's basis, decider and date.
        self.assertEqual(registry['unmerges'], [{
            'from': 'person:jane-example--airtree',
            'to': 'person:jane-example', 'basis': 'linkedin-url',
            'merge_decided_by': 'review-queue',
            'merge_decided_at': '2026-11-23T01:00:00Z',
            'decided_by': 'tester',
            'decided_at': '2026-11-24T01:00:00Z',
            'reason': 'Scoped profile is a different person'}])

    def test_unmerge_keeps_aliases_the_winner_already_had(self):
        # The winner carried 'Janey' before the merge, so the merge
        # did not add it and the unmerge must not remove it.
        registry = tiny_registry()
        registry['entities']['person:jane-example']['aliases'] = ['Janey']
        registry['entities']['person:jane-example--airtree'] = {
            'name': 'J. Example', 'kind': 'person', 'aliases': ['Janey'],
            'identity_key': 'linkedin.com/in/jane-example',
            'identity_basis': 'linkedin-url', 'merged_from': [],
            'updated_at': '2026-11-23T00:00:00Z'}
        er.apply_merge(registry, 'person:jane-example--airtree',
                       'person:jane-example', basis='linkedin-url',
                       decided_by='review-queue',
                       decided_at='2026-11-23T01:00:00Z')
        self.assertEqual(registry['merges'][0]['aliases_added'],
                         ['J. Example'])
        er.apply_unmerge(registry, 'person:jane-example--airtree',
                         decided_by='tester',
                         decided_at='2026-11-24T01:00:00Z')
        self.assertEqual(
            registry['entities']['person:jane-example']['aliases'],
            ['Janey'])

    def test_unmerge_rejects_unknown_and_unmerged_entities(self):
        registry = tiny_registry()
        with self.assertRaises(ValueError):
            er.apply_unmerge(registry, 'person:missing', 'tester')
        with self.assertRaises(ValueError):
            er.apply_unmerge(registry, 'person:jane-example', 'tester')

    def test_unmerge_reverses_a_legacy_record_without_aliases_added(self):
        # Merge records written before aliases_added existed (e.g. by
        # the review-queue writer) still reverse: the fallback removes
        # the aliases apply_merge would have added.
        registry = self._merged_registry()
        del registry['merges'][0]['aliases_added']
        er.apply_unmerge(registry, 'person:jane-example--airtree',
                         decided_by='tester',
                         decided_at='2026-11-24T01:00:00Z')
        winner = registry['entities']['person:jane-example']
        self.assertEqual(winner['aliases'], [])
        self.assertEqual(winner['merged_from'], [])
        self.assertEqual(registry['merges'], [])

    def test_record_unmerge_round_trip_through_the_log_file(self):
        with tempfile.TemporaryDirectory() as temp:
            record = er.record_unmerge(
                temp, 'person:jane-example--airtree', 'person:jane-example',
                decided_by='tester', decided_at='2026-11-24T01:00:00Z',
                reason='Not the same person')
            self.assertEqual(er.load_unmerges(temp), [record])
            with self.assertRaises(ValueError):
                er.record_unmerge(
                    temp, 'person:jane-example--airtree',
                    'person:jane-example', decided_by='tester')
            # Replay over a merged registry splits the pair, and
            # replaying again is a no-op.
            registry = self._merged_registry()
            er.replay_unmerges(registry, temp)
            self.assertEqual(registry['merges'], [])
            self.assertEqual(len(registry['unmerges']), 1)
            er.replay_unmerges(registry, temp)
            self.assertEqual(len(registry['unmerges']), 1)

    def test_replay_unmerges_without_a_log_file_is_a_no_op(self):
        with tempfile.TemporaryDirectory() as temp:
            registry = self._merged_registry()
            er.replay_unmerges(registry, temp)
            self.assertEqual(len(registry['merges']), 1)
            self.assertEqual(registry['unmerges'], [])


class ExternalIdMergeTests(unittest.TestCase):
    """#68 (DATA-02): external IDs survive a merge and reverse with it."""

    def _registry(self):
        registry = tiny_registry()
        registry['entities']['startup:canva']['external_ids'] = {
            'linkedin': 'linkedin.com/company/canva'}
        registry['entities']['startup:canva-labs'] = {
            'name': 'Canva Labs', 'kind': 'startup', 'aliases': [],
            'identity_key': None, 'identity_basis': 'name-only',
            'merged_from': [], 'updated_at': '2026-11-23T00:00:00Z',
            'external_ids': {'linkedin': 'linkedin.com/company/canva-labs'}}
        return registry

    def test_merge_keeps_winners_external_id_and_records_nothing(self):
        # Same scheme on both sides: the winner's asserted identifier
        # wins; the loser's stays on the loser entity, unabsorbed.
        registry = self._registry()
        er.apply_merge(registry, 'startup:canva-labs', 'startup:canva',
                       basis='review', decided_by='tester',
                       decided_at='2026-11-23T01:00:00Z')
        winner = registry['entities']['startup:canva']
        self.assertEqual(winner['external_ids'],
                         {'linkedin': 'linkedin.com/company/canva'})
        self.assertNotIn('external_ids_added', registry['merges'][0])
        er.apply_unmerge(registry, 'startup:canva-labs', decided_by='tester',
                         decided_at='2026-11-23T02:00:00Z')
        self.assertEqual(winner['external_ids'],
                         {'linkedin': 'linkedin.com/company/canva'})

    def test_merge_absorbs_and_unmerge_removes_external_ids(self):
        registry = self._registry()
        del registry['entities']['startup:canva']['external_ids']
        er.apply_merge(registry, 'startup:canva-labs', 'startup:canva',
                       basis='review', decided_by='tester',
                       decided_at='2026-11-23T01:00:00Z')
        winner = registry['entities']['startup:canva']
        self.assertEqual(winner['external_ids'],
                         {'linkedin': 'linkedin.com/company/canva-labs'})
        self.assertEqual(registry['merges'][0]['external_ids_added'],
                         {'linkedin': 'linkedin.com/company/canva-labs'})
        er.apply_unmerge(registry, 'startup:canva-labs', decided_by='tester',
                         decided_at='2026-11-23T02:00:00Z')
        self.assertNotIn('external_ids', winner)
        # The loser's own record was never stripped.
        self.assertEqual(
            registry['entities']['startup:canva-labs']['external_ids'],
            {'linkedin': 'linkedin.com/company/canva-labs'})


class FormerNameMergeTests(unittest.TestCase):
    """#68 (DATA-02): former names and website history survive a merge
    and reverse with it, like external IDs."""

    def _registry(self):
        registry = tiny_registry()
        registry['entities']['startup:canva-labs'] = {
            'name': 'Canva Labs', 'kind': 'startup', 'aliases': [],
            'identity_key': 'canvalabs.example', 'identity_basis': 'website-host',
            'merged_from': [], 'updated_at': '2026-11-23T00:00:00Z',
            'former_names': ['Canva Labs Old'],
            'website_history': ['old-canvalabs.example']}
        return registry

    def test_merge_absorbs_and_unmerge_removes_former_names(self):
        registry = self._registry()
        er.apply_merge(registry, 'startup:canva-labs', 'startup:canva',
                       basis='review', decided_by='tester',
                       decided_at='2026-11-23T01:00:00Z')
        winner = registry['entities']['startup:canva']
        self.assertEqual(winner['former_names'], ['Canva Labs Old'])
        self.assertEqual(winner['website_history'],
                         ['old-canvalabs.example'])
        record = registry['merges'][0]
        self.assertEqual(record['former_names_added'], ['Canva Labs Old'])
        self.assertEqual(record['website_history_added'],
                         ['old-canvalabs.example'])
        er.apply_unmerge(registry, 'startup:canva-labs', decided_by='tester',
                         decided_at='2026-11-23T02:00:00Z')
        self.assertNotIn('former_names', winner)
        self.assertNotIn('website_history', winner)
        loser = registry['entities']['startup:canva-labs']
        self.assertEqual(loser['former_names'], ['Canva Labs Old'])
        self.assertEqual(loser['website_history'],
                         ['old-canvalabs.example'])


class UnmergeRegenerationTests(unittest.TestCase):
    """A recorded unmerge survives regeneration of the registry."""

    GENERATED_AT = '2026-11-25T00:00:00Z'

    def _build(self, temp, unmerges=None):
        data = Path(temp)
        (data / 'partner-leads.json').write_text('[]', encoding='utf-8')
        (data / 'partners-reviewed.json').write_text('{}', encoding='utf-8')
        (data / 'partner-profiles.json').write_text(
            json.dumps({'Example Capital': {
                'people': [{'name': 'Jane Example', 'role': 'Partner',
                            'source': 'https://example.vc/team',
                            'linkedin':
                                'https://www.linkedin.com/in/jane-example'}],
                'companies': [], 'sponsors': []}}), encoding='utf-8')
        (data / 'startup-research.json').write_text(
            json.dumps({'startups': []}), encoding='utf-8')
        if unmerges is not None:
            (data / 'identity-unmerges.json').write_text(
                json.dumps({'version': 1, 'unmerges': unmerges}),
                encoding='utf-8')
        return er.build_registry(data_dir=data, source_revision='test',
                                 generated_at=self.GENERATED_AT)

    def test_recorded_unmerge_survives_regeneration(self):
        record = {'from': 'person:jane-example--example-capital',
                  'to': 'person:jane-example', 'decided_by': 'tester',
                  'decided_at': '2026-11-26T00:00:00Z',
                  'reason': 'Namesakes, not the same person'}
        with tempfile.TemporaryDirectory() as temp:
            merged = self._build(temp)
            self.assertEqual(len(merged['merges']), 1)
            split = self._build(temp, unmerges=[record])
            self.assertEqual(split['merges'], [])
            scoped = split['entities'][
                'person:jane-example--example-capital']
            self.assertNotIn('merged_into', scoped)
            self.assertEqual(
                split['entities']['person:jane-example']['merged_from'],
                [])
            self.assertEqual(len(split['unmerges']), 1)
            self.assertEqual(split['unmerges'][0]['basis'], 'linkedin-url')
            self.assertEqual(split['unmerges'][0]['reason'],
                             'Namesakes, not the same person')
            # Regenerating again yields the identical split registry.
            self.assertEqual(self._build(temp, unmerges=[record]), split)


class StartupAliasDeclarationTests(unittest.TestCase):
    def test_aliases_require_canonical_website_and_live_fact_source(self):
        home = 'https://reviewed.example/'
        source = 'https://registry.example/record/42'
        facts = [{'key': 'prior-name', 'source': source}]
        record = {'name': 'New Name', 'website': home, 'profile_facts': facts}
        good = {'website': home, 'aliases': ['Former Name'], 'source': source}
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            for name, content in [
                ('partner-leads.json', []), ('partners-reviewed.json', {}),
                ('partner-profiles.json', {}), ('startup-research.json', {'startups': [record]}),
            ]:
                (data / name).write_text(json.dumps(content))
            aliases = data / 'startup-identity-aliases.json'
            aliases.write_text(json.dumps({'startup:new-name': good}))
            result = er.build_registry(data_dir=data)
            self.assertEqual(result['entities']['startup:new-name']['aliases'], ['Former Name'])
            self.assertNotIn('startup:former-name', result['entities'])
            self.assertEqual(result['merges'], [])
            for sid, declaration in [
                ('startup:unrelated', good), ('startup:new-name', None),
                ('startup:new-name', {**good, 'source': 'https://registry.example/else'}),
                ('startup:new-name', {**good, 'website': 'https://other.example/'}),
                ('startup:new-name', {**good, 'aliases': ['Former Name', 'former name']}),
            ]:
                with self.subTest(sid=sid, declaration=declaration):
                    aliases.write_text(json.dumps({sid: declaration}))
                    with self.assertRaises(ValueError):
                        er.build_registry(data_dir=data)


    def test_former_names_and_websites_bind_like_aliases(self):
        home = 'https://reviewed.example/'
        source = 'https://registry.example/record/42'
        facts = [{'key': 'rename', 'source': source}]
        record = {'name': 'New Name', 'website': home, 'profile_facts': facts}
        good = {'website': home, 'former_names': ['Old Name'],
                'former_websites': ['old.example'], 'source': source}
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            for name, content in [
                ('partner-leads.json', []), ('partners-reviewed.json', {}),
                ('partner-profiles.json', {}), ('startup-research.json', {'startups': [record]}),
            ]:
                (data / name).write_text(json.dumps(content))
            aliases = data / 'startup-identity-aliases.json'
            aliases.write_text(json.dumps({'startup:new-name': good}))
            result = er.build_registry(data_dir=data)
            entity = result['entities']['startup:new-name']
            self.assertEqual(entity['former_names'], ['Old Name'])
            self.assertEqual(entity['website_history'], ['old.example'])
            self.assertEqual(entity['aliases'], [])
            for declaration in [
                {**good, 'source': 'https://registry.example/else'},
                {**good, 'former_names': ['New Name']},
                {**good, 'former_websites': ['reviewed.example']},
                {**good, 'former_websites': ['https://old.example/']},
                {**good, 'former_names': [], 'former_websites': []},
            ]:
                with self.subTest(declaration=declaration):
                    aliases.write_text(json.dumps(
                        {'startup:new-name': declaration}))
                    with self.assertRaises(ValueError):
                        er.build_registry(data_dir=data)


class SeedTests(unittest.TestCase):
    def test_registry_seed_is_structurally_sound(self):
        registry = er.build_registry()
        self.assertEqual(registry['version'], 1)
        self.assertTrue(registry['generated_at'])
        self.assertTrue(registry['source_revision'])
        entities = registry['entities']
        kinds = {}
        for entity_id, entity in entities.items():
            # Canonical IDs are kind:slug(name); profile people stay
            # scoped per partner as person:<slug>--<partner>.
            expected = f"{entity['kind']}:{er.slug(entity['name'])}"
            if entity['kind'] == 'person' and '--' in entity_id:
                self.assertRegex(
                    entity_id,
                    r'^person:[a-z0-9-]+--[a-z0-9-]+$')
                self.assertTrue(entity_id.startswith(expected + '--'))
            else:
                self.assertEqual(entity_id, expected)
            self.assertEqual(set(entity), {
                'name', 'kind', 'aliases', 'identity_key', 'identity_basis',
                'merged_from', 'updated_at'} |
                ({'merged_into'} if entity.get('merged_into') else set()) |
                ({'external_ids'} if entity.get('external_ids') else set()) |
                ({'former_names'} if entity.get('former_names') else set()) |
                ({'website_history'} if entity.get('website_history') else set()))
            if entity.get('former_names'):
                self.assertNotIn(entity['name'].casefold(),
                                 {f.casefold()
                                  for f in entity['former_names']})
            if entity.get('website_history'):
                self.assertNotIn(entity['identity_key'],
                                 entity['website_history'])
            if entity.get('external_ids'):
                # External IDs are normalised LinkedIn URLs only, and
                # a person's external ID is their identity key.
                self.assertEqual(set(entity['external_ids']), {'linkedin'})
                self.assertTrue(er.linkedin_external_id(
                    entity['external_ids']['linkedin']))
                if entity['kind'] == 'person':
                    self.assertEqual(entity['external_ids']['linkedin'],
                                     entity['identity_key'])
            self.assertIn(entity['identity_basis'],
                          {'website-host', 'linkedin-url', 'name-only'})
            self.assertTrue(entity['updated_at'])
            if entity['identity_basis'] == 'name-only':
                self.assertIsNone(entity['identity_key'])
            else:
                self.assertTrue(entity['identity_key'])
            self.assertIsInstance(entity['aliases'], list)
            self.assertIsInstance(entity['merged_from'], list)
            kinds[entity['kind']] = kinds.get(entity['kind'], 0) + 1
        # Every merge is recorded in both places and resolves.
        for merge in registry['merges']:
            self.assertIn(merge['from'], entities)
            self.assertIn(merge['to'], entities)
            self.assertIn(merge['from'], entities[merge['to']]['merged_from'])
            self.assertEqual(entities[merge['from']]['merged_into'], merge['to'])
            self.assertEqual(er.resolve_canonical_id(registry, merge['from']),
                             merge['to'])
        self.assertTrue(all(kinds.values()))
        # Spot-check real records from the files on disk (branch data).
        self.assertEqual(entities['startup:canva']['identity_key'], 'canva.com')
        self.assertEqual(entities['startup:canva']['identity_basis'], 'website-host')
        self.assertEqual(entities['partner:airtree']['identity_key'], 'airtree.vc')
        self.assertEqual(entities['startup:fusion-books']['identity_basis'], 'website-host')
        self.assertEqual(entities['startup:fusion-books']['identity_key'], 'fusionbooks.com.au')
        self.assertEqual(
            entities['person:bill-bartee']['identity_key'],
            'linkedin.com/in/billbartee')
        # External identifiers (#68): reviewed LinkedIn URLs land in
        # external_ids — a partner's company page, a startup's company
        # page from its socials, and a person's profile URL.
        self.assertEqual(
            entities['partner:forerunner']['external_ids'],
            {'linkedin': 'linkedin.com/company/forerunner-ventures'})
        self.assertEqual(
            entities['startup:canva']['external_ids'],
            {'linkedin': 'linkedin.com/company/canva'})
        self.assertEqual(
            entities['person:bill-bartee']['external_ids'],
            {'linkedin': 'linkedin.com/in/billbartee'})
        # Former names and website history (#68): Wise's own rename
        # announcement (22 Feb 2021) asserts the TransferWise name and
        # the transferwise.com host it replaced.
        self.assertEqual(
            entities['startup:wise']['former_names'], ['TransferWise'])
        self.assertEqual(
            entities['startup:wise']['website_history'],
            ['transferwise.com'])
        # Carta's former name (#68): USV, which led the Series A when
        # the company was called eShares, records the Q4 2017 rebrand
        # to Carta — no former website is asserted.
        self.assertEqual(
            entities['startup:carta']['former_names'], ['eShares'])
        self.assertNotIn('website_history', entities['startup:carta'])
        # Gusto's former name (#68): TechCrunch reported on
        # 17 September 2015 that ZenPayroll changed its name to
        # Gusto — no former website is asserted.
        self.assertEqual(
            entities['startup:gusto']['former_names'], ['ZenPayroll'])
        self.assertNotIn('website_history', entities['startup:gusto'])
        # DoorDash's former name (#68): the company's Form 10-K for
        # FY2020 states it was incorporated in 2013 as Palo Alto
        # Delivery Inc. and changed its name to DoorDash, Inc. in
        # 2015 — no former website is asserted.
        self.assertEqual(
            entities['startup:doordash']['former_names'],
            ['Palo Alto Delivery Inc.'])
        self.assertNotIn('website_history', entities['startup:doordash'])
        # dbt Labs' former name (#68): the company's own post of
        # 30 June 2021 announced 'Goodbye Fishtown Analytics, Hello
        # dbt Labs!' — no former website is asserted.
        self.assertEqual(
            entities['startup:dbt-labs']['former_names'],
            ['Fishtown Analytics'])
        self.assertNotIn('website_history', entities['startup:dbt-labs'])
        # Arcadia's former name (#68): the company's own
        # company-history page records it was originally launched
        # as Arcadia Power in 2014 and rebranded to Arcadia in
        # 2019 — no former website is asserted.
        self.assertEqual(
            entities['startup:arcadia']['former_names'],
            ['Arcadia Power'])
        self.assertNotIn('website_history', entities['startup:arcadia'])
        # Box's former name (#68): the company's own SEC filing
        # states 'We changed our name from Box.Net, Inc. to Box,
        # Inc. in November 2011' — no former website is asserted.
        self.assertEqual(
            entities['startup:box']['former_names'],
            ['Box.net'])
        self.assertNotIn('website_history', entities['startup:box'])
        # Groupon's former name (#68): the company's own Form
        # 10-K states it was incorporated on 15 January 2008
        # under the name 'ThePoint.com, Inc.' and officially
        # changed its name to Groupon, Inc. on 16 June 2009 —
        # no former website is asserted.
        self.assertEqual(
            entities['startup:groupon']['former_names'],
            ['ThePoint.com'])
        self.assertNotIn('website_history', entities['startup:groupon'])
        # Discord's former name (#68): Global Venturing's
        # February 2016 funding report describes the company as
        # 'Discord, formerly game developer Hammer & Chisel' —
        # the studio founded in 2012, under which name the 2013
        # Series A and February 2015 rounds were raised before
        # the May 2015 Discord launch. No former website is
        # asserted.
        self.assertEqual(
            entities['startup:discord']['former_names'],
            ['Hammer & Chisel'])
        self.assertNotIn('website_history', entities['startup:discord'])
        # Grab's former name (#68): the company's own press
        # release of 28 January 2016 announced 'GrabTaxi,
        # Southeast Asia's leading ride-hailing platform,
        # rebrands to Grab today', bringing GrabTaxi, GrabCar,
        # GrabBike, GrabHitch and GrabExpress under the single
        # Grab brand. No former website is asserted.
        self.assertEqual(
            entities['startup:grab']['former_names'],
            ['GrabTaxi'])
        self.assertNotIn('website_history', entities['startup:grab'])
        # GitHub's former name (#68): the company's own blog
        # post of 22 January 2010 states 'We originally
        # incorporated Logical Awesome LLC prior to launching
        # GitHub' and announced it was operating as GitHub,
        # Inc. from 1 January 2010 after changing the name on
        # converting from an LLC to a C-Corp. No former website
        # is asserted.
        self.assertEqual(
            entities['startup:github']['former_names'],
            ['Logical Awesome'])
        self.assertNotIn('website_history', entities['startup:github'])
        # Grafana Labs' former name (#68): the company's own
        # history states 'Grafana Labs (formerly known as
        # Raintank) was founded in 2014' — the company rebranded
        # from Raintank to Grafana Labs in March 2017. No former
        # website is asserted.
        self.assertEqual(
            entities['startup:grafana-labs']['former_names'],
            ['Raintank'])
        self.assertNotIn('website_history', entities['startup:grafana-labs'])
        # Bloom Institute of Technology's former name (#68): the
        # company's own announcement states 'Lambda School has
        # become Bloom Institute of Technology' — the school was
        # founded as Lambda School in 2017 and rebranded in
        # November 2021. No former website is asserted.
        self.assertEqual(
            entities['startup:bloom-institute-of-technology']['former_names'],
            ['Lambda School'])
        self.assertNotIn('website_history', entities['startup:bloom-institute-of-technology'])
        # Contentful's former name (#68): founder Sascha
        # Konietzke's own company history states he started
        # building StorageRoom in 2010 and, with Paolo Negri,
        # rebuilt it from scratch as Contentful in 2012.
        # No former website is asserted.
        self.assertEqual(
            entities['startup:contentful']['former_names'],
            ['StorageRoom'])
        self.assertNotIn('website_history', entities['startup:contentful'])
        # BlaBlaCar's former name (#68): the company's own
        # history states Frédéric Mazzella founded the company
        # in 2006, 'giving birth to Covoiturage.fr', and that
        # the platform was renamed BlaBlaCar — the former
        # website host covoiturage.fr is asserted.
        self.assertEqual(
            entities['startup:blablacar']['former_names'],
            ['Covoiturage.fr'])
        self.assertEqual(
            entities['startup:blablacar']['website_history'],
            ['covoiturage.fr'])
        # Copper (CRM)'s former name (#68): the company's own
        # rename announcement states 'We've changed our name:
        # ProsperWorks is now Copper' and 'When we founded
        # ProsperWorks in 2014, we set out to disrupt the world
        # of traditional CRM software' — no former website is
        # asserted.
        self.assertEqual(
            entities['startup:copper-crm']['former_names'],
            ['ProsperWorks'])
        self.assertNotIn('website_history', entities['startup:copper-crm'])
        # Consensys's former name (#68): the company's own
        # history states 'November 2014 Block 0: Consensus
        # Systems (Consensys) is founded by Joseph Lubin' —
        # ConsenSys is the contracted styling of the founding
        # name; no former website is asserted.
        self.assertEqual(
            entities['startup:consensys']['former_names'],
            ['Consensus Systems'])
        self.assertNotIn('website_history', entities['startup:consensys'])
        # Docker, Inc.'s former name (#68): the company's own
        # press release of 29 October 2013 is titled 'dotCloud,
        # Inc. is now Docker, Inc.' and announced the name
        # change effective immediately — the dotCloud PaaS kept
        # the old name and was sold in 2014, so no former
        # website is asserted.
        self.assertEqual(
            entities['startup:docker-inc']['former_names'],
            ['dotCloud'])
        self.assertNotIn('website_history', entities['startup:docker-inc'])
        # Ampleforth's former name (#68): Crowdfund Insider
        # reported on 10 December 2018 that 'Fragments has
        # rebranded itself as Ampleforth' as it introduced its
        # Amples token; the bound profile fact
        # (former-name-fragments) already records this in the
        # research file — no former website is asserted.
        self.assertEqual(
            entities['startup:ampleforth']['former_names'],
            ['Fragments'])
        self.assertNotIn('website_history', entities['startup:ampleforth'])
        # Anomali's former name (#68): the company's own press
        # release of 21 April 2016 states 'The company rebranded
        # itself in February 2016, changing its name from
        # ThreatStream to Anomali' — ThreatStream was retained
        # as the name of the company's threat intelligence
        # platform, so no former website is asserted.
        self.assertEqual(
            entities['startup:anomali']['former_names'],
            ['ThreatStream'])
        self.assertNotIn('website_history', entities['startup:anomali'])
        # Clearco's former name (#68): the company's own
        # announcement of 20 April 2021 (PR Newswire, source
        # Clearco) states it was 'rebranding as Clearco', that
        # 'The move from Clearbanc to Clearco really signals our
        # move beyond capital', and that it was 'Co-founded as
        # Clearbanc in 2015' — no former website is asserted.
        self.assertEqual(
            entities['startup:clearco']['former_names'],
            ['Clearbanc'])
        self.assertNotIn('website_history', entities['startup:clearco'])
        # Airtable's former name (#68): Wikipedia's infobox lists
        # 'Former name: Formagrid Inc.' and CB Insights records
        # the company 'was formerly known as Formagrid' — the
        # founding corporate name, with no former website asserted.
        self.assertEqual(
            entities['startup:airtable']['former_names'],
            ['Formagrid'])
        self.assertNotIn('website_history', entities['startup:airtable'])
        # Forage's former name (#68): TechCrunch reported on
        # 17 Sep 2020 that InsideSherpa had rebranded to Forage
        # alongside its Series A — no former website asserted.
        self.assertEqual(
            entities['startup:forage-formerly-insidesherpa']['former_names'],
            ['InsideSherpa'])
        self.assertNotIn(
            'website_history',
            entities['startup:forage-formerly-insidesherpa'])
        # Fluid's former name (#68): the company's own
        # announcement, dated 5 Dec 2026 and headlined 'Clusy
        # Inc. is now Fluid', states the name change from Clusy
        # Inc. to Fluid and the home moving to fluid.sh — the
        # former website host clusy.io is asserted.
        self.assertEqual(
            entities['startup:fluid-formerly-clusy-inc']['former_names'],
            ['Clusy Inc.'])
        self.assertEqual(
            entities['startup:fluid-formerly-clusy-inc']['website_history'],
            ['clusy.io'])
        # Gainsight's former name (#68): the company's own
        # Series A announcement, dated 17 Apr 2013, opens
        # 'Gainsight, formerly known as JBara Software' — the
        # founding name, with no former website asserted.
        self.assertEqual(
            entities['startup:gainsight']['former_names'],
            ['JBara Software'])
        self.assertNotIn('website_history', entities['startup:gainsight'])
        # Gel's former name (#68): the company's own
        # announcement, 'EdgeDB is now Gel and Postgres is
        # the future', states 'EdgeDB is rebranding as Gel'
        # and that nothing changes aside from the name — the
        # same company, same team and same mission, with no
        # former website asserted.
        self.assertEqual(
            entities['startup:gel']['former_names'], ['EdgeDB'])
        self.assertNotIn('website_history', entities['startup:gel'])
        # Gem's former name (#68): the company's own
        # announcement of 12 March 2019, 'ZenSourcer
        # Announces Rebrand to Gem and $9M in Series A
        # Funding', records the rebrand from ZenSourcer
        # to Gem, with no former website asserted.
        self.assertEqual(
            entities['startup:gem']['former_names'], ['ZenSourcer'])
        self.assertNotIn('website_history', entities['startup:gem'])
        # Dialpad's former name (#68): the company's own
        # announcement of 7 March 2016, 'Switch.co Renames
        # as Dialpad', records that it 'has changed its
        # name from Switch.co' and describes Dialpad as
        # 'Formerly known as Switch.co', with no former
        # website asserted.
        self.assertEqual(
            entities['startup:dialpad']['former_names'], ['Switch.co'])
        self.assertNotIn('website_history', entities['startup:dialpad'])
        # Dagster Labs' former name (#68): the company's own
        # announcement of 21 August 2023, 'Introducing
        # Dagster Labs', records that 'the company formerly
        # known as Elementl is now doing business as Dagster
        # Labs' and that Elementl 'is changing its name to
        # Dagster Labs', with no former website asserted.
        self.assertEqual(
            entities['startup:dagster-labs']['former_names'], ['Elementl'])
        self.assertNotIn(
            'website_history', entities['startup:dagster-labs'])
        # Buildkite's former name (#68): the company's own
        # announcement of 12 December 2014, 'Goodbye Buildbox,
        # Hello Buildkite', records 'From today onwards we have
        # a new name: Buildkite', after a name clash with
        # another software company at buildbox.com, with no
        # former website asserted.
        self.assertEqual(
            entities['startup:buildkite']['former_names'], ['Buildbox'])
        self.assertNotIn(
            'website_history', entities['startup:buildkite'])
        # Celestia's former name (#68): the project's own
        # announcement of 15 June 2021, 'LazyLedger is now
        # Celestia', records 'we are henceforth rebranding
        # LazyLedger as Celestia', with no former website
        # asserted.
        self.assertEqual(
            entities['startup:celestia']['former_names'], ['LazyLedger'])
        self.assertNotIn(
            'website_history', entities['startup:celestia'])
        # Google's former name (#68): the company's own
        # story states 'They called this search engine
        # Backrub' and 'Soon after, Backrub was renamed
        # Google (phew)' — the Stanford search engine of
        # Page and Brin, renamed before incorporation,
        # with no former website asserted.
        self.assertEqual(
            entities['startup:google']['former_names'], ['Backrub'])
        self.assertNotIn('website_history', entities['startup:google'])
        # Faire's former name (#68): the company's own design blog
        # states 'we were rebranding our company from "Indigo
        # Fair" to Faire' almost two years into the company —
        # no former website is asserted.
        self.assertEqual(
            entities['startup:faire']['former_names'],
            ['Indigo Fair'])
        self.assertNotIn('website_history', entities['startup:faire'])
        # Elastic's former name (#68): the company's own press
        # release of 10 March 2015 announced it was changing its
        # company name from Elasticsearch to Elastic — no former
        # website is asserted.
        self.assertEqual(
            entities['startup:elastic']['former_names'],
            ['Elasticsearch'])
        self.assertNotIn('website_history', entities['startup:elastic'])
        # Exa's former name (#68): the company's own 'Announcing Exa'
        # post states 'we're renaming Metaphor to Exa' (January 2024)
        # — no former website is asserted.
        self.assertEqual(
            entities['startup:exa']['former_names'],
            ['Metaphor'])
        self.assertNotIn('website_history', entities['startup:exa'])
        # UiPath's former name (#68): the Széchenyi Funds history of
        # Romania's first unicorn states DeskOver was renamed UiPath
        # in 2015 — no former website is asserted.
        self.assertEqual(
            entities['startup:uipath']['former_names'], ['DeskOver'])
        self.assertNotIn('website_history', entities['startup:uipath'])
        # Stripe's former name (#68): Contrary Research's founding
        # history records the venture was known as /dev/payments before
        # the rename to Stripe — no former website is asserted.
        self.assertEqual(
            entities['startup:stripe']['former_names'], ['/dev/payments'])
        self.assertNotIn('website_history', entities['startup:stripe'])
        # Loam Bio's former name (#68): AgFunderNews reported in
        # October 2021 that Soil Carbon Co had rebranded to Loam Bio
        # alongside its Series A — no former website is asserted.
        self.assertEqual(
            entities['startup:loam-bio']['former_names'], ['Soil Carbon Co'])
        self.assertNotIn('website_history', entities['startup:loam-bio'])
        # ablefy's former name (#68): the company's own press release
        # 'Aus elopage wird ablefy' states elopage is now ablefy —
        # no former website is asserted.
        self.assertEqual(
            entities['startup:ablefy']['former_names'], ['elopage'])
        self.assertNotIn('website_history', entities['startup:ablefy'])
        # 7 Cups' former name (#68): the company's own FAQ states
        # 'We changed from 7 Cups of Tea to 7 Cups' — no former
        # website is asserted.
        self.assertEqual(
            entities['startup:7-cups']['former_names'], ['7 Cups of Tea'])
        self.assertNotIn('website_history', entities['startup:7-cups'])
        # alphin's former name (#68): the company's own GTC state
        # 'alphin GmbH (formerly Freachly GmbH)' and 'alphin
        # technologies Ltd. (formerly Freachly Ltd.)' — no former
        # website is asserted.
        self.assertEqual(
            entities['startup:alphin']['former_names'], ['Freachly'])
        self.assertNotIn('website_history', entities['startup:alphin'])
        # Attio's former name (#68): GTM Unpacked's source-backed case
        # states 'Attio began as Fundstack' and records Fundstack's
        # customers moving across to Attio — no former website is
        # asserted.
        self.assertEqual(
            entities['startup:attio']['former_names'], ['Fundstack'])
        self.assertNotIn('website_history', entities['startup:attio'])
        # 1Password's former name (#68): 1Password's own blog records
        # that the app launched in 2006 known as 1Passwd (TidBITS
        # reported '1Passwd 2.0' that November) — no former website
        # is asserted.
        self.assertEqual(
            entities['startup:1password']['former_names'], ['1Passwd'])
        self.assertNotIn('website_history', entities['startup:1password'])
        # Accelo's former name (#68): Accelo's own About page states
        # its MVP was 'originally AffinityLive' and that in June 2015
        # it 'rebranded and renamed the company Accelo' — no former
        # website is asserted.
        self.assertEqual(
            entities['startup:accelo']['former_names'], ['AffinityLive'])
        self.assertNotIn('website_history', entities['startup:accelo'])
        # AMBOSS's former name (#68): AMBOSS's own blog states the
        # platform 'was launched in 2012 under Miamed GmbH in
        # Germany' — no former website is asserted.
        self.assertEqual(
            entities['startup:amboss']['former_names'], ['Miamed'])
        self.assertNotIn('website_history', entities['startup:amboss'])
        # Aaptiv's former name (#68): the company's own 3 Nov 2016
        # press release announces the company-wide rebrand from
        # Skyfit to Aaptiv — no former website is asserted.
        self.assertEqual(
            entities['startup:aaptiv']['former_names'], ['Skyfit'])
        self.assertNotIn('website_history', entities['startup:aaptiv'])
        # Airbnb's former name (#68): Airbnb's own About page records
        # that it launched as Airbed & Breakfast and officially changed
        # its name to Airbnb in March 2009.
        self.assertEqual(
            entities['startup:airbnb']['former_names'],
            ['Airbed & Breakfast'])
        self.assertEqual(
            entities['startup:airbnb']['website_history'],
            ['airbedandbreakfast.com'])
        # Aave's former name (#68): ETHLend's own 18 Sep 2018 press
        # release announces the launch of Aave as its new parent
        # company, with ETHLend becoming a subsidiary brand — no
        # former website is asserted.
        self.assertEqual(
            entities['startup:aave']['former_names'], ['ETHLend'])
        self.assertNotIn('website_history', entities['startup:aave'])
        # airSlate's former name (#68): the Florida Division of
        # Corporations name history for Airslate, Inc. records a
        # name-change amendment filed 23 Jan 2019 whose old name was
        # PDFFILLER, INC. — no former website is asserted, as
        # pdffiller.com remains the pdfFiller product site.
        self.assertEqual(
            entities['startup:airslate']['former_names'], ['pdfFiller'])
        self.assertNotIn('website_history', entities['startup:airslate'])
        # Amplitude's former name (#68): its SEC Form S-1 states the
        # company was incorporated in Delaware in November 2011 as
        # Sonalight, Inc. and changed its name to Amplitude, Inc. in
        # December 2014 — no former website is asserted.
        self.assertEqual(
            entities['startup:amplitude']['former_names'], ['Sonalight'])
        self.assertNotIn('website_history', entities['startup:amplitude'])
        # Qventus's former name (#68): the company's own PRNewswire
        # announcement of 1 March 2017 states analyticsMD changed its
        # name to Qventus — no former website is asserted.
        self.assertEqual(
            entities['startup:qventus']['former_names'], ['AnalyticsMD'])
        self.assertNotIn('website_history', entities['startup:qventus'])
        # Distinguish the company (Tachyon Nexus) from the project (Tachyon).
        self.assertEqual(
            entities['startup:alluxio']['former_names'], ['Tachyon Nexus'])
        self.assertNotIn('website_history', entities['startup:alluxio'])
        # Ancestry's former name (#68): the company's SEC Form S-1
        # (filed 3 Aug 2009) records the name was changed to The
        # Generations Network, Inc. in November 2006 and then to
        # Ancestry.com Inc. in July 2009 — no former website asserted.
        self.assertEqual(
            entities['startup:ancestry']['former_names'],
            ['The Generations Network'])
        self.assertNotIn('website_history', entities['startup:ancestry'])
        # AKASA's former name (#68): the company's own press release
        # of 23 Mar 2021 (PRNewswire, Series B announcement) introduces
        # it as "AKASA (formerly known as Alpha Health)" — no former
        # website asserted.
        self.assertEqual(
            entities['startup:akasa']['former_names'], ['Alpha Health'])
        self.assertNotIn('website_history', entities['startup:akasa'])
        # Alteryx's former name (#68): founded in 1997 as SRC, LLC;
        # the company's own press release of 24 Mar 2010 ("SRC, LLC is
        # now Alteryx") announces the change to its core product's
        # name — no former website asserted.
        self.assertEqual(
            entities['startup:alteryx']['former_names'], ['SRC, LLC'])
        self.assertNotIn('website_history', entities['startup:alteryx'])
        # Meta Platforms' former name (#68): the company's own
        # newsroom announcement of 28 Oct 2021 ("The Facebook Company
        # Is Now Meta") records the rename from Facebook, Inc. — no
        # former website asserted, as facebook.com remains the live
        # site of the Facebook product.
        self.assertEqual(
            entities['startup:meta-platforms']['former_names'],
            ['Facebook, Inc.'])
        self.assertNotIn(
            'website_history', entities['startup:meta-platforms'])
        # Braze's former name (#68): the company's own article
        # ("A Braze New World", 7 Dec 2017) records that Appboy
        # was renamed Braze, officially as of 16 Nov 2017 — no
        # former website is asserted.
        self.assertEqual(
            entities['startup:braze']['former_names'],
            ['Appboy'])
        self.assertNotIn('website_history', entities['startup:braze'])
        with_external = [e for e in entities.values()
                         if e.get('external_ids')]
        self.assertGreater(len(with_external), 250)
        self.assertEqual(
            entities['person:bill-bartee']['merged_from'],
            ['person:bill-bartee--main-sequence'])
        self.assertEqual(
            entities['person:didier-elzinga']['identity_key'],
            'linkedin.com/in/didierelzinga')
        self.assertEqual(
            entities['person:michael-de-nil']['identity_key'],
            'linkedin.com/in/michael-de-nil')
        # The LinkedIn-carrying profile people are the seeded merges:
        # the original four plus the 14 recorded on 27 Nov 2026 (#366),
        # plus the three whose LinkedIn was recorded via their profile
        # socials later the same day (person-socials units 015-018).
        seeded = [m for m in registry['merges']
                  if m['decided_by'] == 'seed:reviewed-data']
        self.assertEqual(len(seeded), 21)
        self.assertEqual(
            {m['to'] for m in seeded},
            {'person:bill-bartee', 'person:phoebe-pincus', 'person:ben-simai',
             'person:emma-grife', 'person:alex-delbridge', 'person:andrew-lai',
             'person:carlos-eduardo-espinal', 'person:creel-price',
             'person:elaine-stead', 'person:elicia-mcdonald',
             'person:jackie-vullinghs', 'person:james-cameron',
             'person:jeremy-colless', 'person:niki-scevak',
             'person:paul-bassat', 'person:paul-naphtali',
             'person:reshma-sohoni', 'person:rick-baker',
             'person:craig-blair', 'person:john-mccartney',
             'person:matt-clunies-ross'})
        self.assertTrue(all(m['basis'] == 'linkedin-url' for m in seeded))
        # Replay entries must be backed by explicit approvals, not a fixed
        # count that changes after every reviewed batch. Exact builder/byte
        # parity is independently enforced by RegistryDriftTests; replay
        # behaviour for approved, rejected, and pending entries is tested
        # against a controlled queue below.
        replayed = [m for m in registry['merges']
                    if m['decided_by'] != 'seed:reviewed-data']
        queue = json.loads((ROOT / 'data' / 'review-queue.json').read_text())
        approved_subjects = {entry['subject'] for entry in queue['entries']
                             if entry['kind'] == 'merge'
                             and entry['status'] == 'approved'}
        sources = [merge['from'] for merge in replayed]
        self.assertEqual(len(sources), len(set(sources)))
        self.assertEqual(set(sources) - approved_subjects, set())
        self.assertIn(('startup:totex', 'startup:totex-energy'),
                      {(m['from'], m['to']) for m in replayed})
        self.assertIn(('startup:amber', 'startup:amber-electric'),
                      {(m['from'], m['to']) for m in replayed})
        pairs = {(m['from'], m['to']) for m in replayed}
        self.assertIn(('partner:tenity-singapore-pte-ltd', 'partner:tenity'), pairs)
        self.assertIn(('startup:arinex', 'startup:arinex-live'), pairs)
        self.assertTrue({
            ('startup:dgraph', 'startup:dgraph-labs'),
            ('startup:eesel', 'startup:eesel-ai'),
            ('startup:farcaster', 'startup:farcaster-merkle-manufactory'),
            ('startup:fiverr-ipo', 'startup:fiverr'),
            ('startup:forage', 'startup:forage-formerly-insidesherpa'),
        } <= pairs)
        self.assertTrue({'startup:earth-ai', 'startup:kradle',
                         'startup:tutor-intelligence'}.isdisjoint(
                             source for source, _ in pairs))
        # Exact regression for the second 8 December batch: approved
        # alternates route to their canonicals; rejected names stay separate.
        self.assertTrue({
            ('startup:fable', 'startup:fable-food'),
            ('startup:fetch', 'startup:fetch-pet-insurance'),
            ('startup:fomo', 'startup:fomo-fomo-family'),
            ('startup:foremark', 'startup:foremark-legal'),
            ('startup:forte', 'startup:forte-global'),
            ('startup:forus', 'startup:forus-formerly-tandem'),
            ('startup:generalist', 'startup:generalist-ai'),
            ('startup:ghost', 'startup:ghost-inventory-marketplace'),
        } <= pairs)
        self.assertTrue({'startup:forward', 'startup:source', 'startup:ne-tech',
                         'startup:develpr', 'startup:catalym'}.isdisjoint(sources))
        self.assertNotIn('startup:circular', {m['from'] for m in replayed})
        self.assertNotIn('startup:secure-code-warrior',
                         {m['from'] for m in replayed})
        self.assertIn('partner:airtree-ventures',
                      entities['partner:airtree']['merged_from'])
        self.assertEqual(
            entities['partner:airtree-ventures']['merged_into'],
            'partner:airtree')
        self.assertIn('partner:blackbird',
                      entities['partner:blackbird-ventures']['merged_from'])
        for rejected_from in ('partner:monk-s-hill-ventures',
                              'partner:boost-cp', 'startup:morse'):
            self.assertNotIn(rejected_from,
                             {m['from'] for m in registry['merges']})
        for rejected_from in ('partner:draper-vc',):
            self.assertNotIn(rejected_from,
                             {m['from'] for m in registry['merges']})
        # The nine 25 Nov 2026 approvals replay as merges.
        for approved_from in ('partner:amity-vc',
                              'partner:amity-innovation-incubator',
                              'partner:galvanize'):
            self.assertIn(approved_from,
                          {m['from'] for m in registry['merges']})
        # Partner leads with no reviewed website are name-only.
        reviewed = json.loads((ROOT / 'data' / 'partners-reviewed.json').read_text())
        leads = json.loads((ROOT / 'data' / 'partner-leads.json').read_text())
        unreviewed = [name for name in leads if name not in reviewed]
        self.assertTrue(unreviewed)
        for name in unreviewed:
            self.assertEqual(entities[f'partner:{er.slug(name)}']['identity_basis'],
                             'name-only')

    def test_seed_writes_to_tempfile_not_the_repo(self):
        with tempfile.TemporaryDirectory() as temp:
            registry = er.build_registry()
            target = Path(temp) / 'identity.json'
            target.write_text(json.dumps(registry), encoding='utf-8')
            reloaded = json.loads(target.read_text(encoding='utf-8'))
            self.assertEqual(reloaded['entities']['startup:canva']['identity_key'],
                             'canva.com')

    def test_seeded_registry_file_loads_and_matches_builder(self):
        stored = er.load_registry()
        self.assertEqual(stored['version'], 1)
        built = er.build_registry(
            generated_at=stored['generated_at'],
            source_revision=stored['source_revision'])
        self.assertEqual(stored, built)


class FocusedRegistryRebuildTests(unittest.TestCase):
    def test_pinned_rebuild_uses_builder_and_matches_real_founder_backfill(self):
        # Existing public record from #1577 is the positive control. Removing
        # its source identifier reproduces the exact name-only registry row.
        original = er.load_registry()
        person_id = 'person:joshua-reeves'
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / 'data'
            data.mkdir()
            for file in (ROOT / 'data').iterdir():
                if file.name not in {'identity.json', 'startup-research.json'}:
                    (data / file.name).symlink_to(file)
            research = json.loads((ROOT / 'data' / 'startup-research.json').read_text())
            gusto, = [x for x in research['startups'] if x['name'] == 'Gusto']
            founder, = [x for x in gusto['founders'] if x['name'] == 'Joshua Reeves']
            del founder['linkedin']
            del founder['socials']
            (data / 'startup-research.json').write_text(json.dumps(research))
            target = data / 'identity.json'
            target.write_text(json.dumps(original))
            with patch.object(er, 'ROOT', root):
                er.main(['--preserve-build-metadata'])
                rebuilt = er.load_registry()
            self.assertEqual(rebuilt['entities'][person_id]['identity_basis'], 'name-only')
            self.assertEqual(rebuilt['generated_at'], original['generated_at'])
            self.assertEqual(rebuilt['source_revision'], original['source_revision'])
            self.assertEqual(rebuilt['entities'].keys(), original['entities'].keys())
            self.assertEqual([key for key in original['entities']
                              if rebuilt['entities'][key] != original['entities'][key]],
                             [person_id])
            self.assertEqual(rebuilt['merges'], original['merges'])

    def test_pinned_rebuild_requires_existing_metadata_and_cannot_unmerge(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(er, 'ROOT', Path(temp)):
            for args in (['--preserve-build-metadata'],
                         ['--preserve-build-metadata', 'unmerge',
                          'person:a', 'person:b', '--by', 'tester']):
                with self.assertRaises(SystemExit) as error:
                    er.main(args)
                self.assertEqual(error.exception.code, 2)
            self.assertFalse((Path(temp) / 'data').exists())


class RegistryDriftTests(unittest.TestCase):
    """Issue #516: the committed registry must match its builder.

    data/identity.json is a build output of the reviewed data plus the
    APPROVED review-queue merge decisions, but the admin panel / admin
    MCP write-backs commit data/review-queue.json alone. On 25 Nov 2026
    nine approved partner merges landed that way and the stale registry
    only surfaced later as red tests on main. These tests fail fast in
    the normal suite (and the data/queue CI lanes) instead.
    """

    REGENERATE = ('regenerate it with '
                  '`python3 scripts/entity_resolution.py` and commit '
                  'the result together with the queue change')

    @staticmethod
    def _canonical(registry):
        # Byte-for-byte the form scripts/entity_resolution.py writes.
        return json.dumps(registry, ensure_ascii=False, indent=2) + '\n'

    def _built(self, stored):
        # generated_at / source_revision are the only volatile fields;
        # pin them from the committed file so everything else — every
        # entity, alias and merge — must match exactly.
        return er.build_registry(generated_at=stored['generated_at'],
                                 source_revision=stored['source_revision'])

    def test_committed_registry_matches_builder_output(self):
        stored = er.load_registry()
        built = self._built(stored)
        if stored != built:
            stored_entities = stored.get('entities', {})
            built_entities = built.get('entities', {})
            differing = sorted(
                entity_id for entity_id
                in set(stored_entities) | set(built_entities)
                if stored_entities.get(entity_id)
                != built_entities.get(entity_id))
            stored_merges = {(m['from'], m['to'])
                             for m in stored.get('merges', [])}
            built_merges = {(m['from'], m['to'])
                            for m in built.get('merges', [])}
            self.fail(
                'data/identity.json has drifted from build_registry(): '
                f'entities differing: {differing or "none"}; '
                'merges only in the committed file: '
                f'{sorted(stored_merges - built_merges) or "none"}; '
                'merges only in a fresh build: '
                f'{sorted(built_merges - stored_merges) or "none"}. '
                f'If a review-queue decision changed the inputs, '
                f'{self.REGENERATE}.')
        raw = (ROOT / 'data' / 'identity.json').read_text(encoding='utf-8')
        self.assertEqual(
            raw, self._canonical(built),
            'data/identity.json parses to the built registry but is not '
            'serialised the way the builder writes it (entity/merge '
            f'order or formatting); {self.REGENERATE}.')

    def test_drift_check_detects_a_decision_that_skipped_regeneration(self):
        # Negative control: remove one recorded merge from a copy of
        # the built registry — exactly what a queue decision that was
        # never regenerated looks like — and the comparison above must
        # see the two registries diverge, or it has no teeth.
        stored = er.load_registry()
        tampered = copy.deepcopy(self._built(stored))
        victim = tampered['merges'][0]
        winner = tampered['entities'][victim['to']]
        winner['merged_from'].remove(victim['from'])
        del tampered['entities'][victim['from']]['merged_into']
        tampered['merges'] = tampered['merges'][1:]
        self.assertNotEqual(stored, tampered)
        self.assertNotEqual(self._canonical(stored),
                            self._canonical(tampered))


class ReplayTests(unittest.TestCase):
    """Approved queue merges replay; rejected/pending change nothing."""

    def _queue_file(self, temp, entries):
        path = Path(temp) / 'review-queue.json'
        path.write_text(json.dumps({'version': 1, 'entries': entries}),
                        encoding='utf-8')
        return path

    def _entry(self, subject, target, status, **overrides):
        entry = {'id': f'merge:{subject}', 'kind': 'merge',
                 'subject': subject, 'subject_key': subject.split(':', 1)[1],
                 'candidates': [{'id': target, 'score': 0.89,
                                 'basis': 'name-similarity'}],
                 'evidence': [], 'confidence': 0.89,
                 'created_at': '2026-11-23T08:00:00Z', 'run': '44',
                 'status': status, 'decided_by': 'tester',
                 'decided_at': '2026-11-23T09:00:00Z',
                 'decision_note': None, 'evidence_fingerprint': 'x'}
        entry.update(overrides)
        return entry

    def test_replay_applies_only_approved_merges(self):
        with tempfile.TemporaryDirectory() as temp:
            queue_path = self._queue_file(temp, [
                self._entry('partner:canva-capital', 'partner:airtree',
                            'approved'),
                self._entry('partner:rejected-co', 'partner:airtree',
                            'rejected'),
                self._entry('partner:pending-co', 'partner:airtree',
                            'pending'),
                self._entry('startup:canva', 'partner:airtree', 'approved',
                            kind='fact'),
            ])
            registry = tiny_registry()
            er.replay_queue_decisions(registry, temp, queue_path=queue_path)
            # The approved subject was not seeded: replay adds it as a
            # minimal entry, then merges it, exactly as decide() does.
            loser = registry['entities']['partner:canva-capital']
            self.assertEqual(loser['merged_into'], 'partner:airtree')
            self.assertEqual(loser['name'], 'Canva Capital')
            self.assertEqual(
                registry['entities']['partner:airtree']['merged_from'],
                ['partner:canva-capital'])
            self.assertEqual(registry['merges'], [{
                'from': 'partner:canva-capital', 'to': 'partner:airtree',
                'basis': 'name-similarity', 'decided_by': 'tester',
                'decided_at': '2026-11-23T09:00:00Z',
                'aliases_added': ['Canva Capital']}])
            self.assertNotIn('partner:rejected-co', registry['entities'])
            self.assertNotIn('partner:pending-co', registry['entities'])

    def test_replay_is_deterministic_and_idempotent(self):
        with tempfile.TemporaryDirectory() as temp:
            queue_path = self._queue_file(temp, [
                self._entry('partner:canva-capital', 'partner:airtree',
                            'approved')])
            first = er.replay_queue_decisions(
                tiny_registry(), temp, queue_path=queue_path)
            second = er.replay_queue_decisions(
                tiny_registry(), temp, queue_path=queue_path)
            self.assertEqual(first, second)
            # Replaying over an already-replayed registry is a no-op.
            again = er.replay_queue_decisions(
                first, temp, queue_path=queue_path)
            self.assertEqual(first, again)

    def test_replay_without_queue_file_is_a_no_op(self):
        with tempfile.TemporaryDirectory() as temp:
            registry = tiny_registry()
            er.replay_queue_decisions(registry, temp)
            self.assertEqual(registry, tiny_registry())


def edge_registry():
    """Registry for the #88 edge cases: shared hosts, programmes, parents."""
    def ent(name, kind, key, basis='website-host'):
        return {'name': name, 'kind': kind, 'aliases': [],
                'identity_key': key, 'identity_basis': basis,
                'merged_from': [], 'updated_at': '2026-11-23T00:00:00Z'}
    return {'version': 1, 'generated_at': '2026-11-23T00:00:00Z',
            'source_revision': 'test', 'entities': {
                'startup:acme-labs': ent('Acme Labs', 'startup', 'acme.com'),
                'startup:example-co': ent('Example Co', 'startup',
                                          'example.com'),
                'startup:talentsheet': ent('Talentsheet', 'startup',
                                           'talentsheet.com'),
                'partner:acme': ent('Acme', 'partner', 'acme.com'),
                'person:jane-example': ent(
                    'Jane Example', 'person',
                    'linkedin.com/in/jane-example', 'linkedin-url'),
            }, 'merges': []}


class SharedKeyEdgeCaseTests(unittest.TestCase):
    """#88 (REVIEW-02) named edge cases: domain changes,
    parent/subsidiary, and programme-vs-firm.

    A shared identity key is evidence, not identity: distinct
    entities share hosts (subsidiaries, programmes), and one entity
    can change its domain or name. Only a shared key AND an
    equivalent name may auto-merge; everything else is review-band
    at most.
    """

    # -- domain changes ------------------------------------------------

    def test_domain_change_same_name_new_domain_is_review_only(self):
        # The company moved domains: same name, different host. The
        # matcher must propose the pair for review, never auto-merge
        # on the name alone.
        candidates = er.match_candidates(
            'Example Co', 'https://example-co.io', 'startup',
            edge_registry())
        self.assertEqual([c['id'] for c in candidates],
                         ['startup:example-co'])
        self.assertEqual(candidates[0]['basis'], 'name-similarity')
        self.assertLessEqual(candidates[0]['score'],
                             er.NAME_ONLY_SCORE_CAP)
        self.assertFalse(candidates[0]['auto_merge'])

    def test_subdomain_of_same_registrable_domain_is_review_only(self):
        # blog.example.com vs example.com: the host bonus nudges the
        # pair into the review band; it is not a shared identity key.
        candidates = er.match_candidates(
            'Example Co', 'https://blog.example.com', 'startup',
            edge_registry())
        self.assertEqual([c['id'] for c in candidates],
                         ['startup:example-co'])
        self.assertLess(candidates[0]['score'], er.AUTO_MERGE_THRESHOLD)
        self.assertFalse(candidates[0]['auto_merge'])

    def test_rebrand_changing_name_and_domain_produces_no_candidate(self):
        # Known limitation, pinned: a rebrand that changes BOTH the
        # name and the domain (Talentsheet -> Draper) is invisible to
        # the matcher. Rebrands are caught by human review of the
        # source evidence, never by guessing at name similarity.
        self.assertEqual(
            er.match_candidates('Draper', 'https://draper.com',
                                'startup', edge_registry()),
            [])

    # -- parent / subsidiary -------------------------------------------

    def test_subsidiary_sharing_parent_host_does_not_auto_merge(self):
        # Acme Health is a distinct subsidiary whose site lives on
        # the parent's host. Same host, different name: a review
        # proposal at the mismatch score, never an auto-merge.
        candidates = er.match_candidates(
            'Acme Health', 'https://acme.com', 'startup', edge_registry())
        self.assertEqual([c['id'] for c in candidates],
                         ['startup:acme-labs'])
        self.assertEqual(candidates[0]['score'],
                         er.SHARED_KEY_NAME_MISMATCH_SCORE)
        self.assertEqual(candidates[0]['basis'],
                         'shared-key-name-mismatch')
        self.assertFalse(candidates[0]['auto_merge'])

    def test_subsidiary_on_parent_subdomain_is_review_only(self):
        candidates = er.match_candidates(
            'Acme Labs', 'https://labs.acme.com', 'startup',
            edge_registry())
        self.assertEqual([c['id'] for c in candidates],
                         ['startup:acme-labs'])
        self.assertFalse(candidates[0]['auto_merge'])

    def test_distinct_subsidiaries_on_distinct_domains_do_not_match(self):
        # Sibling subsidiaries with similar names but their own
        # domains score below the review band: no proposal at all.
        self.assertEqual(
            er.match_candidates('Acme Health', 'https://acmehealth.com',
                                'startup', edge_registry()),
            [])

    # -- programme vs firm ----------------------------------------------

    def test_programme_on_firm_host_does_not_auto_merge_into_firm(self):
        # "Acme Accelerator" is Acme's programme, served from the
        # firm's own host. Name containment (the programme is named
        # after the firm) plus a shared host must not merge a
        # programme into its operator.
        candidates = er.match_candidates(
            'Acme Accelerator', 'https://acme.com/accelerator',
            'partner', edge_registry())
        self.assertEqual([c['id'] for c in candidates], ['partner:acme'])
        self.assertEqual(candidates[0]['basis'],
                         'shared-key-name-mismatch')
        self.assertFalse(candidates[0]['auto_merge'])

    def test_programme_and_firm_of_different_kinds_do_not_match(self):
        # Kind scoping: the firm as a provider never matches the
        # partner record, whatever the name and host.
        self.assertEqual(
            er.match_candidates('Acme', 'https://acme.com', 'provider',
                                edge_registry()),
            [])

    # -- the guard must not break true duplicates ------------------------

    def test_exact_name_and_host_still_auto_merges(self):
        candidates = er.match_candidates(
            'Acme', 'https://www.acme.com/', 'partner', edge_registry())
        self.assertEqual(candidates[0]['id'], 'partner:acme')
        self.assertEqual(candidates[0]['score'], 1.0)
        self.assertTrue(candidates[0]['auto_merge'])

    def test_legal_suffix_difference_still_auto_merges(self):
        # "Example Co" vs "Example Co Pty Ltd" on the same host is
        # one entity with a fuller legal name, not two entities.
        registry = edge_registry()
        registry['entities']['startup:example-co']['name'] = 'Example Co'
        candidates = er.match_candidates(
            'Example Co Pty Ltd', 'https://example.com', 'startup',
            registry)
        self.assertEqual(candidates[0]['id'], 'startup:example-co')
        self.assertEqual(candidates[0]['score'], 1.0)
        self.assertTrue(candidates[0]['auto_merge'])

    def test_person_name_change_on_same_linkedin_is_review_only(self):
        # Same LinkedIn, changed name (marriage, rebrand of self):
        # strong evidence, but a human confirms it is the same
        # person before the records merge.
        candidates = er.match_candidates(
            'Jane Married', 'https://linkedin.com/in/jane-example',
            'person', edge_registry())
        self.assertEqual([c['id'] for c in candidates],
                         ['person:jane-example'])
        self.assertEqual(candidates[0]['basis'],
                         'shared-key-name-mismatch')
        self.assertFalse(candidates[0]['auto_merge'])

    def test_person_initial_variant_on_same_linkedin_still_auto_merges(self):
        # The #366 allowance: "J Example" is the same person as
        # "Jane Example" when the LinkedIn key is shared — an
        # initial-for-name spelling variant, not a name change.
        candidates = er.match_candidates(
            'J Example', 'https://linkedin.com/in/jane-example',
            'person', edge_registry())
        self.assertEqual(candidates[0]['id'], 'person:jane-example')
        self.assertEqual(candidates[0]['score'], 1.0)
        self.assertTrue(candidates[0]['auto_merge'])

    # -- the downgrade must survive the review auto-gate -----------------

    def test_mismatch_candidate_cannot_pass_merge_auto_gate(self):
        # Defence in depth: even if a mismatch proposal reaches the
        # review queue, the auto-gate (merge >= 0.88 AND an
        # identity-key basis marker) must not decide it.
        gating = load('atlas_review_gating', 'scripts/review_gating.py')
        config = json.loads(
            (ROOT / 'data' / 'review-gating.json').read_text())
        candidate = er.match_candidates(
            'Acme Health', 'https://acme.com', 'startup',
            edge_registry())[0]
        entry = {'kind': 'merge', 'status': 'pending',
                 'confidence': candidate['score'],
                 'candidates': [candidate]}
        self.assertIsNone(gating.check_entry(entry, config))

    def test_queue_fallback_matcher_agrees_on_shared_key_cases(self):
        # scripts/build-review-queue.py carries a fallback matcher
        # for when entity_resolution cannot be imported; it must
        # reach the same decisions on the shared-key cases.
        brq = load('atlas_build_review_queue_fb',
                   'scripts/build-review-queue.py')
        mismatch = brq.local_match_candidates(
            'Acme Health', 'acme.com', 'startup', edge_registry())
        self.assertEqual([c['id'] for c in mismatch],
                         ['startup:acme-labs'])
        self.assertEqual(mismatch[0]['basis'],
                         'shared-key-name-mismatch')
        self.assertFalse(mismatch[0]['auto_merge'])
        exact = brq.local_match_candidates(
            'Acme Labs', 'acme.com', 'startup', edge_registry())
        self.assertEqual(exact[0]['score'], 1.0)
        self.assertTrue(exact[0]['auto_merge'])


class RecordedLinkedinFieldTests(unittest.TestCase):
    """The explicit ``linkedin`` field on person rows (#366, slice 1).

    The registry builder reads a person's LinkedIn URL from the row's
    recorded ``linkedin`` field first, then ``socials``, then a
    LinkedIn ``profile_url`` (legacy). No current reviewed row carries
    the field, so these run against a minimal fixture data directory;
    the seeded-registry tests above prove real data is unchanged.
    """

    GENERATED_AT = '2026-11-25T00:00:00Z'

    def _build(self, temp, profiles=None, research=None):
        data = Path(temp)
        (data / 'partner-leads.json').write_text('[]', encoding='utf-8')
        (data / 'partners-reviewed.json').write_text('{}', encoding='utf-8')
        (data / 'partner-profiles.json').write_text(
            json.dumps(profiles or {}), encoding='utf-8')
        (data / 'startup-research.json').write_text(
            json.dumps(research or {'startups': []}), encoding='utf-8')
        return er.build_registry(data_dir=data, source_revision='test',
                                 generated_at=self.GENERATED_AT)

    def test_founder_linkedin_field_is_the_identity_key(self):
        with tempfile.TemporaryDirectory() as temp:
            registry = self._build(temp, research={'startups': [{
                'name': 'Example Co', 'website': 'https://example.com',
                'founders': [{'name': 'Jane Example',
                              'source': 'https://example.com/team',
                              'linkedin':
                                  'https://au.linkedin.com/in/Jane-Example/'
                                  '?trk=public'}]}]})
            person = registry['entities']['person:jane-example']
            self.assertEqual(person['identity_key'],
                             'linkedin.com/in/jane-example')
            self.assertEqual(person['identity_basis'], 'linkedin-url')

    def test_linkedin_field_wins_over_socials(self):
        with tempfile.TemporaryDirectory() as temp:
            registry = self._build(temp, research={'startups': [{
                'name': 'Example Co', 'website': 'https://example.com',
                'founders': [{'name': 'Jane Example',
                              'source': 'https://example.com/team',
                              'linkedin':
                                  'https://www.linkedin.com/in/jane-field',
                              'socials': [{'label': 'LinkedIn',
                                           'url': 'https://www.linkedin.com'
                                                  '/in/jane-social'}]}]}]})
            person = registry['entities']['person:jane-example']
            self.assertEqual(person['identity_key'],
                             'linkedin.com/in/jane-field')

    def test_invalid_linkedin_field_falls_through_to_profile_url(self):
        # A present-but-invalid field (a company page, not a profile)
        # never masks a valid later source.
        with tempfile.TemporaryDirectory() as temp:
            registry = self._build(temp, research={'startups': [{
                'name': 'Example Co', 'website': 'https://example.com',
                'founders': [{'name': 'Jane Example',
                              'source': 'https://example.com/team',
                              'linkedin':
                                  'https://www.linkedin.com/company/example',
                              'profile_url':
                                  'https://www.linkedin.com/in/jane-example'}]}]})
            person = registry['entities']['person:jane-example']
            self.assertEqual(person['identity_key'],
                             'linkedin.com/in/jane-example')
            self.assertEqual(person['identity_basis'], 'linkedin-url')

    def test_founder_profile_url_fallback_is_kept(self):
        # Legacy rows keyed only by a LinkedIn profile_url (Michael
        # De Nil et al. on main) keep their key.
        with tempfile.TemporaryDirectory() as temp:
            registry = self._build(temp, research={'startups': [{
                'name': 'Example Co', 'website': 'https://example.com',
                'founders': [{'name': 'Jane Example',
                              'source': 'https://example.com/team',
                              'profile_url':
                                  'https://www.linkedin.com/in/jane-example'}]}]})
            person = registry['entities']['person:jane-example']
            self.assertEqual(person['identity_key'],
                             'linkedin.com/in/jane-example')

    def test_profile_person_linkedin_field_merges_scoped_entry(self):
        # Same governed path as the socials-carried people on main:
        # the scoped entry is kept and merged into the canonical
        # person on the shared LinkedIn key.
        with tempfile.TemporaryDirectory() as temp:
            registry = self._build(temp, profiles={'Example Capital': {
                'people': [{'name': 'Jane Example', 'role': 'Partner',
                            'source': 'https://example.vc/team',
                            'linkedin':
                                'https://www.linkedin.com/in/jane-example'}],
                'companies': [], 'sponsors': []}})
            canonical = registry['entities']['person:jane-example']
            self.assertEqual(canonical['identity_key'],
                             'linkedin.com/in/jane-example')
            self.assertEqual(canonical['merged_from'],
                             ['person:jane-example--example-capital'])
            scoped = registry['entities'][
                'person:jane-example--example-capital']
            self.assertEqual(scoped['merged_into'], 'person:jane-example')
            self.assertEqual(scoped['identity_key'],
                             'linkedin.com/in/jane-example')
            self.assertEqual(registry['merges'], [{
                'from': 'person:jane-example--example-capital',
                'to': 'person:jane-example', 'basis': 'linkedin-url',
                'decided_by': 'seed:reviewed-data',
                'decided_at': self.GENERATED_AT}])

    def test_profile_person_without_valid_linkedin_stays_scoped(self):
        with tempfile.TemporaryDirectory() as temp:
            registry = self._build(temp, profiles={'Example Capital': {
                'people': [{'name': 'Jane Example', 'role': 'Partner',
                            'source': 'https://example.vc/team',
                            'linkedin': 'https://example.vc/jane'}],
                'companies': [], 'sponsors': []}})
            self.assertNotIn('person:jane-example', registry['entities'])
            scoped = registry['entities'][
                'person:jane-example--example-capital']
            self.assertIsNone(scoped['identity_key'])
            self.assertEqual(scoped['identity_basis'], 'name-only')
            self.assertEqual(registry['merges'], [])


if __name__ == '__main__':
    unittest.main()
