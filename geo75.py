"""7.5 (the owner, 2 Dec 2026 23:06 and 23:08): "Use users research setting to write their introduction, and literature review
in the form that focuses on worldwide studies (2 paragraphs), continent (1), the part of the continent that the study is done
(1), country (1), place (1)."

Where a study is done, told apart level by level from what the person wrote (their setting and their country): the
country, its continent and the part of the continent it is in (the United Nations' M49 geoscheme, in the words people use:
"West Africa", "East Africa", "Southeast Asia"…), and the place itself (the setting without its country). A table, not a
guess: a country the table doesn't know is left as the person wrote it, with no continent or part made up for it.
Pure Python, no network. Tests: tests/test_geo75.py."""
import re
import unicodedata

# ---------------------------------------------------------------- the parts of each continent (UN M49, in common words)
# continent, part: [countries]. A country's first name is how it is written; the others are other names people use.
_TABLE = {
    ("Africa", "North Africa"): [
        "Algeria", "Egypt", "Libya", "Morocco", "Sudan", "Tunisia", "Western Sahara"],
    ("Africa", "East Africa"): [
        "Burundi", "Comoros", "Djibouti", "Eritrea", "Ethiopia", "Kenya", "Madagascar", "Malawi", "Mauritius", "Mozambique",
        "Rwanda", "Seychelles", "Somalia", "South Sudan", "Uganda", "Tanzania|United Republic of Tanzania", "Zambia", "Zimbabwe",
        "Réunion|Reunion", "Mayotte"],
    ("Africa", "Central Africa"): [
        "Angola", "Cameroon", "Central African Republic", "Chad", "the Republic of the Congo|Republic of the Congo|Republic of Congo|Congo-Brazzaville|Congo Brazzaville",
        "the Democratic Republic of the Congo|Democratic Republic of the Congo|Democratic Republic of Congo|DR Congo|DRC|Congo-Kinshasa|Congo Kinshasa",
        "Equatorial Guinea", "Gabon", "São Tomé and Príncipe|Sao Tome and Principe"],
    ("Africa", "Southern Africa"): [
        "Botswana", "Eswatini|Swaziland", "Lesotho", "Namibia", "South Africa"],
    ("Africa", "West Africa"): [
        "Benin", "Burkina Faso", "Cabo Verde|Cape Verde", "Côte d'Ivoire|Cote d'Ivoire|Côte d’Ivoire|Cote d’Ivoire|Ivory Coast",
        "The Gambia|Gambia", "Ghana", "Guinea", "Guinea-Bissau|Guinea Bissau", "Liberia", "Mali", "Mauritania", "Niger", "Nigeria",
        "Senegal", "Sierra Leone", "Togo", "Saint Helena"],
    ("Asia", "Central Asia"): [
        "Kazakhstan", "Kyrgyzstan", "Tajikistan", "Turkmenistan", "Uzbekistan"],
    ("Asia", "East Asia"): [
        "China|People's Republic of China|PRC", "Hong Kong", "Macao|Macau", "Japan", "Mongolia",
        "North Korea|Democratic People's Republic of Korea|DPRK", "South Korea|Republic of Korea", "Taiwan"],
    ("Asia", "Southeast Asia"): [
        "Brunei|Brunei Darussalam", "Cambodia", "Indonesia", "Laos|Lao PDR|Lao People's Democratic Republic", "Malaysia",
        "Myanmar|Burma", "the Philippines|Philippines", "Singapore", "Thailand", "Timor-Leste|East Timor", "Vietnam|Viet Nam"],
    ("Asia", "South Asia"): [
        "Afghanistan", "Bangladesh", "Bhutan", "India", "Iran|Islamic Republic of Iran", "the Maldives|Maldives", "Nepal", "Pakistan",
        "Sri Lanka"],
    ("Asia", "Western Asia"): [
        "Armenia", "Azerbaijan", "Bahrain", "Cyprus", "Georgia", "Iraq", "Israel", "Jordan", "Kuwait", "Lebanon", "Oman", "Qatar",
        "Saudi Arabia|KSA", "Palestine|State of Palestine|Gaza|West Bank", "Syria|Syrian Arab Republic", "Turkey|Türkiye|Turkiye",
        "the United Arab Emirates|United Arab Emirates|UAE", "Yemen"],
    ("Europe", "Eastern Europe"): [
        "Belarus", "Bulgaria", "Czechia|Czech Republic", "Hungary", "Poland", "Moldova|Republic of Moldova", "Romania",
        "Russia|Russian Federation", "Slovakia", "Ukraine"],
    ("Europe", "Northern Europe"): [
        "Denmark", "Estonia", "Finland", "Iceland", "Ireland|Republic of Ireland", "Latvia", "Lithuania", "Norway", "Sweden",
        "the United Kingdom|United Kingdom|UK|U.K.|Great Britain|Britain|England|Scotland|Wales|Northern Ireland"],
    ("Europe", "Southern Europe"): [
        "Albania", "Andorra", "Bosnia and Herzegovina", "Croatia", "Greece", "Italy", "Kosovo", "Malta", "Montenegro",
        "North Macedonia|Macedonia", "Portugal", "San Marino", "Serbia", "Slovenia", "Spain", "Vatican City|Holy See"],
    ("Europe", "Western Europe"): [
        "Austria", "Belgium", "France", "Germany", "Liechtenstein", "Luxembourg", "Monaco", "the Netherlands|Netherlands|Holland",
        "Switzerland"],
    ("North America", "North America"): [
        "Canada", "the United States|United States|United States of America|USA|U.S.A.|U.S.|US", "Bermuda", "Greenland"],
    ("North America", "Central America"): [
        "Belize", "Costa Rica", "El Salvador", "Guatemala", "Honduras", "Mexico", "Nicaragua", "Panama"],
    ("North America", "the Caribbean"): [
        "Antigua and Barbuda", "The Bahamas|Bahamas", "Barbados", "Cuba", "Dominica", "the Dominican Republic|Dominican Republic",
        "Grenada", "Haiti", "Jamaica", "Saint Kitts and Nevis|St Kitts and Nevis", "Saint Lucia|St Lucia",
        "Saint Vincent and the Grenadines|St Vincent and the Grenadines", "Trinidad and Tobago", "Puerto Rico"],
    ("South America", "South America"): [
        "Argentina", "Bolivia", "Brazil", "Chile", "Colombia", "Ecuador", "Guyana", "Paraguay", "Peru", "Suriname", "Uruguay",
        "Venezuela"],
    ("Oceania", "Australia and New Zealand"): [
        "Australia", "New Zealand"],
    ("Oceania", "the Pacific Islands"): [
        "Fiji", "Papua New Guinea", "the Solomon Islands|Solomon Islands", "Vanuatu", "Kiribati", "the Marshall Islands|Marshall Islands",
        "Micronesia|Federated States of Micronesia", "Nauru", "Palau", "Samoa", "Tonga", "Tuvalu"],
}
# cities, so that a setting or a paper that names only its city has its country ("three schools in Accra"); a city that is
# also another country's town or an everyday word is left out (a short one counts only with its capital: "Ho", "Wa")
_CITIES = {
    "Ghana": "Accra|Kumasi|Tamale|Cape Coast|Takoradi|Sekondi|Sekondi-Takoradi|Koforidua|Sunyani|Bolgatanga|Ho|Wa|Techiman|Tema|Obuasi|Winneba|Kasoa|Nkawkaw|Yendi|Damongo|Nalerigu|Goaso|Dambai|Sefwi Wiawso",
    "Nigeria": "Lagos|Abuja|Kano|Ibadan|Port Harcourt|Enugu|Kaduna|Benin City|Jos|Ilorin|Zaria|Maiduguri|Calabar|Owerri|Abeokuta|Sokoto|Onitsha|Uyo|Akure|Osogbo|Ile-Ife|Nnewi|Awka|Yola|Makurdi|Bauchi|Gombe|Lokoja|Asaba|Warri|Ogbomosho",
    "Kenya": "Nairobi|Mombasa|Kisumu|Nakuru|Eldoret|Thika|Machakos|Kakamega|Meru|Kericho",
    "Uganda": "Kampala|Gulu|Mbarara|Jinja|Mbale|Lira|Fort Portal",
    "Tanzania": "Dar es Salaam|Dodoma|Arusha|Mwanza|Moshi|Zanzibar|Mbeya|Tanga|Morogoro",
    "Ethiopia": "Addis Ababa|Gondar|Jimma|Mekelle|Bahir Dar|Hawassa|Dessie|Harar|Adama|Dire Dawa|Debre Markos|Debre Tabor|Arba Minch|Wolaita Sodo|Debre Berhan|Gambella",
    "South Africa": "Johannesburg|Cape Town|Pretoria|Durban|Soweto|Port Elizabeth|Gqeberha|Bloemfontein|East London|Pietermaritzburg|Polokwane|Mthatha",
    "Zambia": "Lusaka|Ndola|Kitwe|Livingstone",
    "Zimbabwe": "Harare|Bulawayo|Mutare|Gweru",
    "Malawi": "Lilongwe|Blantyre|Zomba|Mzuzu",
    "Rwanda": "Kigali|Huye|Musanze",
    "Cameroon": "Yaoundé|Yaounde|Douala|Buea|Bamenda|Limbe",
    "Senegal": "Dakar|Thiès|Saint-Louis",
    "Côte d'Ivoire": "Abidjan|Yamoussoukro|Bouaké",
    "Mali": "Bamako", "Burkina Faso": "Ouagadougou|Bobo-Dioulasso", "Niger": "Niamey", "Togo": "Lomé|Lome|Kara",
    "Benin": "Cotonou|Porto-Novo|Parakou", "Sierra Leone": "Freetown|Bo|Kenema", "Liberia": "Monrovia", "Guinea": "Conakry",
    "The Gambia": "Banjul|Serekunda", "Egypt": "Cairo|Alexandria|Giza|Mansoura|Assiut", "Morocco": "Rabat|Casablanca|Marrakesh|Fez",
    "Algeria": "Algiers|Oran", "Tunisia": "Tunis|Sfax", "Sudan": "Khartoum|Omdurman", "Somalia": "Mogadishu|Hargeisa",
    "Mozambique": "Maputo|Beira", "Angola": "Luanda", "the Democratic Republic of the Congo": "Kinshasa|Lubumbashi|Goma|Bukavu",
    "Botswana": "Gaborone|Francistown", "Namibia": "Windhoek", "Lesotho": "Maseru", "Eswatini": "Mbabane", "Madagascar": "Antananarivo",
    "the United Kingdom": "London|Manchester|Birmingham|Glasgow|Edinburgh|Liverpool|Leeds|Bristol|Cardiff|Belfast|Sheffield|Nottingham",
    "France": "Paris|Marseille|Lyon", "Germany": "Berlin|Munich|Hamburg|Frankfurt|Cologne", "Spain": "Madrid|Barcelona|Valencia|Seville",
    "Italy": "Rome|Milan|Naples|Turin", "the Netherlands": "Amsterdam|Rotterdam|Utrecht", "Belgium": "Brussels|Antwerp|Ghent",
    "China": "Beijing|Shanghai|Guangzhou|Shenzhen|Wuhan|Chengdu|Chongqing|Nanjing|Hangzhou|Xi'an", "Japan": "Tokyo|Osaka|Kyoto|Nagoya",
    "South Korea": "Seoul|Busan|Daegu", "India": "Delhi|New Delhi|Mumbai|Kolkata|Chennai|Bengaluru|Bangalore|Hyderabad|Pune|Ahmedabad",
    "Pakistan": "Karachi|Lahore|Islamabad|Rawalpindi|Peshawar|Faisalabad", "Bangladesh": "Dhaka|Chittagong|Chattogram",
    "Nepal": "Kathmandu|Pokhara", "Sri Lanka": "Colombo|Kandy", "Indonesia": "Jakarta|Surabaya|Bandung|Yogyakarta",
    "the Philippines": "Manila|Quezon City|Cebu|Davao", "Thailand": "Bangkok|Chiang Mai", "Vietnam": "Hanoi|Ho Chi Minh City",
    "Malaysia": "Kuala Lumpur", "Iran": "Tehran|Mashhad|Isfahan|Shiraz|Tabriz", "Saudi Arabia": "Riyadh|Jeddah|Mecca|Medina|Dammam",
    "Turkey": "Istanbul|Ankara|Izmir", "the United Arab Emirates": "Dubai|Abu Dhabi", "Australia": "Sydney|Melbourne|Brisbane|Perth|Adelaide",
    "Canada": "Toronto|Montreal|Vancouver|Ottawa|Calgary", "the United States": "New York|Los Angeles|Chicago|Houston|Philadelphia|Boston|Seattle|San Francisco",
    "Mexico": "Mexico City|Guadalajara|Monterrey", "Brazil": "São Paulo|Sao Paulo|Rio de Janeiro|Brasília|Salvador|Belo Horizonte",
    "Argentina": "Buenos Aires|Córdoba", "Colombia": "Bogotá|Bogota|Medellín|Medellin|Cali", "Peru": "Lima", "Chile": "Santiago de Chile",
}
CITIES = {}                                         # the lower-case city -> its country's name as the table writes it
_CITY_CAPS = set()                                  # cities that count only with a capital (short, or an everyday word)
for _country, _names in _CITIES.items():
    for _c in _names.split("|"):
        CITIES[_c.lower()] = _country
        if len(_c) <= 3 or _c.lower() in {"bo", "ho", "wa", "kara", "meru", "limbe", "salvador", "medina", "perth", "reading"}:
            _CITY_CAPS.add(_c.lower())
_CITY_NAMES = sorted(CITIES, key=len, reverse=True)
# the parts of a continent people name by themselves, and the wider names some studies use (a study can be "in sub-Saharan
# Africa": that is not a part of the continent the table can place a country in by itself, so it is only recognised)
PARTS = {}
COUNTRIES = {}          # the lower-cased name (any of its names, without "the") -> (its name, continent, part)
for (continent, part), names in _TABLE.items():
    PARTS[part.lower().replace("the ", "", 1)] = (part, continent)
    for row in names:
        alts = row.split("|")
        main = alts[0]
        for a in alts:
            COUNTRIES[re.sub(r"^the\s+", "", a.strip(), flags=re.I).lower()] = (main, continent, part)
CONTINENTS = {"africa": "Africa", "asia": "Asia", "europe": "Europe", "north america": "North America", "south america": "South America",
              "oceania": "Oceania", "latin america": "Latin America", "the americas": "the Americas", "americas": "the Americas"}
WIDER = {"sub-saharan africa": ("sub-Saharan Africa", "Africa"), "subsaharan africa": ("sub-Saharan Africa", "Africa"),
         "sub saharan africa": ("sub-Saharan Africa", "Africa"), "the middle east": ("the Middle East", "Asia"), "middle east": ("the Middle East", "Asia"),
         "latin america and the caribbean": ("Latin America and the Caribbean", "the Americas"), "the gulf": ("the Gulf", "Asia")}
# names that are words too: only taken as the country when written with a capital and not inside a longer name
_SHORT = {"us", "uk", "drc", "ksa", "uae", "prc", "dprk"}
_NAMES = sorted(COUNTRIES, key=len, reverse=True)


def _plain(s):
    s = unicodedata.normalize("NFKC", str(s or "")).replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", s).strip()


def _find_country(text):
    """The country a setting names, and where its name stands: (name, continent, part, start, end), or None. When it names
    several (a US state that is also a country, "Atlanta, Georgia, United States"), the one written last, as in an address."""
    t = _plain(text)
    if not t:
        return None
    low = t.lower()
    best = None
    taken = []
    for name in _NAMES:
        for m in re.finditer(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", low):
            a, b = m.span()
            if any(a < y and x < b for x, y in taken):
                continue                                   # inside a longer name already found ("Guinea" in "Papua New Guinea")
            if name in _SHORT and not t[a:b].isupper():
                continue                                   # "us" in a sentence is not the United States
            if name == "georgia" and re.search(r"(?<![\w-])(?:united states|usa|u\.s\.a?\.?|us)(?![\w-])", low):
                continue                                   # the US state
            if name in ("jordan", "chad", "niger", "guinea", "dominica", "turkey") and not t[a].isupper():
                continue                                   # a word written small is not the country
            taken.append((a, b))
            main, continent, part = COUNTRIES[name]
            if best is None or b > best[4]:
                best = (main, continent, part, a, b)
    return best


def _strip_country(setting, span):
    """The place: the setting without its country's name (and the comma or "in" before it)."""
    t = _plain(setting)
    a, b = span
    left, right = t[:a].rstrip(), t[b:].strip(" ,.;")
    left = re.sub(r"(?:,|\bin|\bof)\s*$", "", left, flags=re.I).strip(" ,;")
    left = re.sub(r"\s*\bthe\s*$", "", left, flags=re.I).strip(" ,;")
    place = (left + (", " + right if right else "")).strip(" ,;")
    return place


def levels(setting="", country="", part="", continent=""):
    """From the widest to the narrowest: {"world": "the world", "continent", "part", "country", "place", "known": bool}.
    setting: the person's own words for where the study is done ("Tamale Teaching Hospital, Northern Region, Ghana");
    country, part, continent: what the person (or the plan) gave for them. A country the table knows sets its continent
    and its part, whatever was given; one it doesn't know is kept as written, its continent and part only as given."""
    setting, country, part, continent = _plain(setting), _plain(country), _plain(part), _plain(continent)
    out = {"world": "the world", "continent": "", "part": "", "country": "", "place": "", "known": False}
    hit = _find_country(country) if country else None
    in_setting = _find_country(setting) if setting else None
    if hit is None and in_setting is not None:
        hit = in_setting
    if hit is None and not country and setting:
        city = _find_city(setting)                     # "three schools in Accra": Accra is in Ghana
        if city is not None:
            main = city
            c = COUNTRIES[re.sub(r"^the\s+", "", main, flags=re.I).lower()]
            out["country"], out["continent"], out["part"], out["known"] = c[0], c[1], c[2], True
            out["place"] = setting
            hit = False
    if hit:
        out["country"], out["continent"], out["part"], out["known"] = hit[0], hit[1], hit[2], True
        out["place"] = _strip_country(setting, in_setting[3:5]) if (in_setting is not None and in_setting[0] == hit[0]) else setting
    elif hit is None:
        out["country"] = country
        out["place"] = setting if setting.lower() != country.lower() else ""
        p = part.lower().replace("the ", "", 1)
        if p in PARTS:
            out["part"], out["continent"] = PARTS[p]
        elif p in WIDER:
            out["part"], out["continent"] = WIDER[p]
        elif part:
            out["part"] = part
        c = continent.lower()
        if not out["continent"] and c in CONTINENTS:
            out["continent"] = CONTINENTS[c]
        # a setting that names only a part of a continent ("rural West Africa") or a continent
        if not out["part"] and not out["country"]:
            low = setting.lower()
            for k in sorted(list(PARTS) + list(WIDER), key=len, reverse=True):
                if re.search(r"(?<![\w-])" + re.escape(k) + r"(?![\w-])", low):
                    out["part"], out["continent"] = PARTS[k] if k in PARTS else WIDER[k]
                    break
            if not out["continent"]:
                for k in sorted(CONTINENTS, key=len, reverse=True):
                    if re.search(r"(?<![\w-])" + re.escape(k) + r"(?![\w-])", low):
                        out["continent"] = CONTINENTS[k]
                        break
    # a part that is the whole continent's name ("North America" in North America) says nothing more: left out
    if out["part"] and out["continent"] and out["part"].lower() == out["continent"].lower():
        out["part"] = ""
    # a place that is no more than the country's or the part's name is no place of its own; nor a word left alone ("in")
    pl = re.sub(r"^(?:in|at|of|the|from|within|across)\b\s*", "", out["place"], flags=re.I).strip(" ,.;")
    pl = re.sub(r"^(?:in|at|of|the|from|within|across)\b\s*", "", pl, flags=re.I).strip(" ,.;")
    out["place"] = pl if re.search(r"[A-Za-zÀ-ÿ]{2}", pl) else ""
    named = {x.lower() for x in (out["country"], out["part"], out["continent"]) if x}
    if out["place"] and (out["place"].lower().strip(" .") in named
                         or (not out["country"] and any(n and n in out["place"].lower() for n in named))):
        out["place"] = ""
    return out


def funnel(lv):
    """The levels the writing goes through, widest first, each [key, how it is named, paragraphs]: the world (two), the
    continent, its part, the country, the place (one each). A level nobody gave is left out (never made up)."""
    rows = [["world", "the world", 2]]
    for key in ("continent", "part", "country", "place"):
        if lv.get(key):
            rows.append([key, lv[key], 1])
    return rows


def describe(lv):
    """One line for a person: "the world → Africa → West Africa → Ghana → Tamale Teaching Hospital"."""
    return " → ".join(name for _, name, _ in funnel(lv))


def _find_city(text):
    """The country of the city a text names (the longest name first), or None."""
    t = _plain(text)
    low = t.lower()
    for name in _CITY_NAMES:
        m = re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", low)
        if not m:
            continue
        if name in _CITY_CAPS and not t[m.start()].isupper():
            continue
        return CITIES[name]
    return None


# the words of a setting that name no particular place ("Teaching Hospital", "Northern", "Region")
_GENERIC = set("""teaching hospital hospitals university universities college colleges school schools senior junior high basic
primary secondary tertiary nursing midwifery training health sciences science institute polytechnic technical clinic clinics
polyclinic centre center centres centers municipality municipal metropolis metropolitan district districts region regions
regional state province county city town village villages community communities rural urban peri-urban selected some three
two four five several public private government mission faith-based catholic christian islamic presbyterian methodist
anglican baptist adventist northern southern eastern western central upper lower north south east west greater new old
the of in at and a an for among within area areas zone zones campus campuses department departments faculty ward wards
unit units facility facilities general specialist regional referral military police prison prisons market markets
church churches mosque mosques households household""".split())


def place_keys(lv):
    """The words that name the study's own place, to find it in a paper: "Tamale Teaching Hospital, Northern Region" gives
    ["Tamale", "Northern Region"] (a part of the place with no word of its own counts whole)."""
    place = _plain(lv.get("place") or "")
    if not place:
        return []
    keys = []
    for chunk in re.split(r",|;|\(|\)|\bin\b|\bat\b|\bof\b", place):
        words = re.findall(r"[A-Za-zÀ-ÿ'’-]+", chunk)
        own = [w for w in words if w[:1].isupper() and w.lower() not in _GENERIC and (len(w) >= 3 or w.lower() in CITIES)]
        if own:
            keys.extend(w for w in own if w not in keys)
        else:
            caps = [w for w in words if w[:1].isupper()]
            phrase = " ".join(caps)
            if len(caps) >= 2 and phrase not in keys:
                keys.append(phrase)
    named = {x.lower() for x in (lv.get("country"), lv.get("part"), lv.get("continent")) if x}
    return [k for k in keys if k.lower() not in named and k.lower() not in COUNTRIES][:4]


def _region_entry(name):
    """A region valid65 or a paper names -> ("part", part, continent) | ("continent", continent) | None."""
    n = name.lower().replace("south-east asia", "southeast asia").replace("the ", "", 1) if name else ""
    if n in PARTS:
        part, cont = PARTS[n]
        return ("continent", cont) if part.lower() == cont.lower() else ("part", part, cont)
    if n in ("scandinavia",):
        return ("part", "Northern Europe", "Europe")
    if n in ("sahel",):
        return ("part", "the Sahel", "Africa")
    w = WIDER.get(n) or WIDER.get("the " + n)
    if w:
        return ("part", w[0], w[1])
    c = CONTINENTS.get(n) or CONTINENTS.get("the " + n)
    if c:
        return ("continent", c)
    return None


_WORLD_WORDS = re.compile(r"\b(?:global(?:ly)?|world-?wide|worldwide|across\s+the\s+world|around\s+the\s+world|in\s+the\s+world|"
                          r"(?:\d+|many|several|multiple|various)\s+countries|multi-?country|multi-?national|cross-?national|"
                          r"international(?:ly)?|low-\s*and\s+middle-income\s+countries|LMICs?)\b", re.I)


def mentions(text):
    """Where a text says something was done: {"countries": [names], "parts": [(part, continent)], "continents": [names],
    "world": bool}, read with valid65's names (demonyms too: "Ghanaian students" is Ghana) and this module's cities."""
    import valid65 as _v65
    out = {"countries": [], "parts": [], "continents": [], "world": bool(_WORLD_WORDS.search(str(text or "")))}
    for name in _v65.places(text):
        n = name.lower()
        if n == "congo":
            n = "the democratic republic of the congo"
        if n in ("korea",):
            n = "south korea"
        key = re.sub(r"^the\s+", "", n)
        if key in COUNTRIES:
            c = COUNTRIES[key][0]
            if c not in out["countries"]:
                out["countries"].append(c)
            continue
        if n in CITIES:
            c = CITIES[n]
            if c not in out["countries"]:
                out["countries"].append(c)
            continue
        r = _region_entry(n)
        if r and r[0] == "part" and (r[1], r[2]) not in out["parts"]:
            out["parts"].append((r[1], r[2]))
        elif r and r[0] == "continent" and r[1] not in out["continents"]:
            out["continents"].append(r[1])
    return out


def _country_row(name):
    return COUNTRIES.get(re.sub(r"^the\s+", "", str(name or ""), flags=re.I).lower())


LEVEL_ORDER = ("world", "continent", "part", "country", "place")


def paper_level(title, own_text, lv):
    """Where a paper's own study was done, as one of the writing's levels for THIS study (lv from levels()):
    ("place" | "country" | "part" | "continent" | "world" | "unknown", where in words). The title first, then the
    paper's sentences about its own study (never its background, which may name the world or other countries)."""
    keys = place_keys(lv)
    hits = None
    for text in (title, own_text):
        m = mentions(text)
        if m["countries"] or m["parts"] or m["continents"] or m["world"]:
            hits = m
            break
    both = " ".join((str(title or ""), str(own_text or "")))
    found = [k for k in keys if re.search(r"(?<![\w-])" + re.escape(k) + r"(?![\w-])", both)]
    at_place = bool(found)
    here = ", ".join(x for x in (found[0] if found else "", lv.get("country") or "") if x)
    if hits is None:
        return ("place", here) if at_place else ("unknown", "")
    cs = hits["countries"]
    if cs:
        rows = [_country_row(c) for c in cs]
        where = cs[0] if len(cs) == 1 else ("%s and %s" % (", ".join(cs[:-1]), cs[-1]) if len(cs) <= 3 else "%d countries" % len(cs))
        if lv.get("country") and cs == [lv["country"]]:
            return ("place", here) if at_place else ("country", where)
        if lv.get("part") and all(r and r[2] == lv["part"] for r in rows):
            return ("part", where)
        if lv.get("continent") and all(r and r[1] == lv["continent"] for r in rows):
            return ("continent", where)
        if not lv.get("country") and len(cs) == 1:
            return ("country", where)
        return ("world", where)
    if hits["parts"]:
        parts = hits["parts"]
        where = parts[0][0]
        if lv.get("part") and any(p == lv["part"] for p, _ in parts) and len(parts) == 1:
            return ("part", where)
        if lv.get("continent") and all(c == lv["continent"] for _, c in parts):
            return ("continent", where)
        return ("world", where)
    if hits["continents"]:
        conts = hits["continents"]
        if lv.get("continent") and conts == [lv["continent"]]:
            return ("continent", conts[0])
        return ("world", " and ".join(conts))
    return ("world", "worldwide")
