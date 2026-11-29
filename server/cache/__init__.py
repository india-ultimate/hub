"""A cache, shared by every app machine, for the public pages.

Each page belongs to one tournament, one player, or the lists of all
tournaments, and is kept for an hour under a stamp: that scope's version, a
global epoch and today's IST date.

- Request path: `middleware` resolves the URL, `routes` says which
  tournament or player the page belongs to (if it's allowlisted at all), and
  `store` gives that stamp, read once before the view runs. A page stored
  under that stamp, whose recorded dependencies (a profile's tournaments)
  are still current, is served without touching the database; otherwise
  the view runs and a 200 GET is stored.
- Write path: `invalidation` hooks every model a public page shows. A write
  bumps its tournaments' and players' versions in `store` once the
  transaction commits, so the next GET is fresh.
- Safety net: `net` watches every write statement on the connection. A write
  to a watched table that no hook covered bumps the global epoch once per
  committed transaction, so no write path can leave a page stale.
- Fail-open: every call to Redis goes through `store.safe`. An error logs
  once, counts as a miss, and skips the cache for 5 s; with Redis
  unreachable, or not configured, every page comes from the database.

Dependencies run one way: middleware -> routes -> store, and
invalidation -> net -> store. Only `store` talks to the cache backend.
"""
