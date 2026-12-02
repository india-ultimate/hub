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
    prefetched = "partners" in getattr(tournament, "_prefetched_objects_cache", {})
    every = (
        tournament.partners.all() if prefetched else tournament.partners.select_related("partner")
    )
    placements = [p for p in every if p.removed_at is None]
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


class CatalogPartnerSchema(Schema):
    id: int
    slug: str
    name: str
    logo: str | None
    website_url: str
    shop_url: str
    instagram_url: str
    main_link: str
    used_at: int
    editable: bool


class ManagedPlacementSchema(Schema):
    id: int
    partner: CatalogPartnerSchema
    role: str
    note: str
    added_by_iu: bool
    editable: bool
    clicks: dict[str, int]


class PartnerIn(Schema):
    name: str
    website_url: str = ""
    shop_url: str = ""
    instagram_url: str = ""
    main_link: str


class PartnerUpdateIn(Schema):
    name: str | None = None
    website_url: str | None = None
    shop_url: str | None = None
    instagram_url: str | None = None
    main_link: str | None = None


class PlacementIn(Schema):
    partner_id: int
    role: str
    note: str = ""


class PlacementUpdateIn(Schema):
    role: str | None = None
    note: str | None = None


class OrderIn(Schema):
    ids: list[int]
