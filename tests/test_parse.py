from magindex.parse import parse_path


def p(name, folder="! English/X"):
    return parse_path(f"{folder}/{name}")


def test_standard():
    r = p("EDGE Issue 042 (February 1997).cbz", "! English/EDGE/1997")
    assert (r.series, r.language, r.issue, r.year, r.month) == ("EDGE", "English", "42", 1997, 2)


def test_volume_number():
    r = p("Compute! Issue 076 Vol. 8 No. 9 (September 1986).cbz")
    assert (r.issue, r.volume, r.year, r.month) == ("76", 8, 1986, 9)


def test_range_and_typo_month():
    assert p("@Gamer Issue 06 (January-February 2011).cbz").month == 1
    assert p("@Gamer Issue 19 (Mai 2012).cbz").month == 5


def test_season_spanning_years():
    r = p("PC Gaming Expert (Winter 1998-1999).cbz")
    assert (r.year, r.month) == (1998, 12)


def test_bare_issue_and_unparenthesised_date():
    assert p("XBox Nation 08 (June-July 2003).cbr").issue == "8"
    r = p("Total Gamer (Canada) April 2002.cbz")
    assert (r.year, r.month, r.date_label) == (2002, 4, "April 2002")


def test_year_folder_fallback_and_series_from_filename():
    assert p("Sega XS Issue 19.cbr", "! English/Sega XS/1999").year == 1999
    r = parse_path("Banjo-Kazooie - Prima's Official Strategy Guide (1998).cbz")
    assert r.series == "Banjo-Kazooie - Prima's Official Strategy Guide" and r.language is None


def test_loose_names():
    r = p("PC Gamer 2008-05.cbr", "! English/PC Gamer USA/2008")
    assert (r.year, r.month, r.issue) == (2008, 5, None)
    assert p("cgw_167_text.pdf").issue == "167"
    assert p("Retro Gamer 272.pdf").issue == "272"
    assert p("Retro Gamer №44_downmagaz.net.pdf").issue == "44"
    r = p("EDGE-077-AUT-1999.pdf")
    assert (r.issue, r.year, r.month) == ("77", 1999, 9)


def test_two_digit_year_with_apostrophe():
    r = p("PCZONE - 052 (July '97) Page 001 converted.pdf", "! English/PC Zone")
    assert (r.issue, r.year, r.month) == ("52", 1997, 7)
    assert p("PCZONE - 24 (Mar '95) text.pdf").year == 1995


def test_jaargang_folders_and_volume_dot_number():
    r = parse_path("! Dutch/Power Unlimited/jaargangen/12/124.PDF")
    assert (r.series, r.volume, r.issue) == ("Power Unlimited", 12, "124")
    r = p("cgw_2.3.pdf", "! English/Computer Gaming World")
    assert (r.volume, r.issue) == (2, "3")
    assert p("cgw_101_text.pdf").issue == "101"


def test_kind_from_names():
    assert p("EGM 1997 E3 Supplement.cbr", "! English/Electronic Gaming Monthly/EGM Supplements").kind == "supplement"
    assert p("Team EGM (1994).cbz", "! English/Electronic Gaming Monthly/EGM Specials").kind == "special"
    assert p("PC Gamer Annual 2019 (Volume 2).pdf", "! English/PC Gamer USA/2019").kind == "annual"
    assert p("The Nes Book 2ed. 2019.pdf", "! English/Retro Gamer/Specials").kind == "special"
    assert p("Retro Gamer -The N64 Book.pdf", "! English/Retro Gamer").kind == "special"
    assert p("GamePro Hot Tips Vol. 7.pdf", "! English/GamePro Specials").kind == "special"
    # title words in numbered issues don't make a special
    assert p("Game Players Nintendo Guide Issue 15 (June-July 1990).cbz", "! English/Game Players").kind is None
    assert p("Arcade - The Videogame Magazine 04 (Mar 1999) Football Special.pdf", "! English/Arcade").kind is None
    assert p("EDGE Issue 042 (February 1997).cbz", "! English/EDGE/1997").kind is None


def test_full_dates():
    from magindex.parse import day_of
    assert [day_of(t) for t in ("Billboard 1960-01-04", "Radio Times January 4, 1960", "Billboard (14 Jan 1960)",
                                "x 19600104", "Edge 043 (March 1997)", "BYTE 1985-09", "May 1985", None)] \
        == [4, 4, 14, 4, None, None, None, None]
    p = parse_path("! English/Radio Times/Radio Times January 4, 1960.pdf")
    assert (p.issue, p.year, p.month) == (None, 1960, 1)
    p = parse_path("! English/Radio News/Radio News Issue 003 (March 1923).pdf")
    assert (p.issue, p.year, p.month) == ("3", 1923, 3)


def ymi(name, folder="! English/Foo"):
    r = p(name, folder)
    return r.issue, r.year, r.month


def test_bare_years_before_1960():
    assert ymi("Foo 1955.pdf") == (None, 1955, None) and ymi("Foo 1960.pdf") == (None, 1960, None)
    assert p("Foo 1955.pdf", "! English/Foo").date_label == "1955"
    assert ymi("Foo 12 1955.pdf") == ("12", 1955, None) and ymi("Foo Issue 12 - 1955.pdf") == ("12", 1955, None)
    assert ymi("Foo 1955 March.pdf") == (None, 1955, 3)
    assert ymi("Foo 1955.pdf", "! English/Foo/1955") == (None, 1955, None)
    assert ymi("Foo 1955.pdf", "! English/Foo/1998") == ("1955", 1998, None)      # number 1955 of a weekly
    assert ymi("Foo 110 Battlefield 1942 demo.pdf") == ("110", None, None)
    assert ymi("Foo Issue 3.pdf", "! English/Foo/1899") == ("3", 1899, None)
    assert parse_path("Battlefield 1942 - Prima.pdf").year is None                # a game guide


def test_month_names_in_titles():
    for name in ("Devil May Cry 3 - Prima.pdf", "Before the Fall.pdf", "Cold Winter - Prima.pdf", "March Madness 2007.pdf"):
        assert parse_path(name).month is None and p(name, "! English/Foo").month is None, name
    assert ymi("Winter Games 12.pdf", "! English/Winter Games") == ("12", None, None)
    assert ymi("Winter Games 1985.pdf", "! English/Winter Games") == (None, 1985, None)
    assert ymi("Winter Games 12 (May 1985).pdf", "! English/Winter Games") == ("12", 1985, 5)
    # Real months without a date between brackets
    assert ymi("Foo March.pdf", "! English/Foo/1999") == (None, 1999, 3)
    assert ymi("Foo 12 June-July.pdf") == ("12", None, 6) and ymi("foo_12_aug_text.pdf") == ("12", None, 8)
    assert ymi("Foo Dec 24 1998.pdf") == (None, 1998, 12) and ymi("Foo 1998-Autumn.pdf") == (None, 1998, 9)
