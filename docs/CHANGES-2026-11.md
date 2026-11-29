# Changes, November 2026

What changed after the first release, why, and which numbers moved. The main PrefRev splits are byte-for-byte unchanged,
and every main-test number in Mode A and Mode B is unchanged.

## 1. Security and privacy

| Problem (confirmed on a running server) | Fix |
|---|---|
| `GET /api/ontology/proposals` showed phrases other users had typed, without a login | Login required; reviewers see the queue, everyone else only items from their own conversations |
| `DELETE /api/me/data` left the user's phrases in the review queue | Erasure removes the user's contribution; an item only they caused is deleted. Engine queues are purged too |
| Any logged-in user could approve ontology changes for everyone | Reviewer role: `ONTOMEM_ADMINS`, plus demo accounts while `ONTOMEM_DEMO` is on (default). Production: `ONTOMEM_DEMO=0` |
| Evaluation runs: listed to anyone, unlimited, lost on restart | Owner-only, 1 running per user and 2 overall, stored in `eval_runs`, interrupted runs marked after a restart |
| Token accepted in the URL; streaming chat put the message in the URL | Header-only tokens; `POST /api/chat/stream` with a JSON body |
| No brute-force protection | 5 failed logins per (address, username) → 15-minute lock; 30 registrations per address per hour |
| Unbounded in-memory queues holding full message text | Bounded to 5,000 entries; only phrase + user id are kept |

## 2. Safety of suggestions

| Problem | Fix |
|---|---|
| "I avoid dairy" + "I love vegan cheese" → cheeseburger and Margherita pizza suggested (head-noun mapping made *vegan cheese* = Cheese, an R2 exception to Dairy) | Modifier-aware mapping: a phrase is never mapped to a concept its modifier removes (vegan, plant-based, oat/almond/soy milk, non-alcoholic, *X*-free, fake/mock/imitation, virgin) |
| "Gluten-free food" mapped to **Gluten**, "non-veg food" to VegetarianFood (inverted meaning) | Such phrases stay unmapped (review queue); "I'm gluten-free" is extracted as *avoids gluten* |
| "Dinner ideas for us" ignored the partner's shellfish allergy and suggested prawn curry | Group requests ("for us", "what should we…", "for my wife and me", "for the family") apply every member's constraints; household = partner, child, parent, sibling |

## 3. Extractor

Now handled: "could/would/will never eat", "I love sushi but hate wasabi" (subject carry-over), comma lists ("jazz, rock and
hip hop"), "…and my wife hates it" (it = previous object), "I hate that I love chocolate", "I'm on a nut-free diet". Now
ignored: reported beliefs about the user ("my friend thinks I love jazz"), "everything"/"anything" objects, negated objects
("I love not having to cook"). Dev and train extraction misses unchanged (3/1,001 and 15/2,936); test unchanged (543).
`tests/tricky_cases.py`: 40 hand-written cases, all passing; 3 known limits reported as expected failures.

## 4. Speed

The read path recomputed every open clarification question on every request (77% of read time at 10k statements). Questions
are now cached until the memory changes, `ask()` returns the five newest, context comparison avoids enum construction,
broader-node search only walks up the hierarchy, and the knapsack drops dominated items first (exact; property-tested).
The scale benchmark now also measures a read straight after a write. At 10,000 statements: read p95 15–36 ms across runs
(was 35–47 ms), write p95 0.15 ms. The frontend's first load fell from 1,253 kB to 284 kB (pages load on demand).
Also fixed: answering a clarification used `broader[0]`, while the question named the most recent broader preference.

## 5. Evaluation (secondary analyses, added after the main results)

| | Clean retrieval, Mode A | Mode B |
|---|---:|---:|
| S1 surface key | 52.3% | 35.5% |
| **S1F surface key + who/aspect/intent/context (new)** | **80.7%** | **53.2%** |
| S5 learned keyer | 84.6% | 55.6% |
| S3 OntoMem | 98.5% | 60.8% |

Paraphrase-stress split (`stress.jsonl`, 150 users, 57% paraphrases; paraphrases written by an AI assistant, not
human-validated): S3 85.1%, S1F 81.6%, S5 80.2%, S1 50.6%, oracle 100% (Mode A); S3 missed-merge rate 22.4%, false-merge
rate 1.8%; all 180 S3 errors are concept-mapping errors. Mode B: S3 51.6%, S1F 50.2%, oracle 55.9%.

A character n-gram similarity fallback for unmapped phrases was calibrated on the ontology's own labels (leave one label out)
and rejected: at best 69% precision, and a wrong concept is a false merge.

## To update in `context.md` and `explain.md`

- Tests: 159 passing + 3 known limits (was 77).
- Section 9.6 / scale: read p95 15–36 ms at 10k statements, also right after a write; write p95 0.15 ms.
- Section 10 / security: the "not implemented: rate limiting" line, the SSE caveat and the review-queue privacy now read as in §1.
- Add S1F to the systems list and the RQ2 answer ("the key is worth ~28 points, the ontology ~18").
- Add the paraphrase-stress result to the limits, and say that 75% of test statements use an exact ontology label.
- New env vars: `ONTOMEM_ADMINS`, `ONTOMEM_DEMO`, `ONTOMEM_LOGIN_ATTEMPTS`, `ONTOMEM_REGISTER_PER_HOUR`.
