import datetime
import itertools
import re
import unicodedata
from typing import IO, NamedTuple

from server.accreditation.models import Accreditation
from server.core.models import User

# No \b at the ends: a value can run straight into the next label, as in
# "2 February 2028Date of Expiry:".
CODE = re.compile(r"(?<![0-9])[0-9]{10}[A-Z0-9]{2}(?![0-9])")
LEVEL = re.compile(r"(Standard|Advanced)\s+Accreditation")
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
DATE = re.compile(rf"(?<![0-9])[0-9]{{1,2}}\s+(?:{MONTHS})\s+[0-9]{{4}}(?![0-9])")
OLD_DATE = re.compile(rf"(?:{MONTHS})\s+[0-9]{{1,2}},\s+[0-9]{{4}}")
MAX_PAGES = 3


def name_words(name: str) -> set[str]:
    """The words of a name, without case or accents; initials don't count.

    "D'Souza" gives "dsouza" as well as "souza", so it matches either way
    it was typed.
    """
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    words = set()
    for word in re.split(r"[\s.,]+", plain.casefold()):
        words.add(re.sub(r"['\u2019-]", "", word))
        words.update(re.split(r"['\u2019-]", word))
    return {word for word in words if len(word) > 1}


def name_keys(name: str) -> set[str]:
    """name_words, plus each pair of neighbouring words run together; initials aren't paired."""
    parts = name.split()
    pairs = (a + b for a, b in itertools.pairwise(parts) if len(a) > 1 and len(b) > 1)
    return name_words(name) | name_words(" ".join(pairs))


class Certificate(NamedTuple):
    name: str
    code: str | None
    level: Accreditation.AccreditationLevel
    issued: datetime.date
    expires: datetime.date

    def is_for(self, user: User) -> bool:
        """Whether the name on it shares at least one word with the user's."""
        return bool(name_keys(self.name) & name_keys(f"{user.first_name} {user.last_name}"))


def read_certificate(pdf: IO[bytes]) -> Certificate | str:
    """The details on a WFDF certificate, or why it can't be read as one.

    pypdf reads the labels out apart from their values, so each value is
    found by its shape instead, and the earlier of the two dates is the
    date of issue. A certificate printed to PDF can spill onto a few
    pages; more than that isn't one.

    A WFDF Academy certificate has a Certificate Code and its name on the
    first line. One from the old rules.wfdf.sport site has no code, the
    name after "awarded to", and dates written "May 20, 2026".
    """
    from pypdf import PdfReader

    try:
        pages = PdfReader(pdf).pages
        if len(pages) > MAX_PAGES:
            return f"{len(pages)} pages"
        text = "\n".join(page.extract_text() for page in pages)
        lines = [line.strip() for line in text.split("\n") if line.strip()]
        codes = set(CODE.findall(text))
        old = not codes and "awarded to" in lines
        name = lines[lines.index("awarded to") + 1] if old else lines[0]
        levels = set(LEVEL.findall(text))
        found = (OLD_DATE if old else DATE).findall(text)
        fmt = "%B %d, %Y" if old else "%d %B %Y"
        parsed = {
            datetime.datetime.strptime(" ".join(d.split()), fmt) for d in found  # noqa: DTZ007
        }
        dates = sorted(d.date() for d in parsed)
    # Anything at all: the PDF is an upload, and pypdf raises more than its own errors.
    except Exception as e:
        return f"unreadable ({type(e).__name__})"

    if not old and len(codes) != 1:
        return f"{len(codes)} certificate codes"
    if len(levels) != 1:
        return f"{len(levels)} levels"
    if len(dates) != 2:  # noqa: PLR2004
        return f"{len(dates)} dates"

    level = (
        Accreditation.AccreditationLevel.ADVANCED
        if levels == {"Advanced"}
        else Accreditation.AccreditationLevel.STANDARD
    )
    return Certificate(name, None if old else codes.pop(), level, dates[0], dates[1])
