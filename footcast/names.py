"""One id per club, however each data source spells it."""
import re
import unicodedata

DROP = set("""fc cf afc bc sc ac as ss ssc us uc rc rcd cd ud sd ca sv fk gd sl ks cfc acf ogc osc hsc sco aj
1 calcio 1907 1909 1913 1919 1846 1848 1899 1900 1901 1903 1910 1963 2013 29 63 65 04 05 07 96 98
de the and & club vfb vfl tsg bsc sbv rkc pae sk""".split())

# normalised spelling -> club id. Keys are what clean() returns.
ALIASES = {
    # same club, spelled differently between seasons in openfootball
    "az": "az alkmaar", "bor monchengladbach": "borussia monchengladbach", "cambuur leeuwarden": "cambuur",
    "celta": "celta vigo", "alaves": "deportivo alaves", "es troyes": "estac troyes", "estoril": "estoril praia",
    "feyenoord": "feyenoord rotterdam", "gnk dinamo zagreb": "dinamo zagreb", "inter": "internazionale milano",
    "lazio roma": "lazio", "racing lens": "lens", "nec": "nec nijmegen",
    "olympiakos sfp": "olympiakos piraeus", "psv": "psv eindhoven", "rayo vallecano": "rayo vallecano madrid",
    "rb salzburg": "red bull salzburg", "real betis": "real betis balompie", "real sociedad": "real sociedad futbol",
    "racing santander": "real racing santander", "benfica": "sport lisboa e benfica",
    "sporting braga": "sporting clube braga", "sporting cp": "sporting clube portugal",
    "strasbourg alsace": "strasbourg", "willem ii tilburg": "willem ii",
    # football-data.co.uk short names (checked by matching dates and scores)
    "ath bilbao": "athletic", "ath madrid": "atletico madrid", "bayern munich": "bayern munchen",
    "betis": "real betis balompie", "bielefeld": "arminia bielefeld", "bordeaux": "girondins bordeaux",
    "brest": "stade brestois", "brighton": "brighton hove albion", "caen": "sm caen", "cardiff": "cardiff city",
    "chievo": "chievo verona", "clermont": "clermont foot", "coventry": "coventry city", "dijon": "dijon fco",
    "dortmund": "borussia dortmund", "ein frankfurt": "eintracht frankfurt", "espanol": "espanyol barcelona", "espanyol": "espanyol barcelona", "lask linz": "lask",
    "greuther furth": "spvgg greuther furth", "guingamp": "ea guingamp", "hamburg": "hamburger",
    "huddersfield": "huddersfield town", "hull": "hull city", "ipswich": "ipswich town",
    "la coruna": "deportivo la coruna", "leeds": "leeds united", "leicester": "leicester city",
    "leverkusen": "bayer leverkusen", "luton": "luton town", "lyon": "olympique lyonnais",
    "mgladbach": "borussia monchengladbach", "mainz": "fsv mainz", "man city": "manchester city",
    "man united": "manchester united", "marseille": "olympique marseille", "newcastle": "newcastle united",
    "nimes": "nimes olympique", "norwich": "norwich city", "nottm forest": "nottingham forest",
    "oviedo": "real oviedo", "paris sg": "paris saint germain", "reims": "stade reims", "rennes": "stade rennais",
    "santander": "real racing santander", "sociedad": "real sociedad futbol", "spal": "spal ferrara",
    "st etienne": "saint etienne", "tottenham": "tottenham hotspur", "troyes": "estac troyes",
    "valladolid": "real valladolid", "vallecano": "rayo vallecano madrid", "verona": "hellas verona",
    "west brom": "west bromwich albion", "west ham": "west ham united", "wolves": "wolverhampton wanderers",
    # FPL and FotMob spellings
    "man utd": "manchester united", "spurs": "tottenham hotspur", "psg": "paris saint germain",
    "brighton hove albion": "brighton hove albion", "athletic bilbao": "athletic", "atletico": "atletico madrid",
    "bayer 04 leverkusen": "bayer leverkusen", "sporting": "sporting clube portugal", "bodo glimt": "bodo/glimt",
    "braga": "sporting clube braga", "brugge": "brugge kv", "olympiacos": "olympiakos piraeus",
    "copenhagen": "kobenhavn", "slavia prague": "slavia praha", "sparta prague": "sparta praha",
    "qarabag": "qarabag agdam", "union st gilloise": "royale union saint gilloise", "genk": "krc genk",
    "union saint gilloise": "royale union saint gilloise", "eintracht": "eintracht frankfurt",
    "salzburg": "red bull salzburg", "crvena zvezda beograd": "crvena zvezda", "red star belgrade": "crvena zvezda",
    "shakhtar": "shakhtar donetsk", "kairat almaty": "kairat", "internazionale": "internazionale milano",
    "inter milan": "internazionale milano", "ac milan": "milan", "nottm": "nottingham forest",
    "zurich": "zurich", "club brugge": "brugge kv", "cologne": "koln", "fc koln": "koln",
    "aek athens": "aek athen", "dynamo kyiv": "dinamo kiev", "sheffield utd": "sheffield united",
}

DISPLAY = {
    "athletic": "Athletic Club", "atletico madrid": "Atlético Madrid", "bayern munchen": "Bayern Munich",
    "borussia dortmund": "Dortmund", "borussia monchengladbach": "Gladbach", "bodo/glimt": "Bodø/Glimt",
    "brighton hove albion": "Brighton", "brugge kv": "Club Brugge", "celta vigo": "Celta Vigo", "psv eindhoven": "PSV",
    "deportivo alaves": "Alavés", "deportivo la coruna": "Deportivo La Coruña", "espanyol barcelona": "Espanyol",
    "feyenoord rotterdam": "Feyenoord", "fsv mainz": "Mainz", "hamburger": "Hamburg",
    "internazionale milano": "Inter", "kobenhavn": "Copenhagen", "koln": "Köln", "malaga": "Málaga", "milan": "AC Milan",
    "leganes": "Leganés", "cadiz": "Cádiz", "almeria": "Almería", "manchester city": "Man City",
    "manchester united": "Man United", "newcastle united": "Newcastle", "olympiakos piraeus": "Olympiacos",
    "olympique lyonnais": "Lyon", "olympique marseille": "Marseille", "paris": "Paris FC",
    "paris saint germain": "PSG", "qarabag agdam": "Qarabağ", "rb leipzig": "RB Leipzig",
    "rayo vallecano madrid": "Rayo Vallecano", "real betis balompie": "Real Betis",
    "real racing santander": "Racing Santander", "real sociedad futbol": "Real Sociedad",
    "red bull salzburg": "Salzburg", "royale union saint gilloise": "Union SG",
    "sport lisboa e benfica": "Benfica", "sporting clube braga": "Braga", "sporting clube portugal": "Sporting CP",
    "stade brestois": "Brest", "stade rennais": "Rennes", "tottenham hotspur": "Tottenham",
    "west ham united": "West Ham", "wolverhampton wanderers": "Wolves", "slavia praha": "Slavia Prague",
    "sparta praha": "Sparta Prague", "leeds united": "Leeds", "ipswich town": "Ipswich", "hull city": "Hull",
    "coventry city": "Coventry", "leicester city": "Leicester", "az alkmaar": "AZ", "aek athen": "AEK Athens",
    "viktoria plzen": "Viktoria Plzeň", "krc genk": "Genk", "lask": "LASK", "fenerbahce": "Fenerbahçe", "stuttgart": "Stuttgart",
    "crvena zvezda": "Red Star Belgrade", "luton town": "Luton", "estac troyes": "Troyes",
}


def clean(name: str) -> str:
    name = re.sub(r"\s*\([A-Z]{3}\)$", "", name.strip())
    name = name.replace("ø", "o").replace("Ø", "O").replace("ə", "a").replace("ı", "i")
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    name = re.sub(r"[.'`]", "", name)
    words = [w for w in re.split(r"[\s\-]+", name) if w and w not in DROP]
    return " ".join(words) or name


def club(name: str) -> str:
    c = clean(name)
    return ALIASES.get(c, c)


def display(cid: str) -> str:
    return DISPLAY.get(cid) or " ".join(w.capitalize() if len(w) > 2 else w.upper() for w in cid.split())
