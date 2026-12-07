import unittest

from scripts.company_metadata_funding import classify

# Saved financing excerpts: 6sense issuer announcements and disclosed SVB facility.
actual = (
    "SAN FRANCISCO, June 22, 2023 – 6sense, the leading platform to revolutionize "
    "the way B2B organizations create, manage and convert pipeline to revenue, today "
    "announced it has secured new debt financing totaling $100 million comprising a "
    "senior secured revolving credit facility from Silicon Valley Bank (SVB), a division of First Citizens Bank."
)

f = {
    'svb-facility': 'SAN FRANCISCO, June 22, 2023 – 6sense announced that it secured a $100 million senior secured revolving credit facility from Silicon Valley Bank.',
    'series-c': 'SAN FRANCISCO – January 15, 2020 – 6sense announced $40 million in Series C funding from Insight Partners.',
    'series-d': 'SAN FRANCISCO – March 30, 2021 – 6sense announced it raised $125 million in Series D funding.',
    'series-e': 'SAN FRANCISCO, Jan. 20, 2022 /PRNewswire/ -- 6sense announced it closed $200 million in a Series E funding round.',
    'historic-growth': '6sense secures $27 million to advance its vision.',
}
facility = '6sense announced that it secured a $100 million senior secured revolving credit facility from Silicon Valley Bank.'
debt = f['svb-facility']
debt_context = ('context', ['debt_or_secondary'])
nothing = ('unmatched', [])
round_only = ('round_lead', ['round_mention'])
cases = [
    ('exact-issuer-opening',actual,{},nothing,debt_context),
    ('exact-issuer-claimed-by-unrelated-company',actual.replace('6sense,','Other Co,').replace('First Citizens Bank.','6sense.'),{},nothing,nothing),
    ('exact-issuer-prospective',actual.replace('has secured','plans to secure'),{},nothing,nothing),
    ('saved-issuer-dateline-facility',debt,{},nothing,debt_context),
    ('supported-borrower-facility',facility,{},nothing,debt_context),
    ('nearby-series-c',f['series-c'],{},round_only,round_only),
    ('nearby-series-d',f['series-d'],{},round_only,round_only),
    ('nearby-series-e',f['series-e'],{},round_only,round_only),
    ('other-growth-still-unresolved',f['historic-growth'],{},nothing,nothing),
    ('other-borrower-target-lender',facility.replace('6sense','Other Co').replace('Silicon Valley Bank','6sense'),{},nothing,nothing),
    ('indirect-lender-project','Silicon Valley Bank said that it secured a $100 million senior secured revolving credit facility for 6sense.',{},nothing,nothing),
    ('merely-search-snippet',facility,{'search_result':True},nothing,nothing),
    ('questions-not-confirmation',facility[:-1]+'?',{},nothing,nothing),
    ('not-secured',facility.replace('it secured','it did not secure'),{},nothing,nothing),
    ('conditional-debt-not-confirmation',facility[:-1]+' subject to regulatory approval.',{},nothing,nothing),
    ('planned-not-confirmation',facility.replace('it secured','it plans to secure'),{},nothing,nothing),
    ('other-borrower-in-article',f['series-c']+' '+facility.replace('6sense','Other Co'),{},round_only,round_only),
    ('independent-equity-and-facility',f['series-c']+' '+facility,{},round_only,('mixed_financing_lead',['round_mention','debt_or_secondary'])),
    ('immediate-borrower-correction',facility+' 6sense later said that it had not secured the facility.',{},nothing,nothing),
    ('unrelated-borrower-correction',facility+' Another Co later said that it had not secured its facility.',{},nothing,debt_context),
    ('existing-venture-debt','6sense secured $100 million in venture debt.',{},debt_context,debt_context),
    ('dedup-existing-debt',facility+' 6sense also secured venture debt.',{},debt_context,debt_context),
]


class CompanyRevolvingFacilityTests(unittest.TestCase):
    def test_review_only_debt_and_equity_controls(self):
        for key, text, options, _old, expected in cases:
            with self.subTest(key=key):
                self.assertEqual(classify(text, ['6sense'], **options), expected)


class IssuerEuroFacilityLeadTests(unittest.TestCase):
    def test_saved_page_replaces_generic_headline_with_borrower_debt_context(self):
        from scripts.company_metadata_funding import saved_results

        host = 'newsroom.blablacar.com'
        article = 'https://' + host + '/news/blablacar-closes-financing-round-to-fuel-its-growth-ambitions'
        title = 'BlaBlaCar closes financing round to fuel its growth ambitions. '
        lead = 'BlaBlaCar announces that it has secured a €100 million revolving credit facility.'
        equity = ' BlaBlaCar announced €25 million in Series D funding from Example Ventures.'
        cases = [
            ('title and body', title + lead, host, 'page_excerpt', debt_context),
            ('body only', lead, host, 'page_excerpt', debt_context),
            ('separately asserted equity', title + lead + equity, host, 'page_excerpt',
             ('mixed_financing_lead', ['round_mention', 'debt_or_secondary'])),
            ('wrong borrower', lead.replace('BlaBlaCar', 'Other Co'), host, 'page_excerpt', nothing),
            ('wrong headline issuer', title.replace('BlaBlaCar', 'Other Co') + lead, host, 'page_excerpt', nothing),
            ('unapproved host', lead, 'example.com', 'page_excerpt', nothing),
            ('search snippet', lead, host, 'search_result', nothing),
            ('paraphrase', lead, host, 'reviewer_paraphrase', nothing),
            ('prospective', lead.replace('has secured', 'plans to secure'), host, 'page_excerpt', nothing),
            ('question', lead[:-1] + '?', host, 'page_excerpt', nothing),
            ('conditional', lead[:-1] + ' subject to lender approval.', host, 'page_excerpt', nothing),
            ('correction', lead + ' BlaBlaCar later said that it had not secured the facility.',
             host, 'page_excerpt', nothing),
        ]
        for label, excerpt, source_host, acquisition, expected in cases:
            with self.subTest(label=label):
                row, = saved_results(
                    [{'url': article, 'excerpt': excerpt, 'acquisition': acquisition, 'retrieved_on': '2026-12-07'}],
                    source_host, ['blablacar'],
                )
                observation, = row['observations']
                self.assertEqual((row['bucket'], observation['signals']), expected)
                self.assertTrue(row['review_required'])
                self.assertTrue({'amount', 'currency', 'dates', 'stage'}.isdisjoint(observation))
