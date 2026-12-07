"""Reference tables for matching.

NICKNAMES: authored in-house from common English given-name diminutives (see
THIRD_PARTY_DATA.md). A candidate openly licensed dataset was evaluated but had no
license file, so it was NOT used. Replace with a licensed dataset before launch.

COMMON_SURNAMES: rank-ordered most common US surnames per the US Census Bureau 2010
surname file (public domain). Only the rank bucket is used, not frequencies. # VERIFY
against the official file when the full table is imported.
"""

from __future__ import annotations

_NICKNAME_GROUPS: tuple[tuple[str, ...], ...] = (
    ("WILLIAM", "BILL", "BILLY", "WILL", "WILLIE", "LIAM"),
    ("ROBERT", "BOB", "BOBBY", "ROB", "ROBBIE", "BERT"),
    ("RICHARD", "RICK", "RICKY", "DICK", "RICH", "RICHIE"),
    ("JAMES", "JIM", "JIMMY", "JAMIE"),
    ("JOHN", "JACK", "JOHNNY", "JON"),
    ("JOSEPH", "JOE", "JOEY"),
    ("THOMAS", "TOM", "TOMMY"),
    ("CHARLES", "CHARLIE", "CHUCK", "CHAS"),
    ("MICHAEL", "MIKE", "MIKEY", "MICKEY"),
    ("DAVID", "DAVE", "DAVEY"),
    ("DANIEL", "DAN", "DANNY"),
    ("MATTHEW", "MATT"),
    ("CHRISTOPHER", "CHRIS", "TOPHER"),
    ("ANTHONY", "TONY"),
    ("EDWARD", "ED", "EDDIE", "TED", "TEDDY", "NED"),
    ("STEVEN", "STEVE", "STEVIE"),
    ("STEPHEN", "STEVE", "STEVIE"),
    ("NICHOLAS", "NICK", "NICKY"),
    ("ALEXANDER", "ALEX", "AL", "SANDY"),
    ("BENJAMIN", "BEN", "BENNY"),
    ("SAMUEL", "SAM", "SAMMY"),
    ("TIMOTHY", "TIM", "TIMMY"),
    ("GREGORY", "GREG"),
    ("KENNETH", "KEN", "KENNY"),
    ("RONALD", "RON", "RONNIE"),
    ("DONALD", "DON", "DONNIE"),
    ("GERALD", "GERRY", "JERRY"),
    ("PATRICK", "PAT", "PADDY"),
    ("PETER", "PETE"),
    ("ANDREW", "ANDY", "DREW"),
    ("JOSHUA", "JOSH"),
    ("JONATHAN", "JON", "JONNY"),
    ("NATHANIEL", "NATE", "NAT"),
    ("ZACHARY", "ZACH", "ZACK"),
    ("ELIZABETH", "LIZ", "LIZZIE", "BETH", "BETSY", "BETTY", "ELIZA", "LIBBY"),
    ("MARGARET", "MAGGIE", "MEG", "PEGGY", "MARGE", "GRETA"),
    ("KATHERINE", "KATE", "KATIE", "KATHY", "KAT", "KAY"),
    ("CATHERINE", "CATHY", "CATE", "KATE"),
    ("JENNIFER", "JEN", "JENNY"),
    ("JESSICA", "JESS", "JESSIE"),
    ("PATRICIA", "PAT", "PATTY", "TRISH", "TRICIA"),
    ("SUSAN", "SUE", "SUSIE"),
    ("DEBORAH", "DEB", "DEBBIE"),
    ("REBECCA", "BECKY", "BECCA"),
    ("ABIGAIL", "ABBY", "GAIL"),
    ("VICTORIA", "VICKY", "TORI"),
    ("CHRISTINE", "CHRIS", "CHRISSY", "TINA"),
    ("BARBARA", "BARB", "BARBIE"),
    ("DOROTHY", "DOT", "DOTTIE"),
    ("SAMANTHA", "SAM", "SAMMY"),
    ("ALEXANDRA", "ALEX", "SANDRA", "LEXI"),
    ("PAMELA", "PAM"),
    ("KIMBERLY", "KIM"),
    ("CYNTHIA", "CINDY"),
    ("TERESA", "TERRY", "TESS"),
    ("JUDITH", "JUDY"),
)

NICKNAME_TO_GROUPS: dict[str, frozenset[str]] = {}
for _group in _NICKNAME_GROUPS:
    for _name in _group:
        NICKNAME_TO_GROUPS[_name] = NICKNAME_TO_GROUPS.get(_name, frozenset()) | frozenset(_group)


def nickname_equivalents(first: str) -> frozenset[str]:
    """All names in any group containing `first` (excluding itself)."""
    return NICKNAME_TO_GROUPS.get(first, frozenset()) - {first}


def are_nickname_equivalent(a: str, b: str) -> bool:
    return bool(a) and bool(b) and b in NICKNAME_TO_GROUPS.get(a, frozenset())


COMMON_SURNAMES: tuple[str, ...] = (
    "SMITH",
    "JOHNSON",
    "WILLIAMS",
    "BROWN",
    "JONES",
    "GARCIA",
    "MILLER",
    "DAVIS",
    "RODRIGUEZ",
    "MARTINEZ",
    "HERNANDEZ",
    "LOPEZ",
    "GONZALEZ",
    "WILSON",
    "ANDERSON",
    "THOMAS",
    "TAYLOR",
    "MOORE",
    "JACKSON",
    "MARTIN",
    "LEE",
    "PEREZ",
    "THOMPSON",
    "WHITE",
    "HARRIS",
    "SANCHEZ",
    "CLARK",
    "RAMIREZ",
    "LEWIS",
    "ROBINSON",
    "WALKER",
    "YOUNG",
    "ALLEN",
    "KING",
    "WRIGHT",
    "SCOTT",
    "TORRES",
    "NGUYEN",
    "HILL",
    "FLORES",
    "GREEN",
    "ADAMS",
    "NELSON",
    "BAKER",
    "HALL",
    "RIVERA",
    "CAMPBELL",
    "MITCHELL",
    "CARTER",
    "ROBERTS",
)
_SURNAME_RANK: dict[str, int] = {n: i + 1 for i, n in enumerate(COMMON_SURNAMES)}


def surname_frequency_penalty(last_norm: str) -> float:
    """0–0.25 penalty (BLUEPRINT §9.4 f_name_freq). Bucketed by rank."""
    rank = _SURNAME_RANK.get(last_norm)
    if rank is None:
        return 0.0
    if rank <= 10:
        return 0.10
    if rank <= 25:
        return 0.07
    return 0.05
