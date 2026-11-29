# OntoMem updates (November 2026)

This file lists every change made in this round of work: what was wrong, what was changed, where, and how it was checked.
The work is on the branch `fixes/security-safety-evaluation`. A shorter technical changelog is in
[`docs/CHANGES-2026-11.md`](docs/CHANGES-2026-11.md).

**In one paragraph.** A review of the project found privacy leaks on the server, two bugs that could suggest food a user must
not eat, several sentence patterns the extractor got wrong, a read path that missed its speed target right after a write,
and a weaker-than-necessary baseline in the evaluation. All of these were fixed, each with tests. The main benchmark results
did not change. Two new analyses were added: a fairer baseline (S1F) and a paraphrase stress test. Together they show
clearly which part of the method does what, and where it is still weak.

---

## 1. Security and privacy

Each problem below was first reproduced against a running server, then fixed, then re-tested the same way.

| Problem | Fix | Files |
|---|---|---|
| Anyone, without logging in, could read phrases other users had typed (`GET /api/ontology/proposals`) | Login required. Reviewers see the whole queue; everyone else sees only items from their own conversations. Each phrase now records which users it came from (`proposal_sources` table) | `backend/state.py`, `backend/routers/ontology.py` |
| "Erase my data" left the user's phrases in the review queue | Erasure removes the user's contribution; an item only that user caused is deleted. The engine's in-memory queues are purged too | `backend/state.py`, `backend/routers/memory.py`, `core/engine.py` |
| Any logged-in user could approve changes to the ontology shared by everyone | New reviewer role. Reviewers are the usernames in `ONTOMEM_ADMINS`, plus the demo accounts while demo mode is on (the default). For production set `ONTOMEM_DEMO=0` | `backend/auth.py`, `backend/state.py`, `frontend/src/pages/Ontology.tsx` |
| Evaluation runs were visible to anyone, unlimited, and lost on restart | Runs are visible only to their owner (or a reviewer); 1 running per user and 2 overall; stored in the `eval_runs` table; a run cut off by a restart is marked "interrupted" | `backend/routers/evaluation.py`, `backend/state.py` |
| Login tokens were accepted in the URL, and the streaming chat put the message in the URL (both end up in access logs) | Tokens only in the `Authorization` header; streaming chat is now `POST /api/chat/stream` with a JSON body | `backend/auth.py`, `backend/routers/memory.py` |
| No protection against password guessing or mass sign-ups | 5 failed logins per (address, username) lock that pair for 15 minutes; 30 new accounts per address per hour | `backend/routers/auth.py`, `backend/state.py` |
| In-memory queues grew without limit and kept the full message text | Capped at 5,000 entries; only the phrase and user id are kept | `core/engine.py` |

Tests: `tests/test_security.py` (10 tests).

## 2. Safety of suggestions

| Problem | Fix |
|---|---|
| "I avoid dairy" + "I love vegan cheese" led to suggestions of a cheeseburger and Margherita pizza. The mapper used the last concept word, so *vegan cheese* became Cheese, and rule R2 treated it as an exception to the dairy rule | The concept mapper now understands modifiers that remove or replace what the head word names (vegan, plant-based, oat/almond/soy milk, non-alcoholic, *X*-free, fake/mock/imitation, virgin). Such a phrase is never mapped to the concept it removes; it stays unmapped and goes to the review queue. "Gluten-free pasta" is still pasta |
| "Gluten-free food" was mapped to **Gluten** and "non-veg food" to VegetarianFood, the opposite of what was meant | These now stay unmapped instead of being inverted; "I'm gluten-free" is extracted as *avoids gluten* |
| "Any dinner ideas for us?" ignored the wife's shellfish allergy and suggested prawn curry | Requests for several people ("for us", "what should we cook", "for my wife and me", "for the family") now apply every person's constraints. "Us" and "the family" cover partner, children, parents and siblings, not friends or colleagues |
| Explanations named the item's tag instead of what the user said ("you like sushi" when the user only said *seafood*) | Reasons now cite the statement that decided |

Files: `core/mapping.py`, `core/retrieve.py`, `core/recommend.py`. Tests: `tests/test_safety.py`.

## 3. Preference extractor

Now handled correctly:

- "I could never eat pork", "My dad would never eat sushi", "I'd never touch durian" (were missed)
- "I love sushi **but hate wasabi**" (the second half was dropped; it now borrows the subject)
- "I love jazz, rock and hip hop" (stopped at the first comma)
- "I love sushi and my wife hates **it**" (*it* = the previous object)
- "I hate that I love chocolate" (the inner statement is the preference)
- "I'm gluten-free", "We eat dairy-free now", "I'm on a nut-free diet"

Now ignored, because they are not the user's preference:

- "My friend thinks I love jazz" (someone else's claim; "I think I love jazz" is still kept)
- "...say I love everything" ("everything", "anything" are not preferences)
- "I love not having to cook" (negated object)

On the dev and train splits extraction misses were unchanged (3 of 1,001 and 15 of 2,936), so nothing regressed.
The test split was not used to develop any of this. File: `core/extract/rules.py`.

## 4. Hand-written tricky sentences

`tests/tricky_cases.py` holds 40 conversations outside the benchmark's templates, in 7 groups (negation, clauses,
attribution, non-preferences, modifiers, revisions, intent and context). The expected memory was written before running
the system. All 40 pass. Three known limits of the offline extractor are kept as expected failures, not hidden:
"Sushi? Love it." (no subject), "...my wife hates **them**" (plural pronoun), and "I used to love jazz" (stored as a past
experience, not as a change of mind). Run `python tests/tricky_cases.py` for a table by group.

## 5. Speed

Profiling showed that 77% of read time was spent rebuilding the list of open clarification questions on every request.

| Change | File |
|---|---|
| Questions are cached until the memory changes; `ask()` returns the five newest | `core/engine.py` |
| Key comparison uses plain strings instead of building enum objects (same logic) | `core/reasoner.py`, `core/model.py` |
| The search for broader preferences only walks up the hierarchy, and its result order no longer depends on Python's hash seed | `core/reasoner.py` |
| The token-budget packer drops items that can never be chosen before the exact calculation (property-tested to give the same optimum) | `core/retrieve.py` |
| The scale benchmark now also measures a read straight after a write, which the old one never did | `evaluation/scale.py` |

At 10,000 statements (about 6,450 live slots):

| | Before | After |
|---|---:|---:|
| Read p95 | 35–47 ms | 15–36 ms (varies by run) |
| Read p95 right after a write | 56–77 ms (over the 50 ms target) | 16–36 ms |
| Write p95 | 0.19–0.28 ms | 0.15 ms |

Also fixed: answering a clarification question used the first broader preference found, while the question itself named
the most recent one. Both now use the same one.

## 6. Web app

- Pages other than chat now load when first opened. The first download fell from 1,253 kB to 284 kB (90 kB compressed);
  the graph (Cytoscape) and charts (Recharts) load only on their pages. (`frontend/src/App.tsx`)
- The review screen explains when you are not a reviewer and disables the approve buttons. (`frontend/src/pages/Ontology.tsx`)
- The evaluation lab lists the new S1F baseline. (`frontend/src/pages/Evaluation.tsx`)

## 7. Evaluation

### A fairer baseline: S1F

The old rule baseline S1 keyed a preference by its phrase alone and ignored *who*, *aspect*, *intent* and *context*. S1F
keeps all five parts of OntoMem's key but uses the phrase instead of an ontology concept. Comparing S1, S1F and OntoMem
shows what each part adds.

| System | Missed merges | False merges | Clean retrieval (gold extraction) | Clean retrieval (end to end) |
|---|---:|---:|---:|---:|
| S1 phrase only | 44.6% | 6.9% | 52.3% | 35.5% |
| **S1F phrase + who/aspect/intent/context (new)** | 44.5% | 0.0% | **80.7%** | **53.2%** |
| S5 learned matcher | 30.2% | 0.9% | 84.6% | 55.6% |
| S3 OntoMem | 1.9% | 0.13% | 98.5% | 60.8% |

The five-part key alone is worth about 28 points; the ontology adds about 18 more, almost entirely by cutting missed merges.
OntoMem beats S1F with Holm-corrected p ≈ 5×10⁻⁵⁸.

### A paraphrase stress test

75% of the main test statements use an exact ontology label, and only 4.4% are paraphrases. A second split (`stress.jsonl`,
150 users, same held-out templates) uses a paraphrase wherever one exists: 57% of statements.

| System | Clean retrieval (gold extraction) |
|---|---:|
| S1 phrase only | 50.6% |
| S5 learned matcher | 80.2% |
| S1F phrase + fields | 81.6% |
| **S3 OntoMem** | **85.1%** |
| S4 oracle | 100% |

OntoMem still leads (p < 10⁻⁴ against every baseline), but its missed-merge rate rises to 22%, and all 180 of its errors are
concept-mapping errors. Unseen paraphrases are the method's real weak point.

Be open about these points:

- S1F and the stress split were added **after** the main results were known; they are secondary analyses.
- The extra paraphrases (`src/ontomem/prefrev/stress.py`) were written by an AI assistant, not by people outside the team.
  They were fixed before being run through the system. 26 drafts that turned out to be ontology labels were removed, not replaced.
- The main benchmark splits are byte-for-byte unchanged, and **every main-test number is unchanged**.

### An idea that was tested and rejected

A character-similarity fallback for unknown phrases was calibrated on the ontology's own labels (hide one label, see if the
rest find it). Its best accuracy was 69%. A wrong concept causes a false merge, which is worse than leaving the phrase unknown,
so it was not added. Fixing paraphrases properly needs embeddings (an AI model) or growing the ontology through review.

Files: `evaluation/systems.py`, `evaluation/runner.py`, `evaluation/figures.py`, `prefrev/generator.py`, `prefrev/stress.py`,
`Makefile`, and everything under `results/` (rerun; new `results/stressA` and `results/stressB`).

## 8. Documentation

| File | What changed |
|---|---|
| `README.md` | S1F row, what each part adds, stress result, new speed numbers, test count, accounts and roles, new limit on paraphrases |
| `docs/threat_model.md` | Every new control with the test that covers it; the old "no rate limiting" and "message in URL" caveats replaced |
| `docs/evaluation_protocol.md` | New section "Added after the test results were known"; RQ6 updated |
| `docs/viva_faq.md` | Q2 (circularity) and Q3 (ontology vs determinism) answered with S1F and the stress test; Q12 speed numbers |
| `docs/CHANGES-2026-11.md` | Short technical changelog, including what to update in `context.md` and `explain.md` |

## 9. New settings

| Variable | Default | Meaning |
|---|---|---|
| `ONTOMEM_DEMO` | `1` | Seed demo accounts and let them review ontology changes. Set `0` in production |
| `ONTOMEM_ADMINS` | empty | Comma-separated usernames allowed to change the shared ontology |
| `ONTOMEM_LOGIN_ATTEMPTS` | `5` | Failed logins per address and username before a 15-minute lock |
| `ONTOMEM_REGISTER_PER_HOUR` | `30` | New accounts per address per hour |

API change: `GET /api/chat/stream?text=...` is now `POST /api/chat/stream` with `{"text": ...}`. The web app never used it.

## 10. How it was checked

| Check | Result |
|---|---|
| Test suite | 159 passing + 3 known limits as expected failures (was 77) |
| Lint (`ruff`) | clean |
| Benchmark validation | passed |
| Python vs ASP (clingo) rule cross-check | 0 disagreements on 3,000 histories (42,196 events) |
| Frontend build | passes |
| Live server | privacy leaks no longer reproducible; dairy and allergy cases give safe suggestions; streaming, erase and the web app work |

To reproduce everything: `make reproduce` (or run its steps by hand on machines without `make`), then `make test`.

## 11. Still not done

- AI-model baselines (S2, S2b), an AI-model extractor and embedding-based mapping: they need a language model.
- Paraphrases and test conversations written by people outside the team, and a user study.
- The offline extractor still misses about 18% of test-split statements (unchanged), so end-to-end results are limited by
  extraction, not by keying.
