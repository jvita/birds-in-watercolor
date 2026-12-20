"""The text rules: sizes copied from Wikipedia, American spelling, notes and credit names."""
from build import american, clean_summary, order
from common import commons_ok, credit_name, license_url, slugify
from sizes import sizes, wikitext_to_text


def test_sizes_from_description():
    text = ('The robin is a songbird.\n== Description ==\n'
            'It is 23 to 28 cm (9 to 11 in) long with a wingspan of 31 to 41 cm (12 to 16 in). '
            'It weighs about 77 g (2.7 oz). The tail is 10 cm long.')
    s = sizes(text)
    assert s['length'] == '23–28 cm (9–11 in)'
    assert s['wingspan'] == '31–41 cm (12–16 in)'
    assert s['weight'] == 'about 77 g (2.7 oz)'


def test_body_parts_are_not_the_length():
    assert sizes('Its tail is 12 cm long. The wing is 9 cm long.')['length'] is None


def test_wikitext_convert_template():
    assert wikitext_to_text('It is {{convert|20|cm|in|abbr=on}} long.') == 'It is 20 cm (7.9 in) long.'


def test_american_spelling_keeps_case_and_names():
    assert american('Grey heron, colourful') == 'Gray heron, colorful'
    assert american('multicoloured plumage, centre') == 'multicolored plumage, center'
    assert american('Sulphur-bellied flycatcher') == 'Sulphur-bellied flycatcher'
    assert american('Haemorhous mexicanus') == 'Haemorhous mexicanus'


def test_clean_summary_drops_pronunciation_and_cuts_at_sentence():
    assert clean_summary('The kea (listen) is a parrot.') == 'The kea is a parrot.'
    long = 'A bird. ' + 'It sings well and often in the morning. ' * 30
    out = clean_summary(long)
    assert len(out) <= 600 and out.endswith('.')


def test_order_separates_families():
    birds = [{'family': f'F{i % 40}'} for i in range(400)]
    out = order(birds)
    assert len(out) == 400
    assert all(out[i]['family'] not in {b['family'] for b in out[max(0, i - 5):i]} for i in range(len(out)))


def test_licenses_and_credits():
    assert commons_ok('CC BY-SA 4.0') and commons_ok('Public domain') and not commons_ok('CC BY-NC 2.0')
    assert license_url('CC BY 2.0') == 'https://creativecommons.org/licenses/by/2.0/'
    assert credit_name('<a href="x">Jane Doe</a> (https://example.org)') == 'Jane Doe'
    assert slugify("Lewis's woodpecker") == 'lewiss_woodpecker'
