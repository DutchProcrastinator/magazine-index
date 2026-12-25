"""Languages of the collection: which ones are wanted (settings), and recognising the language of a text.

English and Dutch are always wanted; others are switched on in the settings. A language's magazines live in the folder
"! <Language>". For the check of the library's own issues see `language_check.py`.
"""
import re
import unicodedata
from collections import Counter

from . import db

BASE = ("English", "Dutch")
# name: (codes and names that archive.org uses, Tesseract model, common words without accents)
KNOWN = {
    "English": ("eng en english", "eng",
                "the and of to is that for with you this are was it on as be have from by not or at your but"),
    "Dutch": ("dut nld nl dutch", "nld",
              "de het een van en is dat met voor niet op zijn ook aan er maar naar wordt je deze uit nog bij te"),
    "Czech": ("cze ces cs czech", "ces", "a se na je v ze to s z do pro jsou ale jako by i o k jeho nebo"),
    "Danish": ("dan da danish", "dan", "og det at er en til af pa for med den ikke som der de har et jeg kan"),
    "Finnish": ("fin fi finnish", "fin", "ja on ei se etta oli joka mutta kuin niin myos ovat sen han tai kun jos"),
    "French": ("fre fra fr french", "fra",
               "le la les des et est une dans pour que qui sur pas du au avec plus ce sont vous il un de en"),
    "German": ("ger deu de german", "deu",
               "der die und das ist den mit nicht ein von zu auf fur im dem eine sich auch des es oder wird bei sie"),
    "Hungarian": ("hun hu hungarian", "hun", "a az es hogy nem is egy meg csak de ez mint van volt el vagy ki"),
    "Italian": ("ita it italian", "ita",
                "il di che la per un una sono del della non con le si piu i gli nel alla anche come e da"),
    "Japanese": ("jpn ja japanese", "jpn", ""),
    "Norwegian": ("nor nob nno no nb nn norwegian", "nor", "og det er en til av pa for med som ikke den jeg har et i de"),
    "Polish": ("pol pl polish", "pol", "i w na nie sie do to jest ze z jak przez od po dla o ale oraz tym"),
    "Portuguese": ("por pt portuguese", "por",
                   "o a que de do da em um uma para com nao os as dos mais por se na no como e ao"),
    "Spanish": ("spa es spanish", "spa",
                "el la los las que y en una por con para del es se mas como su lo al pero un de"),
    "Swedish": ("swe sv swedish", "swe", "och att det som en ar pa av for med den till inte har om ett de jag i kan"),
    "Turkish": ("tur tr turkish", "tur", "ve bir bu da de icin ile cok daha olarak gibi ama ne en kadar sonra her"),
}
CODES = {n: set(k[0].split()) for n, k in KNOWN.items()}
COMMON = {n: frozenset(k[2].split()) for n, k in KNOWN.items() if k[2]}

MIN_WORDS = 300         # less text than this proves nothing
MIN_SHARE = 0.18        # of the words must be common words of the language; ordinary text has 25-45%
LEAD = 2.5              # and this many times the share of every wanted language


# ---------- settings ----------

def enabled(con) -> list[str]:
    """The wanted languages, English and Dutch first."""
    extra = db.get_setting(con, "languages", [])
    return [*BASE, *(n for n in KNOWN if n in extra and n not in BASE)]


def enable(con, names) -> None:
    db.set_setting(con, "languages", [n for n in KNOWN if n in names and n not in BASE])


def auto_delete(con) -> bool:
    return bool(db.get_setting(con, "auto_delete_languages", True))


# ---------- recognising ----------

def words_of(text: str) -> list[str]:
    text = text.lower().replace("ø", "o").replace("ł", "l").replace("ß", "ss").replace("ı", "i")
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return re.findall(r"[^\W\d_]+", text)


def shares(text: str) -> tuple[int, dict[str, float]]:
    """(number of words, {language: share of the words that are common in it})."""
    n, count = 0, Counter()
    for w in words_of(text):
        n += 1
        count[w] += 1
    return n, {lang: sum(count[w] for w in common) / n if n else 0 for lang, common in COMMON.items()}


def foreign(text: str, wanted) -> tuple[bool, str | None]:
    """(is there enough text to tell, the language if it is surely none of the wanted ones).
    An issue that is partly in a wanted language is not foreign."""
    kana = len(re.findall(r"[\u3040-\u30ff]", text))
    if kana > 500 and kana > 0.2 * len(re.findall(r"[^\W\d_]", text)):
        return True, None if "Japanese" in wanted else "Japanese"
    n, share = shares(text)
    if n < MIN_WORDS:
        return False, None
    lang, top = max(share.items(), key=lambda s: s[1])
    if top < MIN_SHARE:
        return False, None
    # `wanted` always has English, so max() has something to compare with.
    if lang in wanted or top < LEAD * max(share[w] for w in wanted if w in share):
        return True, None
    return True, lang
