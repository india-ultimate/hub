from ninja import Schema

from server.partners.models import TournamentPartner
from server.tournament.models import Tournament


class PublicPartnerLinkSchema(Schema):
    kind: str
    href: str


class PublicPartnerSchema(Schema):
    id: int
    role: str
    short_role: str
    note: str
    name: str
    logo: str | None
    main: str
    links: list[PublicPartnerLinkSchema]


def go_href(placement: TournamentPartner, link: str) -> str:
    return f"/api/partners/go/{placement.id}/{link}"


def public_partners(tournament: Tournament) -> list[PublicPartnerSchema]:
    """Live placements in order. Hrefs go through Hub's redirect, never the partner's own URL."""
    placements = [p for p in tournament.partners.all() if p.removed_at is None]
    return [
        PublicPartnerSchema(
            id=p.id,
            role=p.role,
            short_role=p.short_role,
            note=p.note,
            name=p.partner.name,
            logo=p.partner.logo.url if p.partner.logo else None,
            main=go_href(p, p.partner.main_link),
            links=[
                PublicPartnerLinkSchema(kind=link, href=go_href(p, link))
                for link in p.partner.links()
            ],
        )
        for p in sorted(placements, key=lambda p: (p.order, p.id))
    ]
