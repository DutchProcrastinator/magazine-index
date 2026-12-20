#!/usr/bin/env python3
"""One-off: pre-fill series.genres for the Magazines library (only series whose genres are empty).

Run on LXC 305: sudo -u magindex /opt/magazine-index/.venv/bin/python -I set_genres.py /var/lib/magazine-index/magindex.sqlite [--apply]
Genres are a first guess from the magazine's name/history; fix them in the series details.
"""
import sqlite3
import sys

N, PS, SEGA, XB, PC, MULTI = "Nintendo", "PlayStation", "Sega", "Xbox", "PC", "Multi-format"
ATARI, CBM, APPLE, SIN, HH, ARC, OTHER = "Atari", "Commodore & Amiga", "Apple & Mac", "Sinclair", "Handheld", "Arcade", "3DO & other"
NR, OFF, TIPS, RETRO, TRADE, DEV, NEWS, COMP, ONLINE = ("News & reviews", "Official magazine", "Tips & cheats", "Retro",
                                                       "Trade & industry", "Developer", "Company newsletter",
                                                       "Computing", "Online & internet")

G = {
    "1-Up": [MULTI, NR], "3DO Magazine": [OTHER, NR], "64 Extreme": [N, NR], "64 Magazine": [N, NR],
    "@Gamer": [MULTI, NR], "A+": [APPLE, COMP], "Acclaim Masters of the Game": [MULTI, NEWS],
    "Ahoy!": [CBM, COMP], "Amiga CD32 Gamer": [CBM, NR], "Amiga Format": [CBM, NR, COMP], "Amiga World": [CBM, COMP],
    "Analog": [ATARI, COMP], "Antic": [ATARI, COMP], "Arcade": [MULTI, NR], "Arcade Express": [MULTI, ARC, NR],
    "Arcadia": [MULTI, NR], "Atari Age": [ATARI, NEWS], "Atari Coin Connection": [ATARI, ARC, NEWS],
    "Atari Explorer": [ATARI, COMP, OFF], "Atari Pro": [ATARI, NR], "Atari User": [ATARI, COMP], "Atari World": [ATARI, COMP],
    "Atarian": [ATARI, NEWS], "Beyond Gaming": [MULTI, NR], "CD-ROM Today": [PC, NR, COMP], "COMPUTE!": [COMP, MULTI],
    "Capcom Nation": [MULTI, NEWS], "Code Vault": [MULTI, TIPS], "ColecoVision Experience": [OTHER, NEWS],
    "Commodore Power Play": [CBM, NR], "Compute!'s Gazette": [CBM, COMP], "Computer Fun": [PC, NR],
    "Computer Game Review": [PC, NR], "Computer Gamer": [MULTI, NR], "Computer Games": [PC, NR],
    "Computer Games Strategy Plus": [PC, NR], "Computer Gaming World": [PC, NR], "Computer Player": [PC, NR],
    "Computer Power User": [PC, COMP], "Computer and Video Games": [MULTI, NR], "Control": [MULTI, NR],
    "CyberSurfer": [ONLINE], "DC-UK": [SEGA, NR], "Dreamcast Magazine": [SEGA, NR], "Duo World": [OTHER, NR],
    "Dynamite": [MULTI], "E-on The Official Eve-Online Magazine": [PC, OFF], "EDGE": [MULTI, NR, TRADE],
    "EGM2": [MULTI, NR, TIPS], "Electric Brain": [MULTI, NR], "Electronic Entertainment": [MULTI, NR],
    "Electronic Fun with Computers & Games": [MULTI, NR], "Electronic Game Player": [MULTI, NR],
    "Electronic Games": [MULTI, NR], "Electronic Games Hotline": [MULTI, NR], "Electronic Games LC2": [MULTI, NR],
    "Electronic Gaming Monthly": [MULTI, NR], "Electronic Gaming Retail News": [MULTI, TRADE], "Enter": [MULTI, NR],
    "Expert Codebook": [MULTI, TIPS], "Expert Gamer": [MULTI, TIPS], "Extreme Playstation": [PS, NR],
    "FamilyPC": [PC, COMP], "Flux": [MULTI], "Fusion": [MULTI], "GB Action": [N, HH, NR], "GBX": [N, HH, NR],
    "GMR": [MULTI, NR], "Game Buyer": [MULTI, NR], "Game Developer": [DEV, TRADE],
    "Game Genie Code Update": [MULTI, TIPS], "Game Informer": [MULTI, NR], "Game Intelligence": [MULTI, NR],
    "Game On!": [MULTI, NR], "Game Play 128": [CBM, NR], "Game Players": [MULTI, NR], "Game Zone": [MULTI, NR],
    "GameFan": [MULTI, NR], "GameNow": [MULTI, NR], "GamePro": [MULTI, NR], "GamePro UK": [MULTI, NR],
    "GameRoom": [ARC, TRADE], "GameSide": [MULTI, NR], "GameWeek": [MULTI, TRADE], "Gameplay RPG": [MULTI, NR],
    "Gamers Republic": [MULTI, NR], "Games Domain Offline": [PC, ONLINE], "Games TM": [MULTI, NR],
    "Games for Windows": [PC, NR, OFF], "GamesMaster": [MULTI, NR, TIPS], "Girls of Gaming": [MULTI],
    "Hot Tips": [MULTI, TIPS], "IGN64.com The Magazine": [N, NR], "Inside EA Sports": [MULTI, NEWS],
    "Inside EASN": [MULTI, NEWS], "Intelligent Gamer": [MULTI, NR], "Intelligent Gamer's Fusion": [MULTI, NR],
    "InterAction": [PC, NEWS], "Killer Instinct Nintendo Power Exclusive Edition": [N, OFF, TIPS],
    "Maximum PC": [PC, COMP], "Mean Machines Sega": [SEGA, NR], "Mega": [SEGA, NR], "Mega Play": [SEGA, NR],
    "Mega Power": [SEGA, NR], "MegaFan": [SEGA, NR], "MegaZone": [MULTI, NR], "Megatech": [SEGA, NR],
    "Microsoft Combat Flight Simulator": [PC, TIPS], "Monthly Nintendo Power": [N, OFF], "N64": [N, NR],
    "N64 Magazine": [N, NR], "N64 Pro": [N, NR], "NG Namco Community Magazine": [MULTI, NEWS],
    "NG Namco Community Magazine Monthly": [MULTI, NEWS], "NGamer": [N, NR], "NHL PowerPlay": [MULTI],
    "NewType Gaming": [MULTI, NR], "Nexoft News": [MULTI, NEWS], "Next Generation": [MULTI, NR, TRADE],
    "Next Level": [MULTI, NR], "Next Level Extra": [MULTI, NR], "Nintendo Fun Club News": [N, OFF, NEWS],
    "Nintendo Fun Vision": [N, OFF], "Nintendo Game Zone": [N, NR], "Nintendo Magazine System": [N, NR, OFF],
    "Nintendo Official Magazine": [N, NR, OFF], "Nintendo Power": [N, OFF, TIPS], "Numb Thumb News": [MULTI],
    "Odyssey Adventure": [OTHER, NEWS], "Official Playstation 2 Magazine UK": [PS, OFF, NR],
    "Official Sega Dreamcast Magazine": [SEGA, OFF, NR], "Official UK PlayStation Magazine": [PS, OFF, NR],
    "Official UK XBox Magazine": [XB, OFF, NR], "Official US PlayStation Magazine": [PS, OFF, NR],
    "Official Xbox Magazine": [XB, OFF, NR], "Online Arena": [ONLINE], "P.S.X．": [PS, NR], "PC Accelerator": [PC, NR],
    "PC Attack": [PC, NR], "PC Entertainment": [PC, NR], "PC Format": [PC, COMP], "PC Gameplay": [PC, NR],
    "PC Gamer UK": [PC, NR], "PC Gamer USA": [PC, NR], "PC Games": [PC, NR], "PC Gaming Expert": [PC, NR],
    "PC Player": [PC, NR], "PC Plus": [PC, COMP], "PC Review": [PC, NR], "PC Zone": [PC, NR], "PCWorld": [PC, COMP],
    "PCXL": [PC, NR], "PLAY": [MULTI, NR], "PS Max": [PS, NR], "PSExtreme": [PS, NR], "PSM": [PS, NR],
    "PSM2": [PS, NR], "PSX": [PS, NR], "Planet Game Boy": [N, HH, NR], "Platinum Ultimate PC": [PC, NR],
    "Play (UK)": [PS, NR], "Play Meter": [ARC, TRADE], "Play Meter Update Edition": [ARC, TRADE],
    "Play Online": [PS, NR], "PlayStation Pro": [PS, NR], "PlayStation The Official Magazine": [PS, OFF, NR],
    "PoJo's Unofficial Pokémon News & Price Guide Monthly": [N], "PoJo's Video Game Review": [MULTI, NR],
    "Pocket Gamer": [HH, NR], "Pocket Games": [HH, NR], "Pokémon Power": [N, OFF], "Polygon": [MULTI, NR],
    "Power Unlimited": [MULTI, NR], "Pure Nintendo Magazine": [N, NR], "Q64": [N, NR], "R-Zone": [OTHER, HH],
    "RETRO": [RETRO, MULTI], "RIP": [MULTI], "RePlay": [ARC, TRADE], "Retro Gamer": [RETRO, MULTI],
    "S The Sega Magazine": [SEGA, NR], "S.W.A.T.Pro": [MULTI, TIPS], "SCROLL": [RETRO, MULTI], "SNES Force": [N, NR],
    "ST Format": [ATARI, NR, COMP], "ST Source": [ATARI, COMP], "STart": [ATARI, COMP], "Saturn Plus": [SEGA, NR],
    "Saturn Power": [SEGA, NR], "Secrets of the Games Series - Sega Genesis Secrets": [SEGA, TIPS],
    "Sega Challenge": [SEGA, NR], "Sega Force": [SEGA, NR], "Sega Master Force": [SEGA, NR], "Sega Power": [SEGA, NR],
    "Sega Pro": [SEGA, NR], "Sega Visions": [SEGA, OFF], "Sega XS": [SEGA, NR], "Sheep": [MULTI],
    "Sierra InterAction": [PC, NEWS], "Silicon Magazine": [MULTI], "Station": [PS, NR],
    "Sunsoft Game Time News": [MULTI, NEWS], "Super Action": [N, NR], "Super Control": [N, NR],
    "Super Gamer": [MULTI, NR], "Super Gaming": [MULTI, NR], "Super Play": [N, NR], "Super Power": [N, NR],
    "Super Pro": [N, NR], "SuperGame": [MULTI, NR], "Surge": [MULTI], "Syzygy Magazine": [RETRO, ATARI],
    "TV Gamer": [MULTI, NR], "Taito Times": [MULTI, NEWS], "The Adventures of GamePro": [MULTI],
    "The Cursor": [CBM, COMP], "The Fighter's Edge": [MULTI, TIPS], "The Gamer": [MULTI, NR],
    "The Games Machine": [MULTI, NR], "The HuBee Network USA": [OTHER], "The Net": [ONLINE],
    "The Super Famicom": [N, NR], "The Team Sega Newsletter": [SEGA, NEWS], "Tips & Tricks": [MULTI, TIPS],
    "Top Score": [ATARI, NEWS], "Total 64": [N, NR], "Total Game Boy": [N, HH, NR], "Total Gamer": [MULTI, NR],
    "Total Playstation": [PS, NR], "Total Saturn": [SEGA, NR], "Total!": [N, NR], "TurboForce": [OTHER, NR],
    "TurboPlay": [OTHER, NR], "Ultimate Future Games": [MULTI, NR], "Ultimate Gamer": [MULTI, NR],
    "Ultimate PC": [PC, NR], "Ultra Game Players": [MULTI, NR], "VSIXTYFOUR": [N, NR],
    "Video Game Greatest Hits": [MULTI], "Video Games": [MULTI, NR], "Video Games Underground": [MULTI, NR],
    "Video and Computer Gaming Illustrated": [MULTI, NR], "VideoGame Advisor": [MULTI, NR],
    "VideoGames & Computer Entertainment": [MULTI, NR], "VideoGames The Ultimate Gaming Magazine": [MULTI, NR],
    "Videogaming & Computergaming Illustrated": [MULTI, NR], "Videogaming Illustrated": [MULTI, NR],
    "Vidiot": [MULTI, NR], "XGamer": [MULTI, NR], "Xbox Live Gamer": [XB, NR], "Xbox Nation": [XB, NR],
    "Xtreme PC": [PC, NR], "Your Sinclair": [SIN, NR], "ePlay": [MULTI, NR], "gM": [MULTI, NR],
    "inCider": [APPLE, COMP], "inCite PC Gaming": [PC, NR],
}


def main(db, apply):
    con = sqlite3.connect(db)
    rows = con.execute("SELECT s.id, s.name FROM series s JOIN library l ON l.id=s.library_id"
                       " WHERE l.kind='magazines' AND (s.genres IS NULL OR s.genres='')").fetchall()
    unknown = []
    n = 0
    for sid, name in rows:
        gs = G.get(name)
        if not gs:
            unknown.append(name)
            continue
        n += 1
        if apply:
            con.execute("UPDATE series SET genres=? WHERE id=?", (", ".join(gs), sid))
    if apply:
        con.commit()
    print(f"{n} series {'set' if apply else 'to set'}; no mapping for: {', '.join(unknown) or '-'}")


if __name__ == "__main__":
    main(sys.argv[1], "--apply" in sys.argv)
