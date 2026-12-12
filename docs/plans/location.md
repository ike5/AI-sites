# Searching by location

**Status:** searching by distance on one site is built: coordinate checks, `near`, `within`, `sort=distance`,
distance through a reference, `distance_m`, `no_location`, rounding, keeping `near` out of the access log, the
street cart example and its scenario test (build list items 1 and 2). The POST form, positions at another time,
the host-wide index, `category` and service areas are not built.

## The goal

A person asks their AI "hot dog carts within 1 km of where I am", and the AI gets the answer in one request: the
carts that are within 1 km, nearest first, each with its distance, where it is today and whether it is open now.

The same search should work on one site ("which of this pharmacy's branches are near me") and across every site a
host serves ("which carts on this host are near me").

## Today

- The `Place` kind already has `latitude` and `longitude` (`aisites/kinds.py`), mapped to schema.org.
- `Business` links to a `Place`, and offers, notices and hours can link to places too.
- Filters compare one field at a time: `eq`, `ne`, `gt`, `gte`, `lt`, `lte`, `has` (`aisites/reading.py`). An AI
  could approximate a box with `latitude.gte` and friends, but nothing measures distance or sorts by it.
- Coordinates are not checked to be in range.
- The street cart example (`examples/hotdog_cart.py`) has an address but no coordinates.
- Asking across a host (`/ask/{Kind}`) reads each site in turn, at most 50 per request, which suits tens of sites
  (`aisites/host_ask.py`, `docs/hosting.md`).

## How an AI asks

Two new options on any list or question whose records have a location:

```
GET /ask/Place?q=hot+dog&near=32.5321,-117.0368&within=1km
GET /collections/places?near=32.5321,-117.0368&within=500m&sort=distance
```

| Option | Meaning |
|---|---|
| `near=lat,lng` | The point to measure from, in decimal degrees |
| `within=` | A distance with its unit: `m`, `km` or `mi`. Records farther away are left out |
| `sort=distance` | Nearest first. The default when `near` is given |

Each result gets `distance_m`, the distance in metres, rounded to the nearest 10 m.

**Records that do not hold coordinates themselves.** A notice or an offer is at a place, not at coordinates. When
`near` is used on a structure that links to places, the distance is measured to the linked place, the same way a
filter already reaches through a link (`place.city`). If a structure links to more than one place, the asker names
the link: `near.via=pickup_place`.

**Combining with what already exists.** `near` works with `q` (word matching), the other filters and `follow`, so
"carts within 1 km, with whether each is open now" stays one request: `near=…&within=1km&follow=hours`. Following a
place's hours already returns `open_now` (`aisites/timeview.py`).
Records with no coordinates are left out of a `near` search and counted in the answer (`no_location: 3`), so an AI
knows the list may be incomplete.

## Where the person is

The engine never works out where someone is. Their AI does: from the device's location, or from what the person
says ("near the cathedral"), which the AI turns into coordinates itself. The engine takes only coordinates. This
keeps the engine free of map services and their costs, and keeps the person's location with their own AI.

A person's location is sensitive, so:
- **Precision is enough at three decimals** (about 110 m). The engine rounds `near` to that before using it, and the
  first response tells AIs to send no more.
- **Not logged.** `near` is removed from request logs, the audit trail and usage records.
- **A POST form** of the same question for AIs that prefer not to put a location in an address, since addresses end
  up in logs along the way.

## Things that move

A hot dog cart is at one corner tonight and another tomorrow. Three ways to model it, all with what exists:

| Pattern | How | Answer says |
|---|---|---|
| A schedule of places | Several `Place` records; the cart's notices or hours link to the place for each day, with `valid_from` and `valid_until` | "At Quinta y Cabrillo until 23:00 today" |
| Scheduled coordinates | One place whose `latitude` and `longitude` change on a schedule (`schedule`, which exists) | The current position, and the next move (`next_change`) |
| Live position | `latitude` and `longitude` with the `live` policy, updated by the owner's AI or a phone | The position, with `live_as_of` ("as of 4 minutes ago") |

A `near` search uses the position that is true now. A new `at=` option (a time) would use the position true then:
"carts near me tomorrow at 7pm".

A live position is not kept in the public history (that is what the `live` policy means), so a cart's movements are
not published as a trail.

## Areas, not just points

Some businesses serve an area rather than sit at a point: a delivery zone, a school catchment, a plumber's
territory. Later: a `service_area` field on `Place` (a radius, or a polygon in GeoJSON), and `serves=lat,lng` to ask
"who serves this point". Not in the first version.

## The maths

- **Distance**: the haversine formula on a sphere of radius 6,371 km. Good to well under 1% at these distances.
- **Quick rejection**: before measuring, skip records outside a box of ±`d / 111.32 km` degrees of latitude and
  ±`d / (111.32 km × cos(latitude))` degrees of longitude. Near the poles or across the ±180° line, fall back to
  measuring everything.
- **Checks**: latitude must be between −90 and 90 and longitude between −180 and 180, refused otherwise with a hint
  ("latitude and longitude may be swapped").

## Across a host

Reading every site in turn does not scale to a location search: the right answer may be on any site. A host keeps an
index of every public place on every listed site:

- A small table in the host's database: site, structure, key, latitude, longitude, kind, updated.
- Kept up to date from the same change notices that feed the change stream, including scheduled position changes
  when they take effect.
- Searched with SQLite's built-in R-tree index (present in the SQLite that ships with Python; checked locally on
  3.54.1), then measured exactly.
- The matching sites are then asked as today, so each answer is still what that site would say to a visitor.

`GET /ask/Place?q=hot+dog&near=…&within=1km` on the host then returns places from every site, nearest first, each
with its site and, through the site's `Business` record, who runs it.

Sites that are suspended, unlisted, or whose structures are not public are not in the index, as for the host
directory (`docs/crawling.md`).

## Saying what a business is

"Hot dog cart" is found today by word matching against names, descriptions and `aliases`. That works when the cart's
name or aliases say "hot dog". To make it reliable across sites, add to `Business`:
- `category`: a short list of what the business is (`food_truck`, `pharmacy`, `school`), with a shared list the
  owner's AI picks from, mapped to schema.org types where one exists (`FoodEstablishment`, `Pharmacy`, `School`).
- `serves`: for food, the cuisine (`servesCuisine` in schema.org).

## Crawling and the directory

- The crawl feed includes each place's coordinates as schema.org `GeoCoordinates`, so other indexes can place it on
  a map.
- The host directory (`/.well-known/aisites.json`) gains each listed site's main place, so an outside AI can tell
  which hosts serve which area.

## The example and the test

- Give `examples/hotdog_cart.py` coordinates and a schedule of two corners, and add a second cart site.
- A scenario test: "an assistant finds the hot dog carts within 1 km that are open now", on one site and across the
  host, checking distances, order, `no_location`, and that the cart's position follows its schedule.

## Open questions

1. Should `within` have a maximum (for example 50 km) so a search cannot ask for everything on the host?
2. Should an owner be able to blur a place's public coordinates (a home business that wants to show the
   neighbourhood, not the door)? A `precision` setting on `Place` would round what visitors see.
3. Does "open now" need its own filter on a `near` search (leaving closed carts out), or is following the place's
   hours and reading `open_now` enough?

## Build list

1. Coordinate checks on `Place`; `near`, `within` and `sort=distance` on one site, through links; `distance_m`;
   `no_location`; rounding and keeping `near` out of logs.
2. The street cart example and the scenario test.
3. Position at a time (`at=`) with scheduled coordinates; live positions.
4. The host-wide place index with R-tree; `near` across a host.
5. `category` and `serves` on `Business`; coordinates in the crawl feed and the directory.
6. Service areas.
