import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import shutil
import tempfile
import types
import unittest

ROOT=Path(__file__).resolve().parents[1]
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,ROOT/path)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod
graph=load('atlas_graph','scripts/make-graph.py')
crawl=load('atlas_crawl_news','scripts/crawl.py')
database=load('atlas_graph_db','scripts/build-graph-db.py')
identity=load('atlas_identity','scripts/entity_resolution.py')

backfill=load('atlas_structured_backfill','scripts/backfill_structured_fields.py')

class HeadquartersBackfillTests(unittest.TestCase):
    def test_hq_parse_does_not_mistake_reviewed_regions_for_cities(self):
        cases = {
            'San Francisco, California, United States': ('San Francisco', 'United States'),
            'Cupertino, California, US': ('Cupertino', 'United States'),
            'Sydney, New South Wales, Australia': ('Sydney', 'Australia'),
            'Toronto, Ontario, Canada': ('Toronto', 'Canada'),
            'Lyon, Auvergne-Rhône-Alpes, France': ('Lyon', 'France'),
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                self.assertEqual(backfill.parse_hq(source), expected)

    def test_hq_parse_withholds_unrecognized_or_conflicting_regions(self):
        for source in (
                'Springfield, Some Region, United States',
                'San Francisco, Ontario, United States',
                'California, United States',
                'Lyon, Auvergne-Rhône-Alpes, France (reported in 2024)',
                'San Francisco, California, United States and Sydney, Australia'):
            with self.subTest(source=source):
                self.assertIsNone(backfill.parse_hq(source))

    def test_hq_parse_retains_simple_pair_and_existing_prose(self):
        self.assertEqual(backfill.parse_hq('Sydney, Australia'), ('Sydney', 'Australia'))
        self.assertEqual(backfill.parse_hq(
            'Q-CTRL announced Sydney, Australia, as the location of its global headquarters in June 2023.'),
            ('Sydney', 'Australia'))


class GraphTests(unittest.TestCase):
    def test_missing_founding_year_stays_absent_in_graph_and_sqlite(self):
        for portfolio in (False, True):
            for year in (None, 2018):
                with self.subTest(portfolio=portfolio, year=year):
                    startup={'name':'Example','source':'https://example.com/'}
                    if year is not None: startup['founded_year']=year
                    profiles={'Investor':{'companies':[{'name':'Example','source':'https://example.org/portfolio'}]}} if portfolio else {}
                    result=graph.build_graph(profiles,[],{}, {'opportunities':[]},{'startups':[startup]})
                    entity=next(item for item in result['entities'] if item['id']=='startup:example')
                    if year is None: self.assertNotIn('founded_year',entity)
                    else: self.assertEqual(entity['founded_year'],year)
                    with tempfile.TemporaryDirectory() as temp:
                        source=Path(temp)/'graph.json'; target=Path(temp)/'graph.sqlite'
                        source.write_text(json.dumps(result),encoding='utf-8')
                        database.build(source,target)
                        with sqlite3.connect(target) as db:
                            stored=json.loads(db.execute('select data from entities where id=?',('startup:example',)).fetchone()[0])
                        self.assertEqual(stored,entity)

    def test_founder_social_references_survive_source_to_graph_projection(self):
        socials=[{'label':'LinkedIn','url':'https://www.linkedin.com/in/example-founder',
                  'source':'https://example.com/team','reviewed_at':'2026-01-01'}]
        research={'startups':[{'name':'Example','source':'https://example.com/about',
                              'founders':[{'name':'Example Founder','source':'https://example.com/team',
                                           'socials':socials}]}]}
        result=graph.build_graph({},[],{},{'opportunities':[]},research)
        founder=next(entity for entity in result['entities'] if entity['id']=='person:example-founder')
        self.assertEqual(founder['socials'],socials)
        self.assertEqual(result['edges'][0]['source'],'https://example.com/team')
        self.assertEqual(result['edges'][0]['to'],'startup:example')

    def test_founder_blurb_survives_source_to_graph_projection(self):
        blurb={'text':'Co-founder of Example. Previously a site engineer.',
               'sources':['https://example.com/team','https://example.org/profile'],
               'verified_at':'2026-01-01'}
        research={'startups':[{'name':'Example','source':'https://example.com/about',
                              'founders':[{'name':'Example Founder','source':'https://example.com/team',
                                           'blurb':blurb},
                                          {'name':'Other Founder','source':'https://example.com/team'}]}]}
        result=graph.build_graph({},[],{},{'opportunities':[]},research)
        founder=next(entity for entity in result['entities'] if entity['id']=='person:example-founder')
        self.assertEqual(founder['blurb'],blurb)
        other=next(entity for entity in result['entities'] if entity['id']=='person:other-founder')
        self.assertNotIn('blurb',other)

    def test_cofounder_edges_join_founders_of_the_same_startup(self):
        research={'reviewed':'2026-01-15','startups':[{'name':'Example','source':'https://example.com/about',
            'founders':[
                {'name':'Zoe Founder','source':'https://example.com/team','reviewed_at':'2026-01-02'},
                {'name':'Amy Founder','source':'https://example.com/team','reviewed_at':'2026-01-05'},
                {'name':'Max Founder','source':'https://example.org/press'}]}]}
        result=graph.build_graph({},[],{},{'opportunities':[]},research)
        pairs=[edge for edge in result['edges'] if edge['kind']=='co_founder']
        self.assertEqual(len(pairs),3)
        for edge in pairs:
            self.assertLess(edge['from'],edge['to'])
            self.assertEqual(edge['startup_id'],'startup:example')
            self.assertEqual(edge['description'],'Co-founder of Example')
            self.assertEqual(edge['confidence_basis']['inferred'],False)
            self.assertGreaterEqual(edge['confidence'],0.5)
        shared=next(edge for edge in pairs if {edge['from'],edge['to']}=={'person:amy-founder','person:zoe-founder'})
        self.assertEqual(shared['source'],'https://example.com/team')
        self.assertEqual(shared['last_verified'],'2026-01-05')
        mixed=next(edge for edge in pairs if {edge['from'],edge['to']}=={'person:amy-founder','person:max-founder'})
        self.assertEqual(mixed['source'],'https://example.com/about')
    def test_cofounder_edges_need_two_distinct_founders(self):
        single={'startups':[{'name':'Solo','source':'https://example.com/about',
            'founders':[{'name':'Only Founder','source':'https://example.com/team'}]}]}
        result=graph.build_graph({},[],{},{'opportunities':[]},single)
        self.assertEqual([edge for edge in result['edges'] if edge['kind']=='co_founder'],[])
        duplicated={'startups':[{'name':'Echo','source':'https://example.com/about',
            'founders':[{'name':'Same Person','source':'https://example.com/team'},
                        {'name':'Same Person','source':'https://example.com/team'}]}]}
        result=graph.build_graph({},[],{},{'opportunities':[]},duplicated)
        self.assertEqual([edge for edge in result['edges'] if edge['kind']=='co_founder'],[])
    def test_cofounder_edges_are_scoped_per_startup(self):
        founders=[{'name':'Amy Founder','source':'https://example.com/team'},
                  {'name':'Zoe Founder','source':'https://example.com/team'}]
        research={'startups':[
            {'name':'First','source':'https://example.com/about','founders':founders},
            {'name':'Second','source':'https://example.com/about','founders':founders}]}
        result=graph.build_graph({},[],{},{'opportunities':[]},research)
        pairs=[edge for edge in result['edges'] if edge['kind']=='co_founder']
        self.assertEqual(sorted(edge['startup_id'] for edge in pairs),['startup:first','startup:second'])
    def test_registry_merged_founder_names_build_one_person_node(self):
        registry={'merges':[{'from':'person:william-frist','to':'person:bill-frist'}],
                  'entities':{'person:bill-frist':{'name':'Bill Frist','kind':'person',
                              'aliases':['William Frist'],'merged_from':['person:william-frist']}}}
        research={'startups':[{'name':'Example','source':'https://example.com/about',
            'founders':[{'name':'William Frist','source':'https://example.com/team'},
                        {'name':'Bill Frist','source':'https://example.com/team'}]}]}
        result=graph.build_graph({},[],{},{'opportunities':[]},research,identity=registry)
        people=[entity for entity in result['entities'] if entity['kind']=='person']
        self.assertEqual(len(people),1)
        self.assertEqual(people[0]['id'],'person:bill-frist')
        self.assertIn('William Frist',people[0]['aliases'])
    def test_unregistered_same_slug_founder_names_still_raise(self):
        research={'startups':[{'name':'Example','source':'https://example.com/about',
            'founders':[{'name':'Ann-Marie Lee','source':'https://example.com/team'},
                        {'name':'Ann Marie Lee','source':'https://example.com/team'}]}]}
        with self.assertRaises(ValueError):
            graph.build_graph({},[],{},{'opportunities':[]},research)
    def test_relationship_validity_declared_bounds_become_historical(self):
        research={'startups':[{'name':'Example','source':'https://example.com/about',
            'relationships':[{'target_id':'partner:acme','kind':'supports',
                              'description':'Cohort member','source':'https://example.org/cohort',
                              'valid_from':'2025-01-01','valid_to':'2025-12-31'}]}]}
        result=graph.build_graph({},['Acme'],{},{'opportunities':[]},research,today='2026-06-01')
        edge=next(edge for edge in result['edges'] if edge['kind']=='supports')
        self.assertEqual(edge['validity'],{'valid_from':'2025-01-01','valid_to':'2025-12-31',
                                           'status':'historical','superseded_by':None})
    def test_relationship_validity_open_ended_declaration_is_current(self):
        research={'startups':[{'name':'Example','source':'https://example.com/about',
            'relationships':[{'target_id':'partner:acme','kind':'supports',
                              'description':'Cohort member','source':'https://example.org/cohort',
                              'valid_from':'2026-01-01'}]}]}
        result=graph.build_graph({},['Acme'],{},{'opportunities':[]},research,today='2026-06-01')
        edge=next(edge for edge in result['edges'] if edge['kind']=='supports')
        self.assertEqual(edge['validity']['status'],'current')
        self.assertEqual(edge['validity']['valid_from'],'2026-01-01')
        self.assertIsNone(edge['validity']['valid_to'])
    def test_relationship_validity_explicit_status_wins_over_derivation(self):
        research={'startups':[{'name':'Example','source':'https://example.com/about',
            'relationships':[{'target_id':'partner:acme','kind':'supports',
                              'description':'Cohort member','source':'https://example.org/cohort',
                              'valid_from':'2025-01-01','valid_to':'2025-12-31',
                              'status':'disputed'}]}]}
        result=graph.build_graph({},['Acme'],{},{'opportunities':[]},research,today='2026-06-01')
        edge=next(edge for edge in result['edges'] if edge['kind']=='supports')
        self.assertEqual(edge['validity']['status'],'disputed')
    def test_undeclared_edges_carry_explicit_unknown_validity(self):
        research={'startups':[{'name':'Example','source':'https://example.com/about',
            'founders':[{'name':'Example Founder','source':'https://example.com/team'}]}]}
        result=graph.build_graph({},[],{},{'opportunities':[]},research,today='2026-06-01')
        self.assertTrue(result['edges'])
        for edge in result['edges']:
            self.assertEqual(edge['validity'],{'valid_from':None,'valid_to':None,
                                               'status':'unknown','superseded_by':None})
    def test_profile_company_validity_declaration_reaches_the_edge(self):
        profiles={'Acme':{'companies':[{'name':'Example','relationship':'Summer 2025 accelerator cohort',
                                        'source':'https://example.org/cohort','status':'historical'}]}}
        result=graph.build_graph(profiles,['Acme'],{},{'opportunities':[]},{'startups':[]},today='2026-06-01')
        edge=next(edge for edge in result['edges'] if edge['kind']=='supports')
        self.assertEqual(edge['validity'],{'valid_from':None,'valid_to':None,
                                           'status':'historical','superseded_by':None})
    def test_profile_company_undeclared_entry_keeps_unknown_validity(self):
        profiles={'Acme':{'companies':[{'name':'Example','relationship':'Listed in portfolio',
                                        'source':'https://example.org/portfolio'}]}}
        result=graph.build_graph(profiles,['Acme'],{},{'opportunities':[]},{'startups':[]},today='2026-06-01')
        edge=next(edge for edge in result['edges'] if edge['kind']=='listed_in_portfolio')
        self.assertEqual(edge['validity']['status'],'unknown')
    def test_profile_company_validity_rejects_malformed_declarations(self):
        profiles={'Acme':{'companies':[{'name':'Example','relationship':'Summer 2025 accelerator cohort',
                                        'source':'https://example.org/cohort','status':'active'}]}}
        with self.assertRaises(ValueError):
            graph.build_graph(profiles,['Acme'],{},{'opportunities':[]},{'startups':[]},today='2026-06-01')
    def test_profile_person_validity_declaration_reaches_the_edge(self):
        profiles={'Acme':{'people':[{'name':'Former Partner','role':'Partner',
                                     'source':'https://example.org/team',
                                     'valid_from':'2023-01-01','valid_to':'2025-06-30'}]}}
        result=graph.build_graph(profiles,['Acme'],{},{'opportunities':[]},{'startups':[]},today='2026-06-01')
        edge=next(edge for edge in result['edges'] if edge['kind']=='team_member')
        self.assertEqual(edge['validity'],{'valid_from':'2023-01-01','valid_to':'2025-06-30',
                                           'status':'historical','superseded_by':None})
    def test_profile_person_undeclared_entry_keeps_unknown_validity(self):
        profiles={'Acme':{'people':[{'name':'Current Partner','role':'Partner',
                                     'source':'https://example.org/team'}]}}
        result=graph.build_graph(profiles,['Acme'],{},{'opportunities':[]},{'startups':[]},today='2026-06-01')
        edge=next(edge for edge in result['edges'] if edge['kind']=='team_member')
        self.assertEqual(edge['validity']['status'],'unknown')
    def test_profile_person_validity_rejects_malformed_declarations(self):
        profiles={'Acme':{'people':[{'name':'Bad Status','role':'Partner',
                                     'source':'https://example.org/team','status':'active'}]}}
        with self.assertRaises(ValueError):
            graph.build_graph(profiles,['Acme'],{},{'opportunities':[]},{'startups':[]},today='2026-06-01')
    def test_profile_sponsor_validity_declaration_reaches_the_edge(self):
        profiles={'Acme':{'sponsors':[{'name':'Example Sponsor',
                                       'source':'https://example.org/sponsor','status':'historical'}]}}
        result=graph.build_graph(profiles,['Acme'],{},{'opportunities':[]},{'startups':[]},today='2026-06-01')
        edge=next(edge for edge in result['edges'] if edge['kind']=='supports_programme')
        self.assertEqual(edge['validity'],{'valid_from':None,'valid_to':None,
                                           'status':'historical','superseded_by':None})
    def test_closed_programme_offers_edge_is_historical_to_its_deadline(self):
        catalogue={'opportunities':[{'id':'example-programme','name':'Example Programme',
            'org':'Example Org','url':'https://example.org/programme','checked':'2026-01-01',
            'status_controlled':'Closed','deadline':'2026-02-01'}]}
        result=graph.build_graph({},[],{},catalogue,{'startups':[]},today='2026-06-01')
        edge=next(edge for edge in result['edges'] if edge['kind']=='offers')
        self.assertEqual(edge['validity'],{'valid_from':None,'valid_to':'2026-02-01',
                                           'status':'historical','superseded_by':None})
    def test_closed_programme_without_deadline_is_historical_without_a_date(self):
        catalogue={'opportunities':[{'id':'example-programme','name':'Example Programme',
            'org':'Example Org','url':'https://example.org/programme','checked':'2026-01-01',
            'status_controlled':'Closed','deadline':None}]}
        result=graph.build_graph({},[],{},catalogue,{'startups':[]},today='2026-06-01')
        edge=next(edge for edge in result['edges'] if edge['kind']=='offers')
        self.assertEqual(edge['validity'],{'valid_from':None,'valid_to':None,
                                           'status':'historical','superseded_by':None})
    def test_open_programme_offers_edge_keeps_unknown_validity(self):
        catalogue={'opportunities':[{'id':'example-programme','name':'Example Programme',
            'org':'Example Org','url':'https://example.org/programme','checked':'2026-01-01',
            'status_controlled':'Open','deadline':'2027-02-01'}]}
        result=graph.build_graph({},[],{},catalogue,{'startups':[]},today='2026-06-01')
        edge=next(edge for edge in result['edges'] if edge['kind']=='offers')
        self.assertEqual(edge['validity'],{'valid_from':None,'valid_to':None,
                                           'status':'unknown','superseded_by':None})
    def test_published_closed_programme_offers_are_historical(self):
        published=json.loads((ROOT/'data'/'graph.json').read_text(encoding='utf-8'))
        catalogue=json.loads((ROOT/'data'/'catalogue.json').read_text(encoding='utf-8'))
        closed={offer['id'] for offer in catalogue['opportunities']
                if offer.get('status_controlled')=='Closed'}
        programmes={node['id']:node.get('opportunity_id') for node in published['entities']
                    if node['id'].startswith('programme:')}
        offers=[edge for edge in published['edges'] if edge['kind']=='offers'
                and programmes.get(edge['to']) in closed]
        self.assertTrue(offers)
        for edge in offers:
            self.assertEqual(edge['validity']['status'],'historical',edge)
    def test_past_founding_year_makes_founding_edges_historical(self):
        research={'startups':[{'name':'Example','source':'https://example.com/about',
            'founded_year':2018,
            'founders':[{'name':'Amy Founder','source':'https://example.com/team'},
                        {'name':'Zoe Founder','source':'https://example.com/team'}]}]}
        result=graph.build_graph({},[],{},{'opportunities':[]},research,today='2026-06-01')
        founded=[edge for edge in result['edges'] if edge['kind']=='founded']
        self.assertEqual(len(founded),2)
        for edge in founded:
            self.assertEqual(edge['validity'],{'valid_from':None,'valid_to':None,
                                               'status':'historical','superseded_by':None})
        pairs=[edge for edge in result['edges'] if edge['kind']=='co_founder']
        self.assertEqual(len(pairs),1)
        self.assertEqual(pairs[0]['validity'],{'valid_from':None,'valid_to':None,
                                               'status':'historical','superseded_by':None})
    def test_current_year_or_missing_founding_year_keeps_unknown_validity(self):
        for year in (2026,None):
            with self.subTest(year=year):
                startup={'name':'Example','source':'https://example.com/about',
                         'founders':[{'name':'Amy Founder','source':'https://example.com/team'}]}
                if year is not None: startup['founded_year']=year
                result=graph.build_graph({},[],{},{'opportunities':[]},{'startups':[startup]},today='2026-06-01')
                edge=next(edge for edge in result['edges'] if edge['kind']=='founded')
                self.assertEqual(edge['validity'],{'valid_from':None,'valid_to':None,
                                                   'status':'unknown','superseded_by':None})
    def test_published_founding_edges_follow_the_reviewed_founding_year(self):
        from datetime import date
        published=json.loads((ROOT/'data'/'graph.json').read_text(encoding='utf-8'))
        years={node['id']:node.get('founded_year') for node in published['entities']}
        founded=[edge for edge in published['edges'] if edge['kind']=='founded']
        self.assertTrue(founded)
        for edge in founded:
            year=years.get(edge['to'])
            expected='historical' if isinstance(year,int) and year<date.today().year else 'unknown'
            self.assertEqual(edge['validity']['status'],expected,edge)
            self.assertIsNone(edge['validity']['valid_from'],edge)
    def test_completed_cohort_profile_entries_are_historical_in_the_published_graph(self):
        published=json.loads((ROOT/'data'/'graph.json').read_text(encoding='utf-8'))
        cohort=[edge for edge in published['edges'] if edge['kind']=='supports'
                and 'cohort' in (edge.get('description') or '')
                and edge['from'].startswith('partner:')]
        self.assertTrue(cohort)
        for edge in cohort:
            self.assertEqual(edge['validity']['status'],'historical',edge)
    def test_partner_relationship_supersession_is_recorded_as_historical(self):
        reviewed={'Acme':{'relationships':[{'type':'member_of_network','target':'partner:network',
                                            'note':'Former member','source':'https://example.org/members',
                                            'superseded_by':'member_of_network to partner:alliance'}]}}
        result=graph.build_graph({},['Acme','Network'],reviewed,{'opportunities':[]},
                                 {'startups':[]},today='2026-06-01')
        edge=next(edge for edge in result['edges'] if edge['kind']=='member_of_network')
        self.assertEqual(edge['validity']['status'],'historical')
        self.assertEqual(edge['validity']['superseded_by'],'member_of_network to partner:alliance')
    def test_round_edges_are_historical_from_the_announced_date(self):
        research={'reviewed':'2026-01-15','startups':[{'name':'Example',
            'source':'https://example.com/about',
            'funding_rounds':[{'id':'example-2025-seed','stage':'Seed',
                'announced_on':'2025-03-04','source':'https://example.com/seed',
                'lead_investor':'Acme','participants':['Network']}]}]}
        result=graph.build_graph({},['Acme','Network'],{},{'opportunities':[]},
                                 research,today='2026-06-01')
        for kind in ('led_round','participated_in'):
            edge=next(edge for edge in result['edges'] if edge['kind']==kind)
            self.assertEqual(edge['validity'],{'valid_from':'2025-03-04','valid_to':None,
                                               'status':'historical','superseded_by':None})
    def test_reviewed_usv_alias_keeps_funding_edges_on_canonical_partner(self):
        snapshot = json.loads((ROOT / 'data' / 'graph.json').read_text())
        by_id = {item['id']: item for item in snapshot['entities']}
        self.assertNotIn('partner:union-square-ventures', by_id)
        self.assertIn('Union Square Ventures', by_id['partner:usv']['aliases'])
        rounds = {item['id']: item for item in snapshot['funding_rounds']}
        expected = {
            'abridge-2022-series-a-1': ('startup:abridge', 'participated_in'),
            'abridge-2024-series-c': ('startup:abridge', 'participated_in'),
            'abridge-seed': ('startup:abridge', 'participated_in'),
            'cactos-2026-expansion-round': ('startup:cactos', 'led_round'),
            'cactos-2025-equity-round': ('startup:cactos', 'participated_in'),
            'daybreak-health-2023-series-b': ('startup:daybreak-health', 'led_round'),
            'floodmapp-2022-02-seed': ('startup:floodmapp', 'led_round'),
        }
        for round_id, (startup_id, kind) in expected.items():
            with self.subTest(round_id=round_id):
                matches = [
                    e for e in snapshot['edges']
                    if e['from'] == 'partner:usv' and e['to'] == startup_id
                    and e['kind'] == kind and e.get('round_id') == round_id
                ]
                self.assertEqual(len(matches), 1)
                self.assertEqual(matches[0]['source'], rounds[round_id]['source'])
        self.assertTrue(any(
            e['from'] == 'partner:lightspeed' and e['to'] == 'startup:daybreak-health'
            and e['kind'] == 'led_round' and e.get('round_id') == 'daybreak-health-2022-series-a'
            for e in snapshot['edges']
        ))
        self.assertTrue(any(
            e['from'] == 'partner:usv' and e['to'] == 'startup:daybreak-health'
            and e['kind'] == 'listed_in_portfolio' for e in snapshot['edges']
        ))

    def test_reviewed_investor_aliases_restore_round_links_without_duplicate_seed_role(self):
        graph = json.loads((ROOT / 'data' / 'graph.json').read_text())
        nodes = {item['id']: item for item in graph['entities']}
        canonical = 'partner:main-sequence'
        aliases = nodes[canonical]['aliases']
        self.assertIn('Main Sequence Ventures', aliases)
        self.assertNotIn('CSIRO Innovation Fund', aliases)
        self.assertNotIn('partner:main-sequence-ventures', nodes)
        rounds = {item['id']: item for item in graph['funding_rounds']}
        expected = {
            'baraja-2021-series-b': ('startup:baraja', 'participated_in'),
            'cauldron-2026-series-a2': ('startup:cauldron', 'led_round'),
            'q-ctrl-2018-seed': ('startup:q-ctrl', 'led_round'),
            'akeneo-2017-series-b': ('startup:akeneo', 'led_round', 'partner:partech'),
            'catalym-2024-series-d': ('startup:catalym', 'participated_in', 'partner:brandon-capital'),
            'catalym-2026-series-e': ('startup:catalym', 'participated_in', 'partner:brandon-capital'),
            'q-ctrl-2019-series-a': ('startup:q-ctrl', 'participated_in'),
            'sundrive-2022-series-a': ('startup:sundrive', 'led_round'),
            'cauldron-2024-series-a': ('startup:cauldron', 'participated_in'),
        }
        for round_id, (startup_id, kind, *partner) in expected.items():
            with self.subTest(round_id=round_id):
                matches = [
                    edge for edge in graph['edges']
                    if edge['from'] == (partner[0] if partner else canonical) and edge['to'] == startup_id
                    and edge['kind'] == kind and edge.get('round_id') == round_id
                ]
                self.assertEqual(len(matches), 1)
                self.assertEqual(matches[0]['source'], rounds[round_id]['source'])
        self.assertFalse(any(
            e['from'] == canonical and e.get('round_id') == 'q-ctrl-2018-seed'
            and e['kind'] == 'participated_in' for e in graph['edges']
        ))
        for partner, alias in [
            ('partner:partech', 'Partech Ventures'),
            ('partner:brandon-capital', 'Brandon Capital Partners'),
        ]:
            self.assertIn(alias, nodes[partner]['aliases'])

    def test_1password_funding_and_sourced_canada_headquarters(self):
        graph = json.loads((ROOT / 'data' / 'graph.json').read_text())
        company = next(item for item in graph['entities'] if item['id'] == 'startup:1password')
        headquarters = next(
            (fact for fact in company['profile_facts'] if fact['key'] == 'headquarters'), None,
        )
        self.assertIsNotNone(headquarters)
        self.assertEqual(headquarters['value'], 'Toronto, Ontario, Canada')
        self.assertEqual(headquarters['source'], 'https://1password.com/press')
        rounds = {
            row['id']: row for row in graph['funding_rounds']
            if row['startup_id'] == company['id']
        }
        self.assertEqual(set(rounds), {
            '1password-2019-series-a', '1password-2021-series-b', '1password-2022-series-c',
        })
        self.assertEqual((rounds['1password-2019-series-a']['amount'],
                          rounds['1password-2019-series-a']['currency']), (200_000_000, 'USD'))
        self.assertEqual((rounds['1password-2022-series-c']['amount'],
                          rounds['1password-2022-series-c']['currency']), (620_000_000, 'USD'))
        b = rounds['1password-2021-series-b']
        self.assertEqual((b['stage'], b['announced_on'], b['lead_investor']),
                         ('Series B', '2021-07-27', 'Accel'))
        self.assertIsNone(b.get('currency'))
        self.assertIsNone(b.get('amount'))

    def test_event_on_round_edges_are_historical_without_an_invented_date(self):
        # A round dated only at year or year-month precision in the
        # separately sourced event_on is still a completed event once
        # that period has fully passed (#71): historical, but no
        # valid_from — the precision cannot name a day.
        for event_on in ('2019-09', '2020'):
            with self.subTest(event_on=event_on):
                research={'reviewed':'2026-01-15','startups':[{'name':'Example',
                    'source':'https://example.com/about',
                    'funding_rounds':[{'id':'example-seed','stage':'Seed',
                        'event_on':event_on,
                        'event_on_source':'https://example.com/history',
                        'source':'https://example.com/seed',
                        'lead_investor':'Acme','participants':['Network']}]}]}
                result=graph.build_graph({},['Acme','Network'],{},{'opportunities':[]},
                                         research,today='2026-06-01')
                for kind in ('led_round','participated_in'):
                    edge=next(edge for edge in result['edges'] if edge['kind']==kind)
                    self.assertEqual(edge['validity'],{'valid_from':None,'valid_to':None,
                                                       'status':'historical','superseded_by':None})
    def test_current_period_event_on_round_edges_keep_unknown_validity(self):
        # A current year or current month may still be in progress, so
        # a coarse event_on inside it declares nothing yet (#71).
        for event_on in ('2026', '2026-06'):
            with self.subTest(event_on=event_on):
                research={'reviewed':'2026-01-15','startups':[{'name':'Example',
                    'source':'https://example.com/about',
                    'funding_rounds':[{'id':'example-seed','stage':'Seed',
                        'event_on':event_on,
                        'event_on_source':'https://example.com/history',
                        'source':'https://example.com/seed','lead_investor':'Acme'}]}]}
                result=graph.build_graph({},['Acme'],{},{'opportunities':[]},
                                         research,today='2026-06-01')
                edge=next(edge for edge in result['edges'] if edge['kind']=='led_round')
                self.assertEqual(edge['validity'],{'valid_from':None,'valid_to':None,
                                                   'status':'unknown','superseded_by':None})
    def test_published_event_on_round_edges_are_historical(self):
        from datetime import date
        published=json.loads((ROOT/'data'/'graph.json').read_text())
        rounds={round_['id']:round_ for round_ in published['funding_rounds']}
        checked=0
        for edge in published['edges']:
            if edge['kind'] not in ('led_round','participated_in'):
                continue
            round_=rounds.get(edge.get('round_id') or '')
            if not round_ or round_.get('announced_on') or not round_.get('event_on'):
                continue
            if not graph._event_on_period_passed(round_['event_on'],date.today()):
                continue
            checked+=1
            self.assertEqual(edge['validity'],{'valid_from':None,'valid_to':None,
                                               'status':'historical','superseded_by':None},edge)
        self.assertGreater(checked,0)
    def test_undated_round_edges_keep_unknown_validity(self):
        research={'reviewed':'2026-01-15','startups':[{'name':'Example',
            'source':'https://example.com/about',
            'funding_rounds':[{'id':'example-seed','stage':'Seed',
                'source':'https://example.com/seed','lead_investor':'Acme'}]}]}
        result=graph.build_graph({},['Acme'],{},{'opportunities':[]},
                                 research,today='2026-06-01')
        edge=next(edge for edge in result['edges'] if edge['kind']=='led_round')
        self.assertEqual(edge['validity'],{'valid_from':None,'valid_to':None,
                                           'status':'unknown','superseded_by':None})
    def test_relationship_validity_rejects_malformed_declarations(self):
        base={'target_id':'partner:acme','kind':'supports','description':'Cohort member',
              'source':'https://example.org/cohort'}
        for extra in ({'valid_from':'2026-06-01','valid_to':'2026-01-01'},
                      {'valid_from':'not-a-date'},
                      {'status':'active'},
                      {'superseded_by':'  '}):
            with self.subTest(extra=extra):
                research={'startups':[{'name':'Example','source':'https://example.com/about',
                                        'relationships':[{**base,**extra}]}]}
                with self.assertRaises(ValueError):
                    graph.build_graph({},['Acme'],{},{'opportunities':[]},research,today='2026-06-01')
    def test_public_catalogue_snapshot_round_trips_sources_and_mappings(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir=Path(temp)/'data'; shutil.copytree(ROOT/'data',data_dir)
            (data_dir/'unreviewed.json').write_text('{"private":true}',encoding='utf-8')
            target=Path(temp)/'atlas.sqlite'
            database.build(data_dir/'graph.json',target,data_dir)
            catalogue=json.loads((data_dir/'catalogue.json').read_text(encoding='utf-8'))
            additions=json.loads((data_dir/'opportunities-added.json').read_text(encoding='utf-8'))['entries']
            profiles=json.loads((data_dir/'partner-profiles.json').read_text(encoding='utf-8'))
            mappings=database.read_mappings()
            with sqlite3.connect(target) as db:
                documents=dict(db.execute('select path,content from source_documents'))
                self.assertEqual(set(documents),set(database.PUBLIC_DATA_FILES))
                for name in database.PUBLIC_DATA_FILES:
                    self.assertEqual(documents[name],(data_dir/name).read_bytes().decode('utf-8'))
                # #70: a published per-file manifest with hashes, sizes,
                # record counts and per-kind counts for entity containers.
                manifest={row[0]:row[1:] for row in db.execute(
                    'select path,sha256,bytes,record_count,kind_counts from source_manifest')}
                self.assertEqual(set(manifest),set(database.PUBLIC_DATA_FILES))
                for name in database.PUBLIC_DATA_FILES:
                    raw=(data_dir/name).read_bytes()
                    digest,row_bytes,record_count,kind_counts=manifest[name]
                    self.assertEqual(digest,hashlib.sha256(raw).hexdigest())
                    self.assertEqual(row_bytes,len(raw))
                    expected_count,expected_kinds=database.manifest_stats(
                        name,raw.decode('utf-8'),
                        json.loads(raw) if name.endswith(('.json','.geojson')) else None)
                    self.assertEqual(record_count,expected_count)
                    self.assertEqual(json.loads(kind_counts),expected_kinds)
                graph=json.loads((data_dir/'graph.json').read_text(encoding='utf-8'))
                graph_kinds=json.loads(manifest['graph.json'][3])
                self.assertEqual(sum(graph_kinds.values()),len(graph['entities']))
                self.assertEqual(manifest['graph.json'][2],len(graph['entities']))
                identity=json.loads((data_dir/'identity.json').read_text(encoding='utf-8'))
                self.assertEqual(manifest['identity.json'][2],len(identity['entities']))
                self.assertEqual(sum(json.loads(manifest['identity.json'][3]).values()),
                                 len(identity['entities']))
                crawl_runs=json.loads((data_dir/'crawl-runs.json').read_text(encoding='utf-8'))
                self.assertEqual(manifest['crawl-runs.json'][2],len(crawl_runs['runs']))
                self.assertEqual([json.loads(row[0]) for row in db.execute('select data from opportunities order by id')],
                                 sorted(catalogue['opportunities'],key=lambda item:item['id']))
                stored_additions=[json.loads(row[0]) for row in db.execute('select addition_data from opportunities where addition_data is not null')]
                self.assertEqual(sorted(stored_additions,key=lambda x:x['entry']['id']),sorted(additions,key=lambda x:x['entry']['id']))
                self.assertEqual(json.loads(db.execute('select profile_data from partner_records where name=?',('Startmate',)).fetchone()[0]),profiles['Startmate'])
                self.assertEqual(db.execute('select count(*) from locations').fetchone()[0],len(json.loads((data_dir/'map-locations.json').read_text())))
                self.assertEqual(db.execute('select count(*) from logo_mappings').fetchone()[0],len(mappings['logos']))
                self.assertEqual(db.execute('select count(*) from provider_relationships').fetchone()[0],sum(map(len,mappings['relationships'].values())))
                screenshot=[json.loads(row[0]) for row in db.execute('select data from provider_relationships where partner=?',('776',))]
                self.assertTrue(any(item['source'] is None and 'unverified' in item['relationship'] for item in screenshot))
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
    def test_failed_rebuild_keeps_the_previous_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir=Path(temp)/'data'; shutil.copytree(ROOT/'data',data_dir)
            target=Path(temp)/'atlas.sqlite'
            database.build(data_dir/'graph.json',target,data_dir)
            previous=target.read_bytes()
            catalogue=json.loads((data_dir/'catalogue.json').read_text(encoding='utf-8'))
            catalogue['opportunities'].append(catalogue['opportunities'][0])
            (data_dir/'catalogue.json').write_text(json.dumps(catalogue),encoding='utf-8')
            with self.assertRaises(sqlite3.IntegrityError):
                database.build(data_dir/'graph.json',target,data_dir)
            self.assertEqual(target.read_bytes(),previous)
            self.assertEqual(list(Path(temp).glob('.atlas-*.sqlite')),[])
    def test_graph_deduplicates_startups_and_preserves_round_currency(self):
        profiles={'Investor':{'companies':[{'name':'Example','source':'https://example.org/portfolio'}]},'Accelerator':{'companies':[{'name':'Example','source':'https://other.org/portfolio'}]}}
        research={'startups':[{'name':'Example','source':'https://example.com/','funding_rounds':[{'id':'example-seed','stage':'Seed','amount':500000,'currency':'AUD','announced_on':'2025-01-01','source':'https://example.com/news'}]}]}
        data=graph.build_graph(profiles,['Investor','Accelerator'],{}, {'opportunities':[]},research)
        self.assertEqual(len([x for x in data['entities'] if x['kind']=='startup']),1)
        self.assertEqual(len(data['edges']),2)
        self.assertEqual(data['funding_rounds'][0]['currency'],'AUD')
        self.assertTrue(all(x['source'].startswith('https://') for x in data['edges']))
    def test_shared_evidence_preserves_distinct_funding_round_edges(self):
        source = 'https://example.com/two-rounds'
        profiles = {'Investor': {'companies': [
            {'name': 'Example', 'source': source},
            {'name': 'Example', 'source': source},
        ]}}
        rounds = [
            {'id': 'seed', 'stage': 'Seed', 'source': source,
             'lead_investor': 'Investor', 'participants': ['Member', 'Member']},
            {'id': 'series-a', 'stage': 'Series A', 'source': source,
             'lead_investor': 'Investor', 'participants': ['Member']},
        ]
        result = graph.build_graph(profiles, ['Investor', 'Member'], {},
                                   {'opportunities': []},
                                   {'startups': [{'name': 'Example', 'funding_rounds': rounds}]})
        expected = [
            ('led_round', 'seed'), ('led_round', 'series-a'),
            ('listed_in_portfolio', ''),
            ('participated_in', 'seed'), ('participated_in', 'series-a'),
        ]

        def roles(edges):
            return sorted((edge['kind'], edge.get('round_id', '')) for edge in edges)

        self.assertEqual(roles(result['edges']), expected)
        self.assertTrue(all(edge['source'] == source for edge in result['edges']))
        with tempfile.TemporaryDirectory() as temp:
            artifact = Path(temp) / 'graph.json'
            sqlite_path = Path(temp) / 'graph.sqlite'
            artifact.write_text(json.dumps(result), encoding='utf-8')
            database.build(artifact, sqlite_path)
            with sqlite3.connect(sqlite_path) as db:
                stored = list(map(lambda row: json.loads(row[0]),
                                  db.execute('select data from edges')))
            self.assertEqual(roles(stored), expected)

    def test_rejected_merge_does_not_leave_a_funding_alias(self):
        reviewed = {'Canonical Capital': {'website': 'https://canonical.example/',
                                           'aliases': ['Canonical VC']}}
        leads = list(reviewed)
        research = {'startups': [{'name': 'Example', 'funding_rounds': [
            {'id': 'revoked-lead', 'stage': 'Seed', 'lead_investor': 'Unrelated Ventures',
             'source': 'https://example.com/seed'},
            {'id': 'reviewed-lead', 'stage': 'Series A', 'lead_investor': 'Canonical VC',
             'source': 'https://example.com/series-a'},
        ]}]}
        decision = {'kind': 'merge', 'subject': 'partner:unrelated-ventures',
                    'subject_key': 'unrelated-ventures', 'status': 'approved',
                    'candidates': [{'id': 'partner:canonical-capital', 'basis': 'name-similarity'}]}
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            def put(name, value):
                (directory / name).write_text(json.dumps(value), encoding='utf-8')
            for name, value in [('partner-leads.json', leads), ('partners-reviewed.json', reviewed),
                                ('partner-profiles.json', {}), ('startup-research.json', research)]:
                put(name, value)

            def regenerate(status):
                put('review-queue.json', {'entries': [{**decision, 'status': status}]})
                return identity.build_registry(directory, source_revision='fixture',
                                               generated_at='2026-11-25T00:00:00Z')

            def funding_edges(registry):
                result = graph.build_graph({}, leads, reviewed, {'opportunities': []}, research,
                                           identity=registry)
                return sorted((e['round_id'], e['from']) for e in result['edges']
                              if e['kind'] == 'led_round')

            approved = regenerate('approved')
            self.assertEqual(funding_edges(approved), [('reviewed-lead', 'partner:canonical-capital'),
                                                       ('revoked-lead', 'partner:canonical-capital')])
            put('identity.json', approved)
            rejected = regenerate('rejected')
            self.assertEqual(rejected['merges'], [])
            self.assertEqual(rejected['entities']['partner:canonical-capital']['aliases'],
                             ['Canonical VC'])
            self.assertEqual(funding_edges(rejected), [('reviewed-lead', 'partner:canonical-capital')])
            put('identity.json', rejected)
            self.assertEqual(regenerate('rejected'), rejected)

    def test_derived_funding_links_do_not_claim_to_be_announcements(self):
        # The exact Goterra draft initially mislabelled both retrospective
        # counsel's credentials and the intermediary's closed-offer record.
        sources = [
            'https://img.legalvision.com.au/wp-content/uploads/2022/09/01194909/Capital-Raising-Capability-Statement.pdf',
            'https://www.onmarket.com.au/for-companies/past-transactions/',
            'https://tenacious.ventures/insights/investment-notes-goterra',
        ]
        explicit = {'title': 'Explicit investor announcement', 'url': sources[2],
                    'published_on': '2020-04-14', 'kind': 'funding announcement'}
        startup = {'name': 'Goterra', 'funding_rounds': [
            {'id': f'fixture-{i}', 'stage': stage, 'source': source}
            for i, (stage, source) in enumerate(zip(('Seed', 'Equity crowdfunding', 'Series A'), sources))
        ], 'articles': [explicit]}
        result = graph.build_graph({}, [], {}, {'opportunities': []}, {'startups': [startup]})
        self.assertEqual(len(result['articles']), 3)
        articles = {a['url']: a for a in result['articles']}
        self.assertEqual([articles[url]['kind'] for url in sources], ['funding source', 'funding source', 'funding announcement'])
        self.assertEqual(articles[sources[2]], {'startup_id': 'startup:goterra', **explicit})
        self.assertEqual([articles[url]['published_on'] for url in sources], ['', '', '2020-04-14'])

    def test_distinct_names_cannot_silently_collapse_into_same_id(self):
        profiles={'P':{'companies':[{'name':'A&B','source':'https://example.com/'},{'name':'A B','source':'https://example.com/'}]}}
        with self.assertRaises(ValueError):graph.build_graph(profiles,['P'],{}, {'opportunities':[]},{'startups':[]})
    def test_startup_socials_preserve_reviewed_source_attribution(self):
        socials=[{'label':'LinkedIn','url':'https://linkedin.com/company/example','source':'https://example.com/','reviewed_at':'2026-11-17'}]
        data=graph.build_graph({},[],{}, {'opportunities':[]},{'startups':[{'name':'Example','source':'https://example.com/','socials':socials}]})
        self.assertEqual(data['entities'][0]['socials'],socials)

    def test_reviewed_startup_updates_flow_into_the_sqlite_index(self):
        research={'startups':[{'name':'Example','description':'An Australian startup','source':'https://example.com/',
            'founders':[{'name':'Pat Founder','source':'https://example.com/team'}],
            'funding_rounds':[{'id':'example-series-a','stage':'Series A','source':'https://example.com/news'}],
            'articles':[{'title':'New investment','url':'https://example.com/news','published_on':'2026-01-01'}],
            'relationships':[{'target_id':'partner:acme','kind':'backed_by','description':'Backed by Acme','source':'https://example.com/partners'}]}]}
        data=graph.build_graph({},['Acme'],{}, {'opportunities':[]},research)
        next(e for e in data['entities'] if e['id']=='startup:example')['aliases']=['Exemplar']
        self.assertEqual(len(data['articles']),1)
        self.assertEqual(data['articles'][0]['title'],'New investment')
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp)/'graph.json';target=Path(temp)/'graph.sqlite'
            source.write_text(json.dumps(data),encoding='utf-8');database.build(source,target)
            with sqlite3.connect(target) as db:
                self.assertEqual(db.execute('select count(*) from funding_rounds').fetchone()[0],1)
                self.assertEqual(db.execute('select count(*) from edges').fetchone()[0],2)
                matches=db.execute('select id from entity_search where entity_search match ?',('"acme*"',)).fetchall()
                self.assertIn(('startup:example',),matches)
                alias_matches=db.execute('select id from entity_search where entity_search match ?',('"exemplar*"',)).fetchall()
                self.assertIn(('startup:example',),alias_matches)
        research['startups'][0]['relationships'][0]['target_id']='partner:missing'
        with self.assertRaises(ValueError):graph.build_graph({},['Acme'],{}, {'opportunities':[]},research)
    def test_news_collection_is_bounded_and_returns_unreviewed_amounts(self):
        class Transport:
            def __init__(self):self.calls=[]
            def request(self,url,host,**kwargs):
                self.calls.append(url)
                html=(b'<a href="/news/raised">Example raises funding</a><a href="https://elsewhere.test/funding">Other</a>' if len(self.calls)==1 else b'<title>Example raises AUD $2 million</title><p>Example raised AUD $2 million in a seed round.</p>')
                return 200,{'Content-Type':'text/html'},html,url
        t=Transport();args=types.SimpleNamespace(only=[],limit=0,follow=1)
        out=crawl.crawl_startup_news({'sources':[{'id':'example','name':'Example','url':'https://example.com/news'}]},args,t,startups=[{'name':'Example','website':'https://example.com/'}])
        self.assertEqual(len(t.calls),2);self.assertEqual(len(out['candidates']),1)
        candidate=out['candidates'][0];self.assertTrue(candidate['review_required']);self.assertEqual(candidate['startup'],'Example')
        self.assertEqual(candidate['attribution'],'source-newsroom');self.assertEqual(candidate['source_name'],'Example')
        self.assertTrue(candidate['amount_mentions']);self.assertEqual(candidate['discovered_from'],'https://example.com/news')
    def test_news_crawl_prioritizes_funding_without_exceeding_follow_limit(self):
        class Transport:
            def __init__(self):self.calls=[]
            def request(self,url,host,**kwargs):
                self.calls.append(url)
                html=(b'<a href="/launch">Example launches a new feature</a><a href="/funding">Example raises seed funding</a>' if len(self.calls)==1 else b'<title>Example raises funding</title>')
                return 200,{'Content-Type':'text/html'},html,url
        t=Transport();args=types.SimpleNamespace(only=[],limit=0,follow=1)
        crawl.crawl_startup_news({'sources':[{'id':'example','name':'Example','url':'https://example.com/news'}]},args,t)
        self.assertEqual(t.calls,['https://example.com/news','https://example.com/funding'])
    def test_published_graph_edges_all_carry_evidence_and_validity(self):
        # #71 (DATA-03) acceptance: every published material relationship
        # identifies evidence and an explicit validity status, and invalid
        # endpoint types or unsourced factual edges fail validation. The
        # builder tests above pin construction; this pins the published
        # graph itself, so a data-side regression cannot silently ship an
        # unsourced, unstatused or malformed-validity edge.
        import datetime
        published=json.loads((ROOT/'data'/'graph.json').read_text(encoding='utf-8'))
        entity_ids={entity['id'] for entity in published['entities']}
        allowed_pairs={
            'co_founder':{('person','person')},
            'founded':{('person','startup')},
            'integrates_with':{('startup','provider')},
            'led_round':{('partner','startup')},
            'listed_in_portfolio':{('partner','startup'),('startup','partner')},
            'member_of_network':{('partner','partner')},
            'offers':{('provider','programme')},
            'participated_in':{('partner','startup'),('startup','partner')},
            'programme_relationship':{('provider','partner')},
            'subsidiary_of':{('startup','startup')},
            'supports':{('partner','startup'),('startup','partner')},
            'supports_programme':{('provider','partner')},
            'team_member':{('person','partner')},
        }
        self.assertTrue(published['edges'])
        for edge in published['edges']:
            with self.subTest(edge=edge):
                self.assertIn(edge['kind'],allowed_pairs)
                self.assertIn(edge['from'],entity_ids)
                self.assertIn(edge['to'],entity_ids)
                self.assertNotEqual(edge['from'],edge['to'])
                pair=(edge['from'].split(':')[0],edge['to'].split(':')[0])
                self.assertIn(pair,allowed_pairs[edge['kind']])
                self.assertTrue((edge.get('source') or '').strip())
                validity=edge.get('validity') or {}
                self.assertIn(validity.get('status'),
                              ('current','historical','unknown','disputed'))
                for field in ('valid_from','valid_to'):
                    value=validity.get(field)
                    if value is not None:
                        datetime.date.fromisoformat(value)
                if validity.get('valid_from') and validity.get('valid_to'):
                    self.assertLessEqual(validity['valid_from'],validity['valid_to'])
                superseded_by=validity.get('superseded_by')
                if superseded_by is not None:
                    self.assertTrue(superseded_by.strip())
                    self.assertEqual(validity['status'],'historical')
