"""Second leftover batch from `! 2 Sort`: move clear titles, delete catalogs/promos."""
import os, shutil, time
B = os.path.expanduser("~/mnt/6tb/! Magazines"); SRC = B + "/! 2 Sort"; EN = B + "/! English"
SGD = os.path.expanduser("~/mnt/6tb/! Guides/Strategy Guides (from Magazines)")
MOVES = {
    "FamilyPC (October 1999).cbz": EN + "/FamilyPC",
    "MegaZone 10 (November 1990).cbr": EN + "/MegaZone",
    "gM 007 (August 2000).cbr": EN + "/gM",
    "PCXL (Fall 2007).cbz": EN + "/PCXL",
    "PC Gaming Expert (Winter 1998-1999).cbz": EN + "/PC Gaming Expert",
    "PoJo's Video Game Review Special Edition 2001.cbz": EN + "/PoJo's Video Game Review",
    "Top_Score_newsletter_01.cbz": EN + "/Top Score",
    "Video Game Greatest Hits (July-August 1991).cbz": EN + "/Video Game Greatest Hits",
    "Video_Games_The_Ultimate_Gaming_Magazine_Mortal_Kombat.cbz": EN + "/VideoGames The Ultimate Gaming Magazine",
    "Team EGM (1994).cbz": EN + "/Electronic Gaming Monthly/EGM Specials",
    "Book of Adventure Games.cbz": SGD,
    "Compute's Adventure Game Player's Handbook.cbz": SGD,
    "QuestBusters - Keys to the Kingdoms.cbz": SGD,
    "Secret Code Overload.cbz": SGD,
    "Falcon 3.0 Air Combat (1992).cbz": SGD,
}
DELS = ["Game Players Presents Virgin - The New Games.cbz", "It's An NBA Jam Thing.cbz",
        "Masters of the Game (Acclaim, 1992).cbz", "Microsoft Hellbender (1996).cbz",
        "Mindscape presents Visions.cbz", "Ride the Ocean Wave (1992).cbr",
        "Sony Imagesoft.cbz", "Tecmo Games.cbz"]


def retry(fn, *a):
    err = None
    for _ in range(5):
        try:
            fn(*a)
            return True
        except OSError as e:
            err = e
            time.sleep(2)
    print("FAIL", a, err)
    return False


with open(B + "/sort-moves.tsv", "a") as log, open(B + "/sort-deletes.tsv", "a") as dl:
    for f, dd in MOVES.items():
        s, d = os.path.join(SRC, f), os.path.join(dd, f)
        if not os.path.exists(s):
            print("missing", f); continue
        if os.path.exists(d):
            print("EXISTS", d); continue
        os.makedirs(dd, exist_ok=True)
        if retry(shutil.move, s, d):
            log.write(f"{s}\t{d}\n"); log.flush(); print("moved", f)
    for f in DELS:
        s = os.path.join(SRC, f)
        if not os.path.exists(s):
            print("missing", f); continue
        if retry(os.remove, s):
            dl.write(s + "\n"); dl.flush(); print("deleted", f)
