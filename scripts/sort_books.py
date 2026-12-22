#!/usr/bin/env python3
"""Sort the Guides and RPG libraries into fixed folders with readable names.

Guides: Strategy Guides (one game per book), Cheats & Tips (many games per book),
recurring titles in a folder each, Game Books & Fiction, .collection files (lists,
covers, metadata of the original sets; hidden from the app). RPG: per system, by type.

Writes a plan (old<TAB>new, relative to the 6TB root) and only moves with --apply.
Never overwrites; every move is logged to ! Magazines/sort-moves.tsv.

usage: python3 -I scripts/sort_books.py PLAN.tsv OPF.tsv   # make the plan
       python3 -I scripts/sort_books.py PLAN.tsv --apply   # carry it out
OPF.tsv: path, title, title_sort, notes, type of each metadata.opf in the Calibre set.
"""
import collections
import os
import re
import sys
import time
import unicodedata

ROOT = os.path.expanduser("~/mnt/6tb")
LOG = f"{ROOT}/! Magazines/sort-moves.tsv"
CALIBRE = "! Guides/Calibre Strategy Guide Project/"
PRIMA = "! Guides/Prima Guides Gathering Project 2009/"
FICTION = "! Guides/RetroGamingBooksFiction/"
MAGS = "! Guides/Strategy Guides (from Magazines)/"
GUIDES = "! Guides/Strategy Guides/"
CHEATS = "! Guides/Cheats & Tips/"
EXTRA = "! Guides/.collection files/"
COC = "! RPG/Call of Cthulhu/"

# Books about many games (matched at the start of the filename).
MULTI = """1,001 More|3D Action Gamer|3D Game Alchemy|Best Action|Beyond the Nintendo|Book of Adventure|Book of Cheats
Compute's Adventure|Essential Cheats|Game Boy Game Secrets|GameMaster - |GamePro Greatest|GamePro Presents
GamePro Ultimate Guide|How to |Los Angeles E3|Mastering Nintendo|More Strategies|Nintendo Game Boy Secrets
Nintendo Games Secrets|Nintendo Super NES|Official Sega Genesis|PSE2|PSM Presents|PlayAction|PlayStation Game Secrets
QuestBusters|RPG Companion|Secret Code|Sega Genesis Games|Super NES Games|Super GameBoy|The 500 Best
The Official Nintendo Player's Guide|The Ultimate Guide to|Totally Unauthorized Fighting|Totally Unauthorized PlayStation
Totally Unauthorized Sega|Ultimate PlayStation|Ultimate Unauthorized|Winner's Guide|Winning Tips for Sega
Winning at Nintendo|EGM2 Official Fighter|Tricks of the DOOM|Deathmatch Manifesto|Beavis"""
MULTI = tuple(p for p in re.split(r"[|\n]", MULTI) if p and p not in ("Tricks of the DOOM", "Deathmatch Manifesto", "Beavis"))

# Names that don't start with the game: put the game first, so they sort with its other guides.
GAME_FIRST = [
    (r"(EGM Strategy Guide|GamePro Strategy Guide|GamePro ProStrategy Guide) - (.+?)((?: \([^)]*\))*)$", r"\2 - \1\3"),
    (r"EG's Complete Guide to (Mortal Kombat II)(.*)", r"\1 - EG's Complete Guide\2"),
    (r"Brady Games - Totally Unauthorized Guide to (Resident Evil) Pocket Guide", r"\1 - BradyGames Totally Unauthorized Pocket Guide"),
    (r"Brady Games - (Tomb Raider II) (.*)", r"\1 - BradyGames \2"),
    (r"Confidential Information Goldeneye 007(.*)", r"GoldenEye 007 - Confidential Information\1"),
    (r"Assignment - Goldeneye 007", "GoldenEye 007 - Assignment GoldenEye"),
    (r"Totally Unauthorized Guide to (.*)", r"\1 - Totally Unauthorized Guide"),
    (r"Totally Unauthorized (GoldenEye 007) (.*)", r"\1 - Totally Unauthorized \2"),
    (r"Prima's (GoldenEye 007) (.*)", r"\1 - Prima's \2"),
    (r"Prima's Official Guide to the (Ultima Collection)", r"\1 - Prima's Official Guide"),
    (r"Official Duke Nukem 3D Level Design Handbook, The", "Duke Nukem 3D - The Official Level Design Handbook"),
    (r"Official (Battle Arena Toshinden 2|Final Fantasy VII|Ultimate Mortal Kombat 3) (.*)", r"\1 - Official \2"),
    (r"Unofficial (Quake) (.*)", r"\1 - Unofficial \2"),
    (r"Complete (Final Fantasy III) (.*)", r"\1 - Complete \2"),
    (r"Collecting Pokemon - (.*)", r"Pokemon - Collecting Pokemon - \1"),
    (r"(?:GameFan Books|GameFan's|Gamefan's) (Darkstalkers|Street Fighter III|Killer Instinct 2)(.*)", r"\1 - GameFan\2"),
    (r"GamePro's Official (Mortal Kombat|NBA Jam) (.*)", r"\1 - GamePro's Official \2"),
    (r"GamePro \(March 1999\) (Tomb Raider II) (.*)", r"\1 - GamePro \2 (March 1999)"),
    (r"GamePro (Super Mario RPG) (.*)", r"\1 - GamePro \2"),
    (r"GameShark Totally Unauthorized (Metal Gear Solid 2) (.*)", r"\1 - GameShark Totally Unauthorized \2"),
    (r"Game Players Ultimate Strategy Series - (Eternal Champions) (.*)", r"\1 - Game Players \2"),
    (r"Nintendo Power (Dragon Warrior) (.*)", r"\1 - Nintendo Power \2"),
    (r"Official Xbox Magazine presents The Ultimate Guide to (Gears of War)(.*)", r"\1 - Official Xbox Magazine Ultimate Guide\2"),
    (r"Ocean (Jurassic Park) (.*)", r"\1 - Ocean \2"),
    (r"Super PRO (Super Mario World) (.*)", r"\1 - Super PRO \2"),
    (r"John Woo Presents (Stranglehold) (.*)", r"\1 - \2"),
    (r"Winning Tips for (Sonic the Hedgehog)(.*)", r"\1 - Winning Tips\2"),
    (r"Tips & Tricks (?:Official|Presents:?) (.*?) (Strategy Guide.*)", r"\1 - Tips & Tricks Official \2"),
    (r"Tricks of the DOOM Programming Gurus", "Doom - Tricks of the Doom Programming Gurus"),
    (r"The Art of (Tekken 3)", r"\1 - The Art of Tekken 3"),
    (r"Tomb_Raider_Hint_Book", "Tomb Raider Hint Book"),
    (r"Gaunlet Dark Legacy (.*)", r"Gauntlet Dark Legacy - \1"),
    (r"The Legend [Oo]f Zelda(?: -)? (.*)", r"Legend of Zelda, The - \1"),
    (r"The (Bouncer|Fifth Element|Granstream Saga)(?: -)? (.*)", r"\1, The - \2"),
    (r"Mario Kart Double Dash - .*", "Mario Kart Double Dash - Prima's Official Strategy Guide"),
]

# Recurring titles get their own folder.
SERIES = [
    (r"Game Player'?s.*(?:Encyclopedia|Strategy Guide|Guide to MS-DOS).*(?:Vol|Volume|\()", "Game Player's Strategy Guides"),
]


def ascii_(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))


def clean(s):
    s = re.sub(r"\s*:\s+", " - ", ascii_(s)).replace("/", "-").replace("’", "'").replace(":", "-")
    return re.sub(r"\s+", " ", re.sub(r'[?*"<>|\\]', "", s)).strip(" .")


def article_last(t):
    m = re.match(r"(The|An) (.+)$", t)
    return f"{m[2]}, {m[1]}" if m else t


def norm(s):
    return re.sub(r"[^a-z0-9]", "", ascii_(s).lower())


def split_camel(stem):
    """'WingCommander-EndRun1994' -> 'Wing Commander - End Run (1994)'."""
    if " " in stem:
        return stem
    jp2 = stem.endswith("_jp2")
    stem = stem.removesuffix("_jp2")
    m = re.match(r"(.*?)-?((?:19|20)\d\d)$", stem)
    body, year = (m[1], m[2]) if m else (stem, None)
    body = re.sub(r"(?<=[a-z.!])(?=[A-Z0-9])|(?<=[0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", body.replace("-", " - "))
    body = re.sub(r"\bNo\. ", "No. ", re.sub(r"\s+", " ", body))
    body = re.sub(r"(?<![-]) (Of|The|In|And|To|For|With)\b", lambda w: w[0].lower(), body)
    return f"{body}{f' ({year})' if year else ''}{' (JP2 scan)' if jp2 else ''}"


FICTION_FIX = {
    "AMagicMicroAdventure-Superworld1985": "A Magic Micro Adventure - Superworld (1985)",
    "AMagicMicroAdventure-TheCatsOfCastleMountain": "A Magic Micro Adventure - The Cats of Castle Mountain",
    "AMagicMicroAdventure-WizardsOfWonder": "A Magic Micro Adventure - Wizards of Wonder",
    "AtTheHeartOfTheMountain-ABasicAdventureForTheCommodore641984": "At the Heart of the Mountain - A BASIC Adventure for the Commodore 64 (1984)",
    "DivineDivinitystory-2002": "Divine Divinity - Story (2002)",
    "Doom-Knee-deepInTheDead1995": "Doom - Knee-Deep in the Dead (1995)",
    "NintendoAdventureBooks03-MonsterMix-up1991": "Nintendo Adventure Books 03 - Monster Mix-Up (1991)",
    "NintendoAdventureBooks03-MonsterMix-up1991_jp2": "Nintendo Adventure Books 03 - Monster Mix-Up (1991) (JP2 scan)",
    "Nintendo-WhiteKnuckleScorin-TheAdventure1991": "Nintendo - White Knuckle Scorin' - The Adventure (1991)",
    "Nintendo-WhiteKnuckleScorin-TheAdventure1991_jp2": "Nintendo - White Knuckle Scorin' - The Adventure (1991) (JP2 scan)",
    "ProgrammingAdventuresInBasic-LostInSpacecommodore64Version-1984": "Programming Adventures in BASIC - Lost in Space (Commodore 64 version) (1984)",
    "RandomAlleyAdventureForTheCommodore641984": "Random Alley Adventure for the Commodore 64 (1984)",
    "SurvivalOnPlanetXWithTheCommodore641984": "Survival on Planet X with the Commodore 64 (1984)",
    "TimeLost-AComputerAdventureti-994aVersion-1983": "Time Lost - A Computer Adventure (TI-99-4A version) (1983)",
    "TimeLost-AComputerAdventureatariVersion-1983": "Time Lost - A Computer Adventure (Atari version) (1983)",
    "Skuljagger-RevoltOfTheWesticansinstructionBooklet-1991": "Skuljagger - Revolt of the Westicans (instruction booklet) (1991)",
    "SonicX-treme1997": "Sonic X-treme (1997)",
    "WorldsOfPower-MegaMan21990": "Worlds of Power - Mega Man 2 (1990)",
    "WorldsOfPower-BasesLoadedIi-SecondSeason1991": "Worlds of Power - Bases Loaded II - Second Season (1991)",
    "WorldsOfPower-CastlevaniaIi-SimonsQuest1990": "Worlds of Power - Castlevania II - Simon's Quest (1990)",
    "TheLegendOfZelda-MoblinsMagicSpear1989": "The Legend of Zelda - Moblin's Magic Spear (1989)",
    "TheLegendOfZelda-MoblinsMagicSpear1989_jp2": "The Legend of Zelda - Moblin's Magic Spear (1989) (JP2 scan)",
    "StoryOfMissleCommand1982": "Story of Missile Command (1982)",
    "StoryOfYarsRevenge1982": "Story of Yars' Revenge (1982)",
    "SuperMarioBros.FilmAdaption1993": "Super Mario Bros. - Film Adaptation (1993)",
    "SuperMarioBros.FilmAdaption1993_jp2": "Super Mario Bros. - Film Adaptation (1993) (JP2 scan)",
    "SuperMarioBros.-TrappedInThePerilousPit1989": "Super Mario Bros. - Trapped in the Perilous Pit (1989)",
    "Ultima-TheTechnocratWarbookIOfIii-Machinations-2001": "Ultima - The Technocrat War 1 - Machinations (2001)",
    "Ultima-TheTechnocratWarbookIiOfIii-Masquerade-2002": "Ultima - The Technocrat War 2 - Masquerade (2002)",
    "Ultima-TheTechnocratWarbookIiiOfIii-Maelstrom-2002": "Ultima - The Technocrat War 3 - Maelstrom (2002)",
    "KatieAndTheComputer1979": "Katie and the Computer (1979)",
}

# --- RPG -----------------------------------------------------------------
RULES = {"23106", "2386", "2323", "2387", "3302", "3303", "88644", "8801", "2336", "2322"}
SOURCE = {"2301", "2304", "2310", "23103", "23108", "2319", "2320", "2321", "2325", "2343", "2346", "2347", "2348", "2349",
          "2351", "2352", "2355", "2358", "2366", "2367", "2369", "2372", "2381", "2385", "3305", "5105", "5107", "8802",
          "8803", "8804", "2330", "PAG1004", "PAG1005", "PAG1008", "PAG2101"}
SOURCE -= {"2385", "2366", "2367", "3305"}   # adventure books
COSMERE = {
    "Chasmfiend/Chasmfiend_magazine_ONLINE.pdf": "Extras/Chasmfiend Magazine.pdf",
    "Cosmere RPG - Stormlight Archive/Maps-and-Tokens-Bridge-Nine.pdf": "Bridge Nine - Maps and Tokens.pdf",
    "Cosmere RPG - Stormlight Archive/STC_Bridge_Nine_digital.pdf": "Bridge Nine.pdf",
    "Cosmere RPG - Stormlight Archive/STC_Stormlight_Handbook_digital.pdf": "Stormlight Handbook.pdf",
    "Cosmere RPG - Stormlight Archive/STC_Stormlight_World_Guide_digital.pdf": "Stormlight World Guide.pdf",
    "Cosmere RPG - Stormlight Archive/STC_Welcome_to_Roshar_digital.pdf": "Welcome to Roshar.pdf",
    "STC_First_Step_digital._Cleanpdf.pdf": "First Step.pdf",
    "STC_Stonewalkers_adventure_digital_Clean.pdf": "Stonewalkers.pdf",
    "supplemental/Advanced Adversaries.pdf": "Extras/Advanced Adversaries.pdf",
    "supplemental/Speak The Words pregens.pdf": "Extras/Speak the Words - Pregenerated Characters.pdf",
    "supplemental/Speak the Words.pdf": "Extras/Speak the Words.pdf",
    "supplemental/Stormlight Scenarios.pdf": "Extras/Stormlight Scenarios.pdf",
}


def rpg(rel):
    system, rest = rel[len("! RPG/"):].split("/", 1)
    if system == "Cosmere":
        return f"! RPG/Cosmere/{COSMERE[rest]}"
    if system == "Cyberpunk 2013":
        return rel
    if system == "Dungeons & Dragons":
        rest = rest.replace("D&D Essential Set/D&D - Essential - ", "Essentials Kit/")
        rest = re.sub(r"^DnD 5th -The Deck of Many Things/DD5 - ", "The Deck of Many Things/", rest)
        return f"! RPG/{system}/{rest.replace('Dragon of Ice Spire Peak', 'Dragon of Icespire Peak').replace('Phandalan', 'Phandalin')}"
    parts = rest.split("/")[1:]   # drop the extra "Call of Cthulhu RPG" level
    stem, ext = os.path.splitext(parts[-1])
    ext = ext.lower()
    if len(parts) > 1:
        sub = parts[0]
        stem = stem.replace("_", " ")
        stem = re.sub(r"^Call of Cth(?:ulhu|ulu) - (?!The Graphic)", "", stem, flags=re.I)
        if sub == "CoC RPGA Adventures":
            return f"{COC}Short Adventures/{stem}{ext}"
        if sub == "CoC Sundry Adventures":
            stem = re.sub(r"^(0\d{3}) - (.*)", r"\2 [\1]", stem)
            return f"{COC}Short Adventures/{stem}{ext}"
        if sub == "Foreign Language versions":
            return f"{COC}French/{stem}{ext}"
        stem = re.sub(r"^(CHA0000|ZMG9005)(?: -)? (.*)", r"\2 [\1]", stem).replace("COC-White", "White")
        stem = stem.replace("Checklist - Chaosium", "Chaosium Checklist").replace("Dagon Magazine #01", "Dagon Magazine 01")
        return f"{COC}{'Magazines' if re.search('Dwarf|Dagon|Unbound|Oath', stem) else 'Extras'}/{stem}{ext}"
    m = re.match(r"(FFG CC05|GW\d+ MM\d|PAG\d+|\d{3,5})(?: -)? (.*)", stem)
    code, title = m[1], m[2]
    folder = "Rulebooks" if code in RULES else "Sourcebooks" if code in SOURCE else "Adventures & Campaigns"
    label = f"CHA{code}" if re.fullmatch(r"[235]\d{3,4}|10\d\d|1843|8[08]\d\d|880\d", code) else code
    return f"{COC}{folder}/{title} [{label}]{ext}"


# --- Guides --------------------------------------------------------------
def calibre_titles(opf_file):
    out = collections.defaultdict(list)
    for line in open(opf_file, encoding="utf-8"):
        path, title, *_ = line.rstrip("\n").split("\t")
        out[path.split("/")[0].lower()].append(title)
    return out


# Cut-off names that Calibre's own metadata doesn't settle.
CUT = {
    "Valkyria Chronicles (Limited Edition Art - Sega": "Valkyria Chronicles (Limited Edition Art Book) - Sega",
    "Warhammer Online Age of Reckoning (Atlas - Prima": "Warhammer Online Age of Reckoning (Atlas Bundle) - Prima",
    "The Witcher 2 Assassins of Kings - Gamepressure": "Witcher 2 Assassins of Kings, The - Gamepressure",
    # Read from the covers:
    "Lord of the Rings the Battle for Middle- - Prima (36)": "Lord of the Rings The Battle for Middle-earth II, The (PC) - Prima",
    "Lord of the Rings the Battle for Middle- - Prima (37)": "Lord of the Rings The Battle for Middle-earth II, The (Xbox 360) - Prima",
    "Lord of the Rings the Battle for Middle- - Prima (38)": "Lord of the Rings The Battle for Middle-earth, The - Prima",
    "Tom Clancy's Ghost Recon Advanced Warfig - Gamepressure (10)": "Tom Clancy's Ghost Recon Advanced Warfighter 2 - Gamepressure",
    "Tom Clancy's Ghost Recon Advanced Warfig - IGN (14)": "Tom Clancy's Ghost Recon Advanced Warfighter 2 - IGN",
    "Little Big Planet Creator (Miniguide) PS - BradyGames": "Little Big Planet Creator (Miniguide) - BradyGames",
}

# The numbered copies are mostly different editions; what their covers say, by number.
EDITION = {
    "Alone in the Dark - Prima (17)": "Alone in the Dark 1 & 2",
    "Assassin's Creed - Gamepressure (3)": "+PC", "Assassin's Creed - Gamepressure (4)": "+Xbox 360",
    "Command & Conquer 3 Tiberium Wars - Prima (13)": "+Xbox 360", "Commandos 2 Men of Courage - Prima (16)": "+PS2, Xbox",
    "Devil May Cry 4 - Gamepressure (6)": "+PC", "Doom 3 - Prima (19)": "+Xbox", "Doom 3 - Prima (20)": "+PC",
    "F.E.A.R. First Encounter Assault Recon - Prima (21)": "+PC",
    "Final Fantasy VII - BradyGames (1)": "+PC", "Final Fantasy VII - BradyGames (2)": "+PlayStation",
    "Full Spectrum Warrior - Prima (24)": "+Xbox", "Gears of War - Gamepressure (10)": "+Xbox 360",
    "Gears of War - Gamepressure (7)": "+PC", "Godfather, The - Prima (27)": "+Xbox 360, PSP",
    "Half-Life 2 - Prima (30)": "+Xbox", "Halo 2 - Piggyback (11)": "+PC", "Halo 2 - Piggyback (12)": "+Xbox",
    "Lara Croft Tomb Raider Anniversary - Prima (32)": "+Wii",
    "Lord of the Rings Online Shadows of Angm - Prima (34)": "Lord of the Rings Online Shadows of Angmar Vol. 2 World Companion",
    "Mass Effect - Prima (41)": "+PC", "Mass Effect - Prima (42)": "+Xbox 360",
    "Quake 4 - Prima (43)": "+PC", "Quake 4 - Prima (44)": "+Xbox 360",
    "Shonen Jump's Naruto Uzumaki Chronicles - Prima (48)": "Shonen Jump's Naruto Uzumaki Chronicles 2",
    "Sims 2, The - Prima (49)": "+PC", "Sims 2, The - Prima (50)": "+PS2, Xbox, GameCube",
    "Star Wars TIE Fighter - Prima (63)": "+Collector's CD-ROM", "Star Wars X-Wing - Prima (65)": "+Collector's CD-ROM",
    "Star Wars The Force Unleashed - Prima (55)": "+Wii", "Star Wars The Force Unleashed - Prima (56)": "+Xbox 360, PS3, Wii",
    "Star Wars The Force Unleashed - Prima (57)": "+Xbox 360, PS3", "Tom Clancy's Ghost Recon - Prima (61)": "+Xbox",
    "Tom Clancy's Rainbow Six 3 - Prima (62)": "+PS2", "Tom Clancy's Rainbow Six 3 - Prima (63)": "+Xbox",
    "Tom Clancy's Rainbow Six Lockdown - Prima (64)": "+PC",
    "Tom Clancy's Splinter Cell Pandora Tomor - Prima (67)": "+Xbox", "Unreal II the Awakening - Prima (69)": "+Xbox",
}


def common_start(names):
    a, b = min(names, default=""), max(names, default="")
    return a[:next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))]


def calibre(name, titles):
    stem = re.sub(r" \(\d+\)$", "", name[:-4])   # "(17)" only counted copies across the whole set
    for key in (name[:-4], stem):
        if key in CUT:
            return CUT[key]
    if " - " not in stem:
        return stem
    title, pub = stem.rsplit(" - ", 1)
    if len(title) >= 38:   # Calibre cuts names at 40 characters
        full = {clean(t) for t in titles[pub.lower()]
                if norm(article_last(clean(t))).startswith(norm(title)) or norm(clean(t)).startswith(norm(title))}
        # Several books share the cut-off name: use the part their titles have in common.
        common = article_last(full.pop()) if len(full) == 1 else common_start(full).rstrip(" -(&,")
        if len(full) == 0 or len(common) > len(title):
            title = common or title
    title, edition = title.strip(" ,"), EDITION.get(name[:-4], "")
    if edition.startswith("+"):
        title += f" ({edition[1:]})"
    return f"{title if edition.startswith('+') or not edition else edition} - {pub}"


def from_magazines(rest):
    stem, ext = os.path.splitext(rest)
    if "/" in rest:
        top = rest.split("/")[0]
        if top == "Microsoft Combat Flight Simulator":
            return GUIDES + rest.split("/")[1]
        if top in ("Tips & Tricks", "S.W.A.T.Pro"):
            return f"! Guides/{rest}"
        return CHEATS + rest.split("/")[-1].replace("_", " ")
    for pat, folder in SERIES:
        if re.match(pat, stem):
            stem = re.sub(r"\bVol(?:ume|\.)\s*0?(\w+)\s*(?:Number|No\.)\s*0?(\d+)", r"Volume \1 Number \2", stem)
            return f"! Guides/{folder}/{re.sub(r'^Game Players?(?!.s)', 'Game Player' + chr(39) + 's', stem)}{ext}"
    if stem.startswith(MULTI) or re.match(r"Tips & Tricks(?! (?:Official|Presents))", stem):
        return CHEATS + rest
    for pat, new in GAME_FIRST:
        if m := re.fullmatch(pat, stem):
            stem = m.expand(new)
            break
    return GUIDES + clean(stem).replace("Duel Storie -", "Duel Stories -") + ext


def target(rel, titles):
    name = rel.rsplit("/", 1)[1]
    if rel.startswith("! RPG/"):
        return rpg(rel)
    if rel.startswith(CALIBRE):
        return EXTRA + "Calibre Strategy Guide Project - " + name if name.endswith(".zip") \
            else (CHEATS if name.startswith("Official Nintendo Player's Guide,") else GUIDES) + calibre(name, titles) + ".pdf"
    if rel.startswith(PRIMA):
        if name.startswith("Prima Guides Gathering"):
            return EXTRA + name
        stem, ext = os.path.splitext(name)
        stem = re.sub(r"(\w)- ", r"\1 ", stem).replace("Baldurs Gate", "Baldur's Gate")
        t, _, tail = stem.partition(" - ")
        folder = CHEATS if t.startswith("Codes & Cheats") else GUIDES
        return f"{folder}{article_last(t)} - {tail}{ext}"
    if rel.startswith(FICTION):
        stem, ext = os.path.splitext(name)
        if re.search(r"_meta$|^__ia|^00Fiction", stem):
            return EXTRA + "RetroGamingBooksFiction - " + name
        return f"! Guides/Game Books & Fiction/{FICTION_FIX.get(stem) or split_camel(stem)}{ext}"
    if rel.startswith(MAGS):
        return from_magazines(rel[len(MAGS):])
    return rel


def make_plan(plan, opf_file):
    titles = calibre_titles(opf_file)
    files = [os.path.relpath(os.path.join(d, f), ROOT) for top in ("! Guides", "! RPG")
             for d, _, fs in os.walk(f"{ROOT}/{top}") for f in fs]
    taken, rows = set(), []
    for rel in sorted(files):
        new = target(rel, titles)
        stem, ext = os.path.splitext(new)
        n = 1
        while new.lower() in taken:
            n += 1
            new = f"{stem} ({n}){ext}"
        taken.add(new.lower())
        rows.append((rel, new))
    assert len({n.lower() for _, n in rows}) == len(files)
    moves = [(o, n) for o, n in rows if o != n]
    with open(plan, "w", encoding="utf-8") as f:
        f.writelines(f"{o}\t{n}\n" for o, n in moves)
    print(f"{len(files)} files, {len(moves)} to move")


def retry(fn, *a):
    for i in range(5):
        try:
            return fn(*a)
        except OSError:
            if i == 4:
                raise
            time.sleep(2)


def apply(plan):
    rows = [line.rstrip("\n").split("\t") for line in open(plan, encoding="utf-8")]
    done = skipped = failed = 0
    made = set()
    with open(LOG, "a", encoding="utf-8") as log:
        for i, (old, new) in enumerate(rows, 1):
            src, dst = f"{ROOT}/{old}", f"{ROOT}/{new}"
            if not os.path.exists(src) or os.path.lexists(dst):
                skipped += 1
                print("SKIP", old, "->", new, flush=True)
                continue
            try:
                if (d := os.path.dirname(dst)) not in made:
                    retry(lambda: os.makedirs(d, exist_ok=True))
                    made.add(d)
                size = os.path.getsize(src)
                retry(os.rename, src, dst)
                if os.path.getsize(dst) != size:
                    raise OSError("size changed")
            except OSError as e:
                failed += 1
                print("FAILED", old, e, flush=True)
                continue
            log.write(f"{src}\t{dst}\n")
            log.flush()
            done += 1
            if i % 250 == 0:
                print(f"{i}/{len(rows)}", flush=True)
    for top in ("! Guides", "! RPG"):   # rmdir only removes folders that are empty
        for d, _, _ in os.walk(f"{ROOT}/{top}", topdown=False):
            if d != f"{ROOT}/{top}":
                try:
                    os.rmdir(d)
                except OSError:
                    pass
    print(f"moved {done}, skipped {skipped}, failed {failed}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    apply(sys.argv[1]) if sys.argv[2] == "--apply" else make_plan(*sys.argv[1:])
