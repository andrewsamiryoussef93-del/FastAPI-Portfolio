import re
import urllib.parse

from sqlalchemy import Column, Integer, String, Text, Boolean
from sqlalchemy.orm import validates

from database import Base


def _strip_markdown_for_excerpt(text: str) -> str:
    """Verwijdert veelvoorkomende Markdown uit tekst voor een platte samenvatting."""
    s = text
    # Codeblokken en inline code weg
    s = re.sub(r"```[\s\S]*?```", " ", s)
    s = re.sub(r"`[^`]*`", " ", s)
    # Koppen aan het begin van een regel (# t/m ######)
    s = re.sub(r"^#{1,6}\s+.*$", " ", s, flags=re.MULTILINE)
    # Vette tekst **...** en __...__
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"__(.+?)__", r"\1", s)
    # Links [tekst](url) → tekst
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    return s


def _validate_url(value: str | None, field: str, *, max_len: int = 500) -> str | None:
    """
    Gedeelde URL-validatie: optioneel veld, max lengte, alleen http(s) met host.
    Blokkeert javascript:, data: en andere niet-http(s)-schema's.
    """
    if value is None:
        return None
    if isinstance(value, str):
        v = value.strip()
        if not v:
            return None
        if len(v) > max_len:
            raise ValueError(f"{field} mag maximaal {max_len} tekens zijn.")
        parsed = urllib.parse.urlparse(v)
        if parsed.scheme not in ("http", "https"):
            raise ValueError(
                f"{field} moet met http:// of https:// beginnen "
                f"(ontvangen schema: {parsed.scheme!r})."
            )
        if not parsed.netloc:
            raise ValueError(f"{field} moet een geldige host bevatten.")
        return v
    return value


class Project(Base):
    """Portfolio project with Markdown description and optional links."""

    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    tech_stack = Column(String(500), nullable=False)
    github_link = Column(String(500), nullable=True)
    live_link = Column(String(500), nullable=True)
    image_url = Column(String(500), nullable=True)
    extra_images = Column(Text, nullable=True)
    is_featured = Column(Boolean, default=False, nullable=False)
    display_order = Column(Integer, default=0, nullable=False)

    @property
    def tech_list(self):
        """Comma-separated tech_stack as a list of trimmed strings."""
        return [t.strip() for t in self.tech_stack.split(",") if t.strip()]

    @property
    def extra_image_list(self) -> list[str]:
        """Comma-separated extra_images as a list of trimmed strings."""
        if not self.extra_images:
            return []
        return [p.strip() for p in self.extra_images.split(",") if p.strip()]

    @property
    def excerpt(self) -> str:
        """Short plain-text preview for cards and meta (from Markdown body)."""
        stripped = _strip_markdown_for_excerpt(self.description)
        plain = " ".join(stripped.split())
        if len(plain) <= 160:
            return plain
        cut = plain[:157].rsplit(" ", 1)[0]
        return f"{cut}…" if cut else plain[:157] + "…"

    @validates("image_url")
    def validate_image_url(self, key, value):
        """Basisvalidatie: optioneel, max lengte, alleen http(s) met host."""
        return _validate_url(value, "image_url")

    @validates("github_link")
    def validate_github_link(self, key, value):
        """Basisvalidatie: optioneel, max lengte, alleen http(s) met host."""
        return _validate_url(value, "github_link")

    @validates("live_link")
    def validate_live_link(self, key, value):
        """Basisvalidatie: optioneel, max lengte, alleen http(s) met host."""
        return _validate_url(value, "live_link")

    @validates("extra_images")
    def validate_extra_images(self, key, value):
        """
        Optioneel veld: één doorlopende tekst (geen per-item-validatie).

        Vaak zet je er meerdere paden of URL’s in, gescheiden door komma’s — dat mag.
        Een komma ergens in de tekst (bijv. in een querystring of bestandsnaam) is ook
        toegestaan; we splitsen hier niet en keuren geen segment af.
        """
        if value is None:
            return None
        if not isinstance(value, str):
            return value
        v = value.strip()
        if not v:
            return None
        if len(v) > 50000:
            raise ValueError("extra_images mag maximaal 50000 tekens zijn.")
        return v
