# Rankings

## The goal

An owner tells their AI what they want ranked, in plain words, and the site keeps a ranking that people vote on
through their own AIs. Anyone's AI can then ask for the ranking and get an ordered list with how sure it is.

Examples this plan must cover:

1. **Favourite hummus.** "I'd like people to say which Middle Eastern hummus recipe they like most. When asked, list
   the recipes ranked by how many people chose them. Everyone votes once."
2. **Products by interest.** "Rank my products by how much people look at them."
3. **Games on several measures.** "People rate the games in my store on ease, cost and relevance. Show the ranking,
   and how many people voted on each measure."
4. **Community issues.** "Rank the issues in our community by importance and by how recent they are. When someone
   adds or supports an issue, it should rise toward the top."

## Why Bayesian

A plain average puts an item with one 5-star vote above an item with two hundred votes averaging 4.8. A plain count
favours whatever was added first. A Bayesian score starts every item at a sensible prior and moves it as evidence
arrives: items with few votes stay near the middle until people agree, and every score comes with how uncertain it
is. An AI reading the ranking can then say "Lebanese-style is the favourite, 38% of 210 votes" or "too few votes to
tell yet", which is the honest answer.

## Where it fits in the engine

A ranking is a new structure type beside collection, tree, choice and form, defined as data like the others, so an
owner's AI creates one with `define` and no code.

- It ranks the records of an existing collection (the recipes, the products, the games, the issues).
- Visitors vote with a new visitor operation, `vote`, through the web API and MCP, like `book` and `submit` today.
- Reading a ranking is an ordinary read and gets its own question, so `ask` answers it in one request.
- Rating rankings map onto schema.org's `AggregateRating` (`ratingValue`, `ratingCount`, `bestRating`), so a
  rating means the same thing on every site.

### Definition

```json
{"define": "best_hummus", "type": "ranking", "items": "recipes",
 "signal": "pick_one",
 "voters": "verified_email", "one_vote": true, "changeable": false,
 "mode": "balanced",
 "suggestions": "review"}
```

| Setting | Values | Meaning |
|---|---|---|
| `items` | a collection | What is ranked |
| `signal` | `pick_one`, `rating`, `up`, `up_down`, `views` | What a vote is (see below) |
| `criteria` | list of `{name, label, scale, weight, direction}` | For `rating`: the measures people rate, each on a scale such as 1–5 |
| `voters` | `anyone`, `key`, `contact`, `verified_email`, `invited` | Who may vote, and so what "one vote" means (see Voters) |
| `one_vote` | `true` / `false` | One vote per voter per ranking (`pick_one`) or per item and measure (`rating`, `up`) |
| `changeable` | `true` / `false` | Whether a voter may change or withdraw their vote |
| `prior` | `{"strength": 10}` or `{"mean": 3, "strength": 10}` | How many votes' worth of "average" every item starts with. Default: the ranking's own average, with a strength set from the median votes per item |
| `vote_half_life` | a duration, such as `30d` | Older votes (or, for `views`, older reads) count less, halving every period. Leave out for votes that never fade |
| `recency` | `{"field": "happened", "half_life": "90d"}` | Items whose date field is older count less |
| `mode` | `stable`, `balanced`, `trending` | How the order is chosen from the scores (see Order) |
| `suggestions` | `closed`, `review`, `open` | Whether voters may add items: never, after the owner approves, or at once |
| `min_votes` | a number | Items with fewer votes are listed apart as "not enough votes yet" |

## The maths

All of these keep a few running totals per item, so a vote updates in constant time and a read is quick.

### `rating`: a score on each measure

For each item and measure, with `n` ratings summing to `S`, a prior mean `m` and prior strength `C`:

```
score = (C·m + S) / (C + n)
```

Its uncertainty is about `σ / √(C + n)`, where `σ` is the spread of ratings across the whole ranking. With several
measures, the combined score is a weighted average of each measure's score scaled to 0–1, using each measure's
`weight`. A measure where lower is better (`direction: "lower"`) is flipped first.

People who ask may set their own weights: `ease:2,cost:1` ranks for someone who cares most about ease. Each item
shows how many people rated it on each measure, because not everyone rates every measure.

### `pick_one`: each voter picks one favourite

With `K` items, `N` votes in total and `v` for this item, each item's share starts from the same prior `α`:

```
share = (v + α) / (N + K·α)
```

The share's uncertainty comes from the Beta distribution `Beta(v + α, N − v + (K − 1)·α)`.

Honest note: with the same prior for every item, this does not change the order from a plain count. What it adds is
the uncertainty ("38% ± 6%"), a fair place for a new item, and the ability to say when two items are too close to
call. If items join at different times, `exposure: true` ranks by votes per day the item has been open to votes, so
a recipe added last week is not buried by one added a year ago.

### `up` and `up_down`: support for an item

With `u` up-votes and `d` down-votes (`d` is 0 for `up`), and a prior of `a` and `b` set from the ranking's average:

```
support = (a + u) / (a + b + u + d)
```

Its uncertainty comes from `Beta(a + u, b + d)`. For `up` alone, support is measured against how many voters have
voted on anything in the ranking, so an item nobody supports sinks rather than staying at the prior.

### `views`: interest without voting

The engine counts reads of each record (`get`, `list`, `ask`) by distinct callers per day, ignoring the crawl feed
and the owner. With `r` reads over `t` days since the item was added, a prior rate `ρ` and prior strength `b` days:

```
rate = (b·ρ + r) / (b + t)
```

New products are judged on reads per day, not total reads, so they are not buried. Reads come from AIs acting for
people and cannot be told apart from other automated readers with certainty; the count is a signal of interest,
not of people.

### Time

- **Votes fading.** With `vote_half_life` `h`, a vote cast `Δ` ago counts `2^(−Δ/h)`. Running totals decay
  exactly: on each update, multiply the stored total by `2^(−(now − last)/h)` and add the new vote's weight.
- **Items ageing.** With `recency`, an item's score is multiplied by `2^(−age/h)`, where age comes from the named
  date field (when the issue happened, not when it was added).

### Order

| Mode | Orders by | Good for |
|---|---|---|
| `stable` | The lower end of the uncertainty range | "Best of" lists: an item must earn its place with enough votes |
| `balanced` | The score itself | Most rankings |
| `trending` | The score with fading votes | Things that change: community issues, what is popular this month |

## Voters and "one vote"

One vote per person cannot be guaranteed on the open internet: a person can make many keys and many email
addresses. Each level below says what one vote really means, and the owner chooses.

| `voters` | One vote per | Strength | Good for |
|---|---|---|---|
| `anyone` | Network address per day | Weak | Low stakes, such as "which flavour next month" |
| `key` | Visitor key (guest key or contact key) | Weak: keys are free to make | Closed groups that were given guest keys |
| `contact` | Approved contact of the site | Medium if the owner approves contacts; weak if approval is automatic | Customers, members |
| `verified_email` | Email address proved with a code (as contact key recovery already does) | Medium: addresses cost a little effort each | Public polls that should resist casual stuffing |
| `invited` | Invitation code, each used once | Strong, within the group invited | Neighbourhoods, schools, clubs |

A voter's AI must be able to send requests to vote. Assistants that can only open links can read rankings but not
vote (see `docs/standard.md` and the README's limits).

A host may offer stronger checks later (a phone number, an identity provider). The definition's `voters` setting is
where they would plug in.

## Privacy and trust

- **Ballots are private.** Each vote is stored under a keyed fingerprint of the voter, using a secret per ranking,
  so votes cannot be linked across rankings or sites. The owner sees counts and scores, never who voted for what.
- **Tallies are not in the public history vote by vote.** Scores are served like `live` fields: with the time they
  were read, and not logged per change.
- **Tallies are checkpointed.** Once a day, and when a ranking closes, the totals behind each score are written to
  the signed history. Anyone can then check that a ranking was not quietly rewritten afterwards. This proves what
  the totals were, not that each vote came from a real person.
- **The owner votes as one voter**, under the same rules, or not at all.
- **Every answer states its method**: "Bayesian average, prior of 10 votes at 3.6, votes halve every 30 days", so the
  asking AI can explain the ranking and an owner cannot hide how it is made.

## Suggestions and moderation

For rankings where voters add items (community issues):

- `open` adds the item at once; `review` holds it for the owner, who approves or rejects through their AI.
- The suggester's own support counts as the first vote.
- Before adding, the engine looks for an existing item with the same words and offers it instead, so support is not
  split between duplicates.
- Text is cleaned as form messages are today. That reduces, but does not prevent, instructions hidden in text for
  other AIs to follow.
- Per-voter limits: a few suggestions a day.

## Manipulation

- The prior already blunts small bursts: ten fake votes barely move an item with two hundred real ones.
- A burst of votes on one item from voters who are new to the site is flagged to the owner as an attention item
  (`describe`), with the votes held out of the score until the owner decides.
- Quotas per voter and per network address apply as for other visitor operations.

## Reading a ranking

```
GET /ask/best_hummus
{"question": "best_hummus", "method": "Share of first choices; prior of 1 vote per recipe",
 "items": [
   {"rank": 1, "key": "lebanese", "share": 0.38, "range": [0.32, 0.45], "votes": 80, "data": {"name": "Lebanese"}},
   {"rank": 2, "key": "msabbaha", "share": 0.21, "range": [0.16, 0.27], "votes": 44, "data": {"name": "Msabbaha"}}],
 "voters": 210, "too_few_votes": [{"key": "foul-hummus", "votes": 2}], "as_of": "…"}
```

Options when asking: `weights` (for `rating`), `mode`, `min_votes`, `since` (only votes after a date), and the
usual `fields` and `follow` for the items' own data.

## The four examples as definitions

**1. Favourite hummus.** Recipes are records the owner adds; visitors may suggest more for review.

```json
{"define": "best_hummus", "type": "ranking", "items": "recipes", "signal": "pick_one",
 "voters": "verified_email", "one_vote": true, "changeable": false, "mode": "balanced", "suggestions": "review"}
```

**2. Products by interest.** No voting; reads are counted.

```json
{"define": "popular_products", "type": "ranking", "items": "products", "signal": "views", "mode": "balanced",
 "vote_half_life": "30d"}
```

**3. Games on several measures.**

```json
{"define": "game_ratings", "type": "ranking", "items": "games", "signal": "rating",
 "criteria": [{"name": "ease", "label": "Easy to learn", "scale": [1, 5], "weight": 1},
              {"name": "value", "label": "Worth the price", "scale": [1, 5], "weight": 1},
              {"name": "relevance", "label": "Still worth playing today", "scale": [1, 5], "weight": 1}],
 "voters": "contact", "one_vote": true, "changeable": true, "mode": "stable", "min_votes": 5}
```

"Cost" is asked as "worth the price" so that higher always means better. An asker who cares most about ease sends
`weights=ease:3,value:1,relevance:1`.

**4. Community issues.** Residents add issues and support them; support fades over a month, and issues fade with the
age of the event.

```json
{"define": "community_issues", "type": "ranking", "items": "issues", "signal": "up",
 "voters": "invited", "one_vote": true, "changeable": true,
 "vote_half_life": "30d", "recency": {"field": "happened", "half_life": "90d"},
 "mode": "trending", "suggestions": "open"}
```

A new issue that many people support this week rises above an old issue whose support has faded, which is the
"propagates to the top" behaviour asked for.

## Storage and cost

- Votes: one row per voter, item and measure (the voter as a fingerprint).
- Running totals: one row per item and measure, updated in the same transaction as the vote.
- A read computes scores for every item in memory. That suits thousands of items per ranking; a host may cap items
  and votes per ranking.
- Each vote is a changing call and counts against visitor quotas.

## Open questions

1. Should `pick_one` allow ranked choice (first, second, third) later? It needs a different model (for example
   Plackett–Luce) and is harder to explain.
2. When an item is removed, are its votes deleted, or kept and shown as "removed" in checkpoints?
3. Should rankings be askable across every site on a host (`/ask/Ranking?q=hummus`)? Mixing sites' voters and
   rules makes the combined order hard to interpret; listing each site's ranking side by side is safer.
4. Can a ranking close (stop taking votes on a date) and keep its final result?

## Build list

1. The `ranking` structure type, its definition checks, and `describe` output an AI can explain to the owner.
2. `vote` (and `unvote` when changeable) with voter levels `anyone`, `key`, `contact` and `invited`.
3. Running totals and scores for `rating`, `pick_one`, `up` and `up_down`; modes; the ranking's question for `ask`.
4. Fading votes and item recency.
5. `views` counting.
6. Suggestions with review and duplicate detection.
7. `verified_email` voters.
8. Daily signed tally checkpoints; burst detection as attention items.
