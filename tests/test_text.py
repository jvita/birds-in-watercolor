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


def test_imperial_first_figures_read_metric_first():
    s = sizes('The stilt grows to a length of about 14 in (35.6 cm) with a wingspan of about 26.5 in (67.3 cm).')
    assert s['length'] == 'about 35.6 cm (14 in)'
    assert s['wingspan'] == 'about 67.3 cm (26.5 in)'


def test_more_ways_of_giving_the_sizes():
    assert sizes('Length can vary from 12–14 cm (4.7–5.5 in).')['length'] == '12–14 cm (4.7–5.5 in)'
    assert sizes('The warbler is 12.0–13.5 cm (4.7–5.3 in) in overall length.')['length'] == '12.0–13.5 cm (4.7–5.3 in)'
    assert sizes('It has a head-to-tail length of 55–60 cm (22–24 in).')['length'] == '55–60 cm (22–24 in)'
    assert sizes('The gadwall is 47–58 cm long with a 78–85 cm (31–33 in) wingspan.')['wingspan'] == '78–85 cm (31–33 in)'
    assert sizes('The macaw, at 30 cm (12 in) long and 165 g (5.8 oz), is the smallest.')['weight'] == '165 g (5.8 oz)'
    s = sizes('It ranges in length from 29–40 cm and in weight from 111–250 g (3.9–8.8 oz).')
    assert s['weight'] == '111–250 g (3.9–8.8 oz)'


def test_figures_that_are_not_the_adult_bird():
    assert sizes('The wing and tail length are about 9.7 cm (3.82 in) and 9.8 cm (3.87 in) long, respectively.')['length'] is None
    assert sizes('The nest is a deep bowl made of large sticks (up to 150 cm long and 2.5 cm thick).')['length'] is None
    assert sizes('The largest prey are the nestlings of the ibis, which weigh 200–300 g (7.1–11 oz), compared to the '
                 "toucan's body mass of around 540 g (19 oz).")['weight'] == 'about 540 g (19 oz)'
    assert sizes('An exceptionally large male weighed 10.9 kg (24 lb).')['weight'] is None
    assert sizes('The female is slightly heavier at 170–216 g than the male at 140–156 g.')['weight'] is None
    assert sizes('The eggs are on average 30 mm with a calculated weight of 7.3 g (0.26 oz).')['weight'] is None


def test_a_conversion_rounded_to_one_number_is_dropped():
    assert sizes('It weighs 7.4–9.8 g (0.3–0.3 oz).')['weight'] == '7.4–9.8 g'


def test_wikitext_convert_template():
    assert wikitext_to_text('It is {{convert|20|cm|in|abbr=on}} long.') == 'It is 20 cm (7.9 in) long.'
    assert wikitext_to_text('A wingspan of {{cvt|5.5–7.1|in|cm|0}}.') == 'A wingspan of 5.5–7.1 in (14–18 cm).'


def test_avonet_weight_is_written_like_the_others(monkeypatch):
    import avonet
    for g, want in ((3.14, 'about 3.1 g (0.11 oz)'), (44.8, 'about 45 g (1.6 oz)'), (10600, 'about 10.6 kg (23 lb)')):
        monkeypatch.setattr(avonet, 'mass', lambda *a, g=g: g)
        assert avonet.weight('X y', 'F', 'O') == want
    monkeypatch.setattr(avonet, 'mass', lambda *a: None)
    assert avonet.weight('X y', 'F', 'O') is None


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


def test_the_journal_shows_plain_cm_and_g():
    from sizes import metric
    assert metric('about 21–23.5 cm (8.3–9.3 in)', 'cm') == '~21–23.5 cm'
    assert metric('1.5–1.7 m (4.9–5.6 ft)', 'cm') == '150–170 cm'
    assert metric('175–252 mm', 'cm') == '17.5–25.2 cm'
    assert metric('about 10.6 kg (23 lb)', 'g') == '~10600 g'
    assert metric('33.6–65 g (1.2–2.3 oz)', 'g') == '34–65 g'
    assert metric('about 3.1 g (0.11 oz)', 'g') == '~3.1 g'
    assert metric(None, 'g') is None
