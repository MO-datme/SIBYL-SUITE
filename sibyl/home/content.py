"""Content for the Home dashboard: Latin words, sayings, tarot and runes.

Text is written for this suite. Card and rune art lives in sibyl/data/tarot and sibyl/data/runes (see CREDITS.md).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from sibyl.core import paths

# (word, classical IPA, ecclesiastical IPA, part of speech, meaning, example, example translation)
LATIN = [
    ("lux", "lʊks", "luks", "noun", "light", "Fiat lux.", "Let there be light."),
    ("caelum", "ˈkae̯.lʊm", "ˈt͡ʃe.lum", "noun", "sky; heaven", "Caelum, non animum, mutant.", "They change their sky, not their soul."),
    ("tempus", "ˈtɛm.pʊs", "ˈtem.pus", "noun", "time", "Tempus fugit.", "Time flies."),
    ("veritas", "ˈweː.rɪ.taːs", "ˈve.ri.tas", "noun", "truth", "Veritas vos liberabit.", "The truth will set you free."),
    ("memoria", "mɛˈmɔ.ri.a", "meˈmo.ri.a", "noun", "memory", "Memoria est thesaurus omnium rerum.", "Memory is the treasury of all things."),
    ("fortuna", "fɔrˈtuː.na", "forˈtu.na", "noun", "luck; fate", "Fortes fortuna adiuvat.", "Fortune favours the brave."),
    ("sapientia", "sa.piˈɛn.ti.a", "sa.piˈen.t͡si.a", "noun", "wisdom", "Initium sapientiae timor.", "The beginning of wisdom is awe."),
    ("stella", "ˈstɛl.la", "ˈstel.la", "noun", "star", "Per aspera ad astra.", "Through hardships to the stars."),
    ("aqua", "ˈa.kʷa", "ˈa.kwa", "noun", "water", "Aqua vitae.", "Water of life."),
    ("ignis", "ˈɪɡ.nɪs", "ˈiɲ.ɲis", "noun", "fire", "Ignis aurum probat.", "Fire tests gold."),
    ("terra", "ˈtɛr.ra", "ˈter.ra", "noun", "earth; land", "Terra incognita.", "Unknown land."),
    ("ventus", "ˈwɛn.tʊs", "ˈven.tus", "noun", "wind", "Ventis secundis.", "With favourable winds."),
    ("somnium", "ˈsɔm.ni.ʊm", "ˈsom.ni.um", "noun", "dream", "Somnium Scipionis.", "The Dream of Scipio."),
    ("animus", "ˈa.nɪ.mʊs", "ˈa.ni.mus", "noun", "mind; spirit; courage", "Animus in consulendo liber.", "A mind free in deliberation."),
    ("amicitia", "a.mɪˈkɪ.ti.a", "a.miˈt͡ʃi.t͡si.a", "noun", "friendship", "Amicitia semper prodest.", "Friendship always helps."),
    ("labor", "ˈla.bɔr", "ˈla.bor", "noun", "work; toil", "Labor omnia vincit.", "Work conquers all."),
    ("silentium", "sɪˈlɛn.ti.ʊm", "siˈlen.t͡si.um", "noun", "silence", "Silentium est aureum.", "Silence is golden."),
    ("lumen", "ˈluː.mɛn", "ˈlu.men", "noun", "light; lamp", "Lumen de lumine.", "Light from light."),
    ("nox", "nɔks", "noks", "noun", "night", "Nox est perpetua una dormienda.", "One endless night must be slept."),
    ("dies", "ˈdi.eːs", "ˈdi.es", "noun", "day", "Carpe diem.", "Seize the day."),
    ("mare", "ˈma.rɛ", "ˈma.re", "noun", "sea", "Mare nostrum.", "Our sea."),
    ("silva", "ˈsɪl.wa", "ˈsil.va", "noun", "forest", "In silvam ligna ferre.", "To carry wood into the forest."),
    ("speculum", "ˈspɛ.kʊ.lʊm", "ˈspe.ku.lum", "noun", "mirror", "Speculum mentis.", "The mirror of the mind."),
    ("vox", "wɔks", "voks", "noun", "voice", "Vox populi.", "The voice of the people."),
    ("iter", "ˈɪ.tɛr", "ˈi.ter", "noun", "journey; road", "Iter facere.", "To make a journey."),
    ("spes", "speːs", "spes", "noun", "hope", "Dum spiro, spero.", "While I breathe, I hope."),
    ("fides", "ˈfɪ.deːs", "ˈfi.des", "noun", "trust; faith", "Bona fide.", "In good faith."),
    ("virtus", "ˈwɪr.tʊs", "ˈvir.tus", "noun", "courage; excellence", "Virtus sola nobilitat.", "Virtue alone ennobles."),
    ("gratia", "ˈɡraː.ti.a", "ˈɡra.t͡si.a", "noun", "thanks; grace", "Deo gratias.", "Thanks be to God."),
    ("pax", "paːks", "paks", "noun", "peace", "Pax et lux.", "Peace and light."),
    ("liber", "ˈlɪ.bɛr", "ˈli.ber", "noun", "book", "Liber librum aperit.", "One book opens another."),
    ("verbum", "ˈwɛr.bʊm", "ˈver.bum", "noun", "word", "Verbum sat sapienti.", "A word is enough for the wise."),
    ("oraculum", "ɔːˈra.kʊ.lʊm", "oˈra.ku.lum", "noun", "oracle", "Oraculum Delphicum.", "The oracle at Delphi."),
    ("augurium", "au̯ˈɡʊ.ri.ʊm", "au̯ˈɡu.ri.um", "noun", "omen; augury", "Augurium capere.", "To take the auspices."),
    ("fatum", "ˈfaː.tʊm", "ˈfa.tum", "noun", "destiny", "Fata viam invenient.", "The fates will find a way."),
    ("umbra", "ˈʊm.bra", "ˈum.bra", "noun", "shadow", "Umbra fugit.", "The shadow flees."),
    ("aurora", "au̯ˈroː.ra", "au̯ˈro.ra", "noun", "dawn", "Aurora musis amica.", "Dawn is a friend to the Muses."),
    ("nubes", "ˈnuː.beːs", "ˈnu.bes", "noun", "cloud", "Post nubila Phoebus.", "After the clouds, the sun."),
    ("hortus", "ˈhɔr.tʊs", "ˈor.tus", "noun", "garden", "Hortus conclusus.", "An enclosed garden."),
    ("ars", "ars", "ars", "noun", "skill; art", "Ars longa, vita brevis.", "Skill takes long, life is short."),
    ("vita", "ˈwiː.ta", "ˈvi.ta", "noun", "life", "Vita brevis.", "Life is short."),
    ("mens", "meːns", "mens", "noun", "mind", "Mens sana in corpore sano.", "A sound mind in a sound body."),
    ("cor", "kɔr", "kor", "noun", "heart", "Cor ad cor loquitur.", "Heart speaks to heart."),
    ("lapis", "ˈla.pɪs", "ˈla.pis", "noun", "stone", "Gutta cavat lapidem.", "Dripping water hollows the stone."),
    ("marmor", "ˈmar.mɔr", "ˈmar.mor", "noun", "marble", "Marmoream relinquo.", "I leave it in marble."),
    ("ambulare", "am.bʊˈlaː.rɛ", "am.buˈla.re", "verb", "to walk", "Solvitur ambulando.", "It is solved by walking."),
    ("discere", "ˈdɪs.kɛ.rɛ", "ˈdi.ʃe.re", "verb", "to learn", "Docendo discimus.", "We learn by teaching."),
    ("videre", "wɪˈdeː.rɛ", "viˈde.re", "verb", "to see", "Veni, vidi, vici.", "I came, I saw, I conquered."),
    ("audere", "au̯ˈdeː.rɛ", "au̯ˈde.re", "verb", "to dare", "Sapere aude.", "Dare to know."),
    ("festinare", "fɛs.tiːˈnaː.rɛ", "fes.tiˈna.re", "verb", "to hurry", "Festina lente.", "Make haste slowly."),
    ("cognoscere", "kɔɡˈnoːs.kɛ.rɛ", "koɲˈɲo.ʃe.re", "verb", "to get to know", "Cognosce te ipsum.", "Know yourself."),
    ("semper", "ˈsɛm.pɛr", "ˈsem.per", "adverb", "always", "Semper fidelis.", "Always faithful."),
    ("nunc", "nʊŋk", "nunk", "adverb", "now", "Nunc aut numquam.", "Now or never."),
    ("ubique", "ʊˈbiː.kʷɛ", "uˈbi.kwe", "adverb", "everywhere", "Ubique et semper.", "Everywhere and always."),
    ("lente", "ˈlɛn.tɛ", "ˈlen.te", "adverb", "slowly", "Festina lente.", "Make haste slowly."),
    ("novus", "ˈnɔ.wʊs", "ˈno.vus", "adjective", "new", "Novus ordo seclorum.", "A new order of the ages."),
    ("brevis", "ˈbrɛ.wɪs", "ˈbre.vis", "adjective", "short", "Vita brevis.", "Life is short."),
    ("clarus", "ˈklaː.rʊs", "ˈkla.rus", "adjective", "bright; famous", "Clarum et venerabile nomen.", "A famous and honoured name."),
    ("aeternus", "ae̯ˈtɛr.nʊs", "eˈter.nus", "adjective", "everlasting", "Roma aeterna.", "Eternal Rome."),
    ("fortis", "ˈfɔr.tɪs", "ˈfor.tis", "adjective", "strong; brave", "Fortis et liber.", "Strong and free."),
]

SAYINGS = [
    ("Audentes fortuna iuvat.", "Fortune helps the bold.", "Virgil"),
    ("Non scholae sed vitae discimus.", "We learn not for school but for life.", "after Seneca"),
    ("Dum loquimur, fugerit invida aetas.", "While we speak, envious time has fled.", "Horace"),
    ("Omnia mutantur, nihil interit.", "Everything changes, nothing perishes.", "Ovid"),
    ("Qui scribit, bis legit.", "Who writes, reads twice.", "proverb"),
    ("Nulla dies sine linea.", "No day without a line.", "after Pliny"),
    ("Errare humanum est.", "To err is human.", "proverb"),
    ("Si vis pacem, para bellum.", "If you want peace, prepare for war.", "Vegetius"),
    ("Respice finem.", "Look to the end.", "proverb"),
    ("Hoc quoque transibit.", "This too shall pass.", "proverb"),
    ("Experientia docet.", "Experience teaches.", "proverb"),
    ("Ex nihilo nihil fit.", "Nothing comes from nothing.", "Lucretius"),
    ("Quod non est in actis, non est in mundo.", "What is not on record does not exist.", "legal maxim"),
    ("Mutatis mutandis.", "With the necessary changes made.", "phrase"),
    ("Labor improbus omnia vincit.", "Relentless work conquers all.", "Virgil"),
    ("In vino veritas.", "In wine, truth.", "proverb"),
    ("Tempora mutantur, nos et mutamur in illis.", "Times change, and we change with them.", "proverb"),
    ("Ad astra per aspera.", "To the stars through difficulties.", "motto"),
    ("Possunt quia posse videntur.", "They can because they think they can.", "Virgil"),
    ("Felix qui potuit rerum cognoscere causas.", "Happy is the one who could learn the causes of things.", "Virgil"),
]

MAJOR_ARCANA = [
    ("The Fool", "a fresh start; trust in the unknown", "carelessness; a leap without looking"),
    ("The Magician", "skill; using what you have", "misdirection; untapped talent"),
    ("The High Priestess", "intuition; quiet knowing", "secrets kept too long"),
    ("The Empress", "abundance; care; growth", "smothering; neglect of self"),
    ("The Emperor", "structure; authority", "rigidity; control for its own sake"),
    ("The Hierophant", "tradition; learning from others", "dogma; breaking from convention"),
    ("The Lovers", "a meaningful choice; alignment", "misalignment; a choice avoided"),
    ("The Chariot", "willpower; momentum", "scattered effort; loss of direction"),
    ("Strength", "patience; gentle courage", "self-doubt; force over finesse"),
    ("The Hermit", "reflection; solitude", "isolation; refusing help"),
    ("Wheel of Fortune", "cycles; a turning point", "resisting change; bad timing"),
    ("Justice", "fairness; consequences", "evasion; an uneven deal"),
    ("The Hanged Man", "a new angle; pause", "stalling; needless sacrifice"),
    ("Death", "an ending that clears the way", "clinging to what is over"),
    ("Temperance", "balance; moderation", "excess; imbalance"),
    ("The Devil", "attachment; temptation", "release; breaking a habit"),
    ("The Tower", "sudden upheaval; revelation", "a collapse delayed"),
    ("The Star", "hope; renewal", "discouragement; faith shaken"),
    ("The Moon", "uncertainty; imagination", "confusion lifting"),
    ("The Sun", "joy; clarity; success", "dimmed enthusiasm"),
    ("Judgement", "reckoning; a calling", "self-doubt; ignoring the call"),
    ("The World", "completion; integration", "loose ends; a shortcut taken"),
]
SUITS = [("Wands", "fire", "energy and ambition"), ("Cups", "water", "feelings and relationships"),
         ("Swords", "air", "thought and conflict"), ("Pentacles", "earth", "money, work and the body")]
RANKS = [("Ace", "a seed of"), ("Two", "a balance in"), ("Three", "early growth in"), ("Four", "stability in"),
         ("Five", "struggle in"), ("Six", "harmony returning to"), ("Seven", "a test of"), ("Eight", "movement in"),
         ("Nine", "near fulfilment of"), ("Ten", "the full weight of"), ("Page", "curiosity about"),
         ("Knight", "pursuit of"), ("Queen", "mastery and care of"), ("King", "command of")]


DECKS = {"rider-waite-smith": "Rider-Waite-Smith", "oswald-wirth": "Oswald Wirth"}
MAJORS_ONLY = {"oswald-wirth"}


def _load_json(name: str) -> dict:
    try:
        return json.loads(paths.data_file(name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=None)
def tarot_meanings() -> dict:
    """Card id -> keywords and meanings from the asset package (sibyl/data/tarot/meanings.json)."""
    return _load_json("tarot/meanings.json").get("cards", {})


@lru_cache(maxsize=None)
def rune_meanings() -> dict:
    """Rune id -> reversible, literal meaning, keywords and meanings (sibyl/data/runes/meanings.json)."""
    return _load_json("runes/meanings.json").get("runes", {})


@lru_cache(maxsize=None)
def deck_titles(deck: str) -> dict:
    """Card id -> the title printed on that deck's card, where it differs from the English name (Oswald Wirth)."""
    cards = _load_json(f"tarot/{deck}/deck.json").get("cards", {})
    return {k: v.get("title_on_card", "") for k, v in cards.items()}


def tarot_deck() -> list[dict]:
    """All 78 cards in a fixed order (majors 0-21, then wands, cups, swords, pentacles). Saved draws index this list.

    upright/reversed are the package's meanings when its data file is present, else the short built-in phrases.
    """
    deck = []
    for i, (name, up, rev) in enumerate(MAJOR_ARCANA):
        deck.append({"id": _card_id(name), "name": name, "numeral": _roman(i) if i else "0", "suit": "Major",
                     "upright": up, "reversed": rev})
    for suit, element, domain in SUITS:
        for rank, phrase in RANKS:
            deck.append({"id": _card_id(f"{rank} of {suit}"), "name": f"{rank} of {suit}", "numeral": rank,
                         "suit": suit, "upright": f"{phrase} {domain}",
                         "reversed": f"{phrase} {domain}, blocked or turned inward"})
    meanings = tarot_meanings()
    for card in deck:
        m = meanings.get(card["id"])
        if m:
            card.update(upright=m["meaning_upright"], reversed=m["meaning_reversed"],
                        keywords_upright=m["keywords_upright"], keywords_reversed=m["keywords_reversed"])
    return deck


def deck_pool(deck: str) -> int:
    """How many cards of tarot_deck() a deck can draw from: the first 22 (majors) for a majors-only deck."""
    return len(MAJOR_ARCANA) if deck in MAJORS_ONLY else len(MAJOR_ARCANA) + len(SUITS) * len(RANKS)


def _card_id(name: str) -> str:
    """'The High Priestess' -> 'the-high-priestess', the file name of the card's art."""
    return name.lower().replace(" ", "-")


def tarot_image(card: dict, deck: str = "rider-waite-smith") -> Path:
    """Art for a card: Rider-Waite-Smith (Pamela Colman Smith, 1909) or Oswald Wirth (1889), both public domain.

    A majors-only deck borrows Rider-Waite-Smith art for a minor card.
    """
    path = paths.data_file(f"tarot/{deck}/{card['id']}.jpg")
    return path if path.is_file() else paths.data_file(f"tarot/rider-waite-smith/{card['id']}.jpg")


def tarot_back() -> Path:
    """The 1909 Rider-Waite-Smith back, used for both decks (the Oswald Wirth scans have none)."""
    return paths.data_file("tarot/rider-waite-smith/back.jpg")


def rune_id(rune: tuple) -> str:
    return rune[0].lower()


def rune_reversible(rune: tuple) -> bool:
    """Nine runes look the same upside down (Gebo, Hagalaz, Naudiz, Isa, Jera, Eihwaz, Sowilo, Ingwaz, Dagaz)."""
    m = rune_meanings().get(rune_id(rune))
    return bool(m and m.get("reversible")) and rune_image(rune, True).is_file()


def rune_reading(rune: tuple, reversed_: bool = False) -> tuple[list[str], str]:
    """(keywords, meaning) for a rune, upright or reversed (merkstave); falls back to the short built-in meaning."""
    m = rune_meanings().get(rune_id(rune))
    if not m:
        return [], rune[3]
    side = "reversed" if reversed_ and m.get("reversible") else "upright"
    return m.get(f"keywords_{side}") or [], m.get(f"meaning_{side}") or rune[3]


def rune_image(rune: tuple, reversed_: bool = False) -> Path:
    """Carved stone (transparent background) for a rune tuple from RUNES.

    A reversed (merkstave) stone has its own image with the carving flipped and the lighting kept, so the stones
    still look lit from the upper left; the upright image is never just rotated.
    """
    return paths.data_file(f"runes/{rune_id(rune)}{'_reversed' if reversed_ else ''}.png")


def _roman(n: int) -> str:
    vals = [(10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
    out = ""
    for v, s in vals:
        while n >= v:
            out += s
            n -= v
    return out


# Elder Futhark: (name, glyph, sound, meaning)
RUNES = [
    ("Fehu", "ᚠ", "f", "wealth; what you have earned"), ("Uruz", "ᚢ", "u", "strength; endurance"),
    ("Thurisaz", "ᚦ", "th", "a threshold; protection"), ("Ansuz", "ᚨ", "a", "message; insight"),
    ("Raidho", "ᚱ", "r", "journey; rhythm"), ("Kenaz", "ᚲ", "k", "a torch; craft and clarity"),
    ("Gebo", "ᚷ", "g", "a gift; exchange"), ("Wunjo", "ᚹ", "w", "joy; belonging"),
    ("Hagalaz", "ᚺ", "h", "hail; disruption that clears"), ("Naudiz", "ᚾ", "n", "need; constraint"),
    ("Isa", "ᛁ", "i", "ice; stillness"), ("Jera", "ᛃ", "j", "harvest; a year's turn"),
    ("Eihwaz", "ᛇ", "ei", "the yew; resilience"), ("Perthro", "ᛈ", "p", "mystery; chance"),
    ("Algiz", "ᛉ", "z", "shelter; watchfulness"), ("Sowilo", "ᛊ", "s", "the sun; success"),
    ("Tiwaz", "ᛏ", "t", "justice; resolve"), ("Berkano", "ᛒ", "b", "birch; growth and renewal"),
    ("Ehwaz", "ᛖ", "e", "the horse; partnership"), ("Mannaz", "ᛗ", "m", "people; the self among others"),
    ("Laguz", "ᛚ", "l", "water; flow and intuition"), ("Ingwaz", "ᛜ", "ng", "a seed; potential"),
    ("Dagaz", "ᛞ", "d", "day; breakthrough"), ("Othala", "ᛟ", "o", "home; inheritance"),
]
POSITIONS = ("Past", "Present", "Possible future")
