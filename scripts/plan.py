import re,os,sys,collections
sys.path.insert(0,os.path.dirname(__file__))
from title import title
B=os.path.expanduser("~/mnt/6tb/! Magazines")
files=[l.rstrip("\n") for l in open(sys.argv[1])]
DEL=re.compile(r"catalog|buyer'?s?'? guide|buyers guide|supplement|weekly ad|brochure|pamphlet|paper doll|tattoos|sticker|promo|vendor|product catalog|power supplies|yahoo|playboy|mayfair|new puppy|apprendre|anime uk|protoculture|star wars galaxy|star trek|^wwf|tokyopop|yu-gi-oh|home office computing|captron|joysticks by|gamestop|best buy|game career guide|preview guide|mailer|booklet|^gdc |e3 2004|1346 tips|a-z of gamecube|everything you need to know|duke nukem - time to kill|mortal_kombat_ii_magazine|code vault - supp|nintendo power (pak|subscriber|summer)|20 years of nintendo|shopper|twelve days|subscriber bonus|hot tips - adv", re.I)
DEL_EXC=re.compile(r"^game players? ",re.I)
SG=re.compile(r"guide|secrets|hint book|hint_book|solutions|komplete|inside out|maul manual|tip book|500 best|codebook|fighter's edge",re.I)
MAP=[(r"^game players presents",None),(r"nextgen lifecycle","Next Generation"),(r"^q64","Q64"),(r"^psm codebook","PSM/Codebooks"),(r"^(play)$|^play( #|$)", "PLAY"),(r"^play \(uk\)|^play uk","Play (UK)"),
(r"^play ?station( -)? ?(the )?official ?magazine|^playstation magazine|^playstation official magazine","PlayStation The Official Magazine"),
(r"^playstation (plus|pro|solutions)|^ps pro|^psx-pro","PlayStation Pro"),
(r"^game players? ","Game Players"),(r"^tips & tricks","Tips & Tricks"),
(r"^gamepro uk","GamePro UK"),(r"^gamepro","GamePro Specials"),
(r"^total!|^total$","Total!"),(r"^mega$","Mega"),(r"^mega ?fan","MegaFan"),(r"^pc ?games$","PC Games"),
(r"^silicon mag","Silicon Magazine"),(r"^mean machines","Mean Machines Sega"),(r"^computer (&|and)? ?(net )?player","Computer Player"),
(r"^game ?week","GameWeek"),(r"^incite|^incite pc","inCite PC Gaming"),(r"^xbox nation","Xbox Nation"),
(r"^computer games magazine","Computer Games"),(r"^pc zone","PC Zone"),(r"^arcade$","Arcade"),
(r"^code vault","Code Vault"),(r"^(electronic gaming retail news)","Electronic Gaming Retail News"),
(r"^egm2","EGM2"),(r"^foul","Foul Videogame Subculture"),(r"^video ?games?( player)?$","Video Games"),
(r"^gamefan|^die hard game fan","GameFan"),(r"^nintendo magazine system","Nintendo Magazine System"),
(r"^pcworld","PCWorld"),(r"^dreamcast (magazine|monthly)","Dreamcast Magazine"),(r"^gamesmaster","GamesMaster"),
]
moves=[];dels=[];sg=[];left=[]
g=collections.Counter(title(f) for f in files)
for f in files:
    t=title(f); tl=t.lower()
    if re.match(r"^(electronic gaming monthly|egm\b)",f,re.I) and not re.match(r"^egm2",f,re.I) and not re.match(r"^electronic gaming retail",f,re.I):
        if DEL.search(f) or re.search(r"strategy guide|preview|buyer|supplement|egm_",f,re.I): dels.append(f)
        else: left.append(f)
        continue
    if not DEL_EXC.match(f) and DEL.search(f): dels.append(f);continue
    if re.search(r"buyer'?s? guide",f,re.I): dels.append(f);continue
    if re.search(r'maul manual',f,re.I): sg.append(f);continue
    dest=None
    for rx,d in MAP:
        if re.search(rx,tl): dest=d or 'SKIP';break
    if dest=='SKIP': left.append(f);continue
    if dest is None and not re.search(r"issue|vol|volume|no\.|#",f,re.I) and g[t]<2:
        if SG.search(f): sg.append(f)
        else: left.append(f)
        continue
    if dest is None and SG.search(f) and not re.search(r"issue|vol",f,re.I): sg.append(f);continue
    if dest is None: dest=t
    if dest=="Tips & Tricks":
        m=re.search(r"\b(19|20)\d\d\b",f); dest+="/"+m.group(0) if m else ""
    moves.append((f,dest))
import json;json.dump(dict(moves=moves,dels=dels,sg=sg,left=left),open(sys.argv[2],"w"),indent=0)
c=collections.Counter(d for _,d in moves)
print(len(moves),len(dels),len(sg),len(left))
