"""Length, wingspan and weight, copied from a Wikipedia article's own sentences by fixed rules.

The figure is taken as written (metric, with the article's imperial conversion in brackets) from
the first sentence that states it, preferring the Description section. Body-part lengths (wing,
tail, bill, tarsus...) are never taken for the bird's length. Anything outside plausible bounds,
or not stated, is left out (None): the page then just doesn't show that line.
"""
import re

NUM = r'\d+(?:[.,]\d+)?(?:\+\d⁄\d)?'
RANGE = rf'{NUM}(?:\s*(?:–|-|—|to)\s*{NUM})?'
UNIT_L = r'(?:cm|mm|centimetres|centimeters|millimetres|millimeters|m|metres|meters)\b'
UNIT_W = r'(?:g|kg|grams|grammes|kilograms)\b'
CONV = r'(?:\s*\(([^()]{1,40})\))?'
QTY_L = rf'({RANGE})\s*({UNIT_L}){CONV}'
QTY_W = rf'({RANGE})\s*({UNIT_W}){CONV}'
PARTS = (r'(wing|tail|bill|beak|culmen|tarsus|tarsi|tarsal|chord|head|toe|claw|crest|streamer|egg|neck|leg|plume|'
         r'feather|nest|clutch)')
ABOUT = r'(about|around|approximately|roughly|averag\w*|c\.|circa)\s*$'
FRAC = {'1⁄2': '½', '1⁄4': '¼', '3⁄4': '¾', '1⁄3': '⅓', '2⁄3': '⅔', '1⁄8': '⅛'}


def _num(s):
    s = s.replace(',', '.')
    m = re.match(r'(\d+(?:\.\d+)?)(?:\+(\d)⁄(\d))?', s)
    return float(m.group(1)) + (int(m.group(2)) / int(m.group(3)) if m.group(2) else 0)


def _nums(r):
    return [_num(x) for x in re.findall(NUM, r)]


def _pretty(r):
    r = re.sub(r'\s*(?:–|-|—|to)\s*', '–', r.strip())
    for k, v in FRAC.items():
        r = r.replace('+' + k, v)
    r = re.sub(r'(\d+)\+(\d+)⁄(\d+)', lambda m: f'{int(m[1]) + int(m[2]) / int(m[3]):.2f}'.rstrip('0').rstrip('.'), r)
    r = re.sub(r'(\d+)⁄(\d+)', lambda m: f'{int(m[1]) / int(m[2]):.2f}'.rstrip('0').rstrip('.'), r)
    return r


def _fmt(rng, unit, conv, before):
    unit = {'centimetres': 'cm', 'centimeters': 'cm', 'millimetres': 'mm', 'millimeters': 'mm', 'metres': 'm',
            'meters': 'm', 'grams': 'g', 'grammes': 'g', 'kilograms': 'kg'}.get(unit, unit)
    s = f'{_pretty(rng)} {unit}'
    ends = _nums(conv or '')     # "7.4–9.8 g (0.3–0.3 oz)": a converted range rounded to one number says nothing
    if (conv and re.search(r'\d', conv) and re.search(r'\b(in|ft|oz|lb)\b', conv) and len(conv) < 32
            and not (len(ends) == 2 and ends[0] == ends[1] and len(set(_nums(rng))) == 2)):
        s += f' ({_pretty(conv)})'
    if re.search(ABOUT, before, re.I):
        s = 'about ' + s
    return s


def _to_cm(v, unit):
    return v / 10 if unit.startswith('mm') or unit.startswith('milli') else v * 100 if unit in ('m', 'metres', 'meters') else v


def _to_g(v, unit):
    return v * 1000 if unit.startswith('k') else v


# "14 in (35.6 cm)" reads as "35.6 cm (14 in)", so the rules below only ever meet metric-first figures
IMPERIAL_FIRST = (rf'({RANGE})\s*(in|inches|ft|feet|oz|ounces|lb|lbs|pounds)\b\.?\s*'
                  rf'\(\s*({RANGE})\s*(cm|mm|m|g|kg|centimetres|centimeters|grams)\b\s*\)')
SHORT = {'inches': 'in', 'feet': 'ft', 'ounces': 'oz', 'lbs': 'lb', 'pounds': 'lb'}


def metric_first(s):
    return re.sub(IMPERIAL_FIRST, lambda m: f'{m[3]} {m[4]} ({m[1]} {SHORT.get(m[2], m[2])})', s)


def sentences(text):
    text = metric_first(text)
    m = re.search(r'\n==+\s*(Description|Identification|Appearance|Morphology)\s*==+\n', text)
    parts = [text[m.end():], text[:m.start()]] if m else [text]
    out = []
    for p in parts:
        p = re.sub(r'\n==+[^=\n]+==+\n', '\n', p)
        out += [s.strip() for s in re.split(r'(?<=[.;])\s+(?=[A-Z])|\n', p) if s.strip()]
    return out


# the figure is the bird's length when it reads "... 20 cm long", "measures 20 cm" or "is about 20 cm long"
LONG_AFTER = (r'\s*(\([^)]*\)\s*)?(long|in (total |overall |body )?length|from bill|from beak|from the tip|'
              r'from (the )?(tip of the )?(bill|beak|head))')
LENGTH_BEFORE = (r'(body length|total length|overall length|length of|measures|measuring|long,? at|in length|'
                 r'\blength (can |may )?(vary|varies|ranges?|is|from)( from| between)?|\blength:)'
                 r'\s*(about|around|approximately|roughly|up to)?\s*$')
IS_BEFORE = r'\b(is|are)\s+(about|around|approximately|roughly|typically|usually|generally)?\s*$'


# a sentence about one of these ("the nest is made of sticks up to 150 cm long") never gives the bird's length
NOT_THE_BIRD = r'\b(nests?|insects?|prey|eggs?|feathers?|crests?|plumes?|streamers?|sticks|burrows?|tunnels?)\b'


def length(sents):
    """(the bird's length as written, its value(s) in cm), or (None, None)."""
    for s in sents:
        for m in re.finditer(QTY_L, s):
            before, after = s[max(0, m.start() - 60):m.start()], s[m.end():m.end() + 25]
            # "head-to-tail length" is the bird's; "wing and tail length are 9.7 cm and 9.8 cm" is not
            lead = re.sub(r'head[- ]to[- ]tail|head and body|bill[- ]to[- ]tail|beak[- ]to[- ]tail', '', before.lower())
            if (re.search(PARTS, lead[-30:]) or re.search(r'wing\s?span|span', lead[-30:])
                    or re.search(PARTS + r's?( and \w+)? (length|lengths)\b', lead)
                    or re.search(NOT_THE_BIRD, s[:m.start()], re.I)):
                continue
            ok = (re.match(LONG_AFTER, after) or re.search(LENGTH_BEFORE, before, re.I)
                  or re.search(IS_BEFORE, before) and re.match(r'\s*(\([^)]*\)\s*)?long', after))
            if not ok or re.match(r'\s*(\([^)]*\)\s*)?(long|in length)?\s*(tail|wing|bill|beak)', after):
                continue
            v = [_to_cm(x, m.group(2)) for x in _nums(m.group(1))]
            if v and 6 <= min(v) and max(v) <= 200 and max(v) < 3 * min(v):
                return _fmt(m.group(1), m.group(2), m.group(3), before), v
    return None, None


def wingspan(sents, L):
    for s in sents:
        for w in re.finditer(r'wing\s?-?span', s, re.I):
            m = re.search(QTY_L, s[w.end():w.end() + 80])
            if m and _span_ok(m, L):
                return _fmt(m.group(1), m.group(2), m.group(3), s[w.end():w.end() + m.start()])
        # "... and 78–85 cm (31–33 in) wingspan", "from 120–155 cm in wingspan"
        for m in re.finditer(QTY_L + r'\s*(in |of )?(a )?wing\s?-?span', s, re.I):
            if _span_ok(m, L):
                return _fmt(m.group(1), m.group(2), m.group(3), s[max(0, m.start() - 30):m.start()])
    return None


def _span_ok(m, L):
    v = [_to_cm(x, m.group(2)) for x in _nums(m.group(1))]
    return v and 8 <= min(v) and max(v) <= 380 and max(v) < 3 * min(v) and (not L or min(v) >= 0.9 * min(L))


def weight(sents):
    for s in sents:
        if re.search(r'\b(record|exceptional\w*|unusual\w*|heaviest)\b', s, re.I):   # not the usual bird
            continue
        for k in re.finditer(r'\b(weigh\w*|mass|body mass|in weight)\b', s, re.I):
            # the figure follows "weighs" or "mass"; it can also come before "in weight" ("550–1600 g in weight")
            win = s[max(0, k.start() - 50):k.end() + 70] if k[1].lower() == 'in weight' else s[k.start():k.end() + 70]
            for m in re.finditer(QTY_W, win):
                pre = win[max(0, m.start() - 30):m.start()].lower()
                if re.search(r'(egg|chick|nestling|clutch|hatchling|young|juvenile|fledg)',
                             s[max(0, k.start() - 50):k.end() + 70].lower()):
                    break
                v = [_to_g(x, m.group(2)) for x in _nums(m.group(1))]
                if v and 2 <= min(v) and max(v) <= 20000 and max(v) < 4 * min(v):
                    return _fmt(m.group(1), m.group(2), m.group(3), pre)
    # no "weighs": grams in a sentence about the adult bird ("30 cm long and 165 g", "males are around 678 grams")
    for s in sents:
        if re.search(NOT_ADULT_MASS, s, re.I):
            continue
        for m in re.finditer(QTY_W, s):
            v = [_to_g(x, m.group(2)) for x in _nums(m.group(1))]
            if v and 2 <= min(v) and max(v) <= 20000 and max(v) < 4 * min(v):
                return _fmt(m.group(1), m.group(2), m.group(3), s[max(0, m.start() - 30):m.start()])
    return None


NOT_ADULT_MASS = (r'(egg|chick|nestling|clutch|hatch|young|juvenile|fledg|prey|food|eat|feed|forag|consum|daily|per day|'
                  r'seed|fruit|insect|fish|nectar|carr|load|meal|\brecord\b|exceptional|unusual|heavier|lighter|stomach|testes|brain|heart|liver|muscle|fat\b|gain|lose|loss)')


def sizes(text):
    ss = sentences(text)
    ln, L = length(ss)
    return {'length': ln, 'wingspan': wingspan(ss, L), 'weight': weight(ss)}


# ---------------------------------------------------------------- wikitext -> plain text
def _round(v, unit):
    if unit in ('in', 'ft'):
        d = 1 if v < 10 else 0
    elif unit == 'oz':
        d = 2 if v < 1 else 1 if v < 10 else 0
    else:
        d = 1
    s = f'{v:.{d}f}'
    return s.rstrip('0').rstrip('.') if '.' in s else s


TO = {'cm': ('in', 1 / 2.54), 'mm': ('in', 1 / 25.4), 'm': ('ft', 3.28084), 'g': ('oz', 1 / 28.3495),
      'kg': ('lb', 2.20462), 'in': ('cm', 2.54), 'oz': ('g', 28.3495), 'lb': ('kg', 0.453592), 'ft': ('m', 0.3048)}


def _convert(m):
    a = [x.strip() for x in m.group(1).split('|')]
    a = [x for x in a if '=' not in x]
    nums, seps, unit = [], [], None
    # a range may come as one argument: {{cvt|5.5–7.1|in|cm}}
    rng = r'\s*(–|-|&ndash;)\s*'
    a = [y for x in a for y in (re.split(rng, x) if re.fullmatch(rf'[\d.]+{rng}[\d.]+', x) else [x])]
    for x in a:
        if re.fullmatch(r'\d+(\.\d+)?', x):
            nums.append(x)
        elif x in ('-', '–', 'to', 'and', 'or', '&ndash;', 'to(-)'):
            seps.append(x)
        elif unit is None and x in TO:
            unit = x
            break
        else:
            return ''
    if not nums or not unit:
        return ''
    nums = nums[:2]
    ou, k = TO[unit]
    a1 = '–'.join(nums)
    a2 = '–'.join(_round(float(n) * k, ou) for n in nums)
    return f'{a1} {unit} ({a2} {ou})'


def wikitext_to_text(t):
    t = re.sub(r'<!--.*?-->', '', t, flags=re.S)
    t = re.sub(r'<ref[^>/]*/>', '', t)
    t = re.sub(r'<ref[^>]*>.*?</ref>', '', t, flags=re.S)
    t = re.sub(r'\{\{\s*(?:convert|cvt)\s*\|([^{}]*)\}\}', _convert, t, flags=re.I)
    t = re.sub(r'\{\{\s*(?:frac)\s*\|(\d+)\|(\d+)\|(\d+)\}\}', r'\1+\2⁄\3', t, flags=re.I)
    for _ in range(4):
        t = re.sub(r'\{\{[^{}]*\}\}', '', t)
    t = re.sub(r'\{\|.*?\|\}', '', t, flags=re.S)
    t = re.sub(r'\[\[(?:File|Image):[^\[\]]*(?:\[\[[^\]]*\]\][^\[\]]*)*\]\]', '', t)
    t = re.sub(r'\[\[(?:[^|\]]*\|)?([^\]]*)\]\]', r'\1', t)
    t = re.sub(r"'{2,}", '', t)
    t = re.sub(r'<[^>]+>', '', t)
    t = t.replace('&nbsp;', ' ').replace('&ndash;', '–')
    return t


# ---------------------------------------------------------------- what the journal shows
def _metric_num(v, unit):
    d = 1 if unit == 'cm' or v < 10 else 0
    t = f'{v:.{d}f}'
    return t.rstrip('0').rstrip('.') if '.' in t else t


def metric(text, unit):
    """A copied figure in plain cm or g, for the journal's one-line sizes: 'about 10.6 kg (23 lb)' -> '~10600 g'."""
    if not text:
        return text
    t = re.sub(r'\s*\([^()]*\)', '', text).strip()
    m = re.fullmatch(rf'(about )?({RANGE})\s*(mm|cm|m|g|kg)', t)
    if not m:
        return t
    k = {'mm': 0.1, 'cm': 1, 'm': 100, 'g': 1, 'kg': 1000}[m[3]]
    v = list(dict.fromkeys(_metric_num(x * k, unit) for x in _nums(m[2])))
    return ('~' if m[1] else '') + '–'.join(v) + ' ' + unit
