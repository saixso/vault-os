---
name: learn-mode
description: >
  Interactive learning mode that keeps teaching separate from notes. For a source or
  topic, builds a phone-friendly page that teaches each idea (predict first, then
  explain), quizzes it, asks the learner for their own vault connections before
  revealing the real ones and the new idea they suggest, and offers flashcards. Only
  the learner's takes, confirmed links and kept flashcards go to the vault. Flashcard
  review and its spaced-repetition schedule run inside the page.
  Triggers on: "learning mode", "teach and quiz me on", "make flashcards from",
  "learn this article", "/learn-mode".
allowed-tools: Read Write Edit Glob Grep Bash
---

# learn-mode: teach, quiz, link, flashcards

Teaching material and vault notes have different jobs. Teaching can be long, varied
and repetitive (predictions, analogies, worked examples, quizzes). A note should be
short and linkable. This skill keeps them apart: teaching lives in a page that is
never written to the vault, and the vault receives only what the learner produced
or chose.

---

## Workflow

1. **Pick at most 5 ideas** from the source. One idea per principle; skip product tours.
2. **Find candidate links** for each idea before writing the page:
   `python3 scripts/idea-links.py --vault <vault> < ideas.json` (BM25 over the vault).
   Read every candidate. Keep 3 per idea. A candidate that only shares a word may stay
   as a labelled false match, so the learner practises rejecting links.
3. **Write the data** (`const TOPIC`, `const C`, schema below) and drop it into
   `assets/learning-mode.html` in place of the DATA comment. Set `<title>` and the
   `claude:search` meta. `assets/example-data.js` is a full worked example.
4. **Publish the page as an artifact and declare `db`** with owner-only rules:
   `{db:{rules:[{path:"learn",read:"owner",write:"owner"},{path:"cards",read:"owner",write:"owner"}]}}`.
   The page saves each idea's answers to `learn/<topic>-<i>` and each kept card to
   `cards/<id>`, so progress and the review schedule follow the learner across devices.
   Without `db` it falls back to the browser's local storage. Reuse one artifact for the
   review deck: new topics add cards to the same `cards` collection.
5. **Ingest when the learner says so**, reading their answers with `db_list` on `learn`
   (or from the pasted summary if the page had no `db`):
   - Concept note: concise (definition, how it works, connections). No teaching prose,
     analogies or quiz content.
   - `## My take`: the learner's line verbatim. Never write, suggest or polish it.
   - Connections: only links marked "Link it". Add a reciprocal line on the other note.
   - Flashcards: only kept cards, appended to the deck file (format below), so card
     text lives in the vault next to its note while the schedule lives in the page.
6. **Cards from the vault.** To add review cards for notes already in the vault, write
   one short recall card per concept summary straight into `cards/` with `db_write`
   (`topic:"vault"`, `from:"Vault: <note title>"`, `due` today, `int:0`, `ease:2.5`).
7. After ingest, report what was written and any link the learner skipped that the
   vault already had.

## Page stages per idea

| Stage | What happens | Goes to vault |
|---|---|---|
| Learn | Learner commits to a prediction; then principle, tap-to-open building blocks, everyday example, how the source applies it, quote | Nothing |
| Quiz | Multiple choice with feedback; one open question compared with a model answer and self-rated | Nothing |
| Link | Learner writes own connections first; then hint, then notes revealed one at a time (guess before each reason), then the new idea; then "My take" | Take, confirmed links |
| Cards | 3 recall cards, tap to flip, Keep or Cut | Kept cards |
| Review | Due cards one at a time; rate Again, Hard, Good or Easy (SM-2 style intervals) | Nothing (schedule stays in the page) |

## Data schema

```js
const TOPIC={id:'kebab-slug',title:'Short topic',src:'Author, “Title” (date)',by:'Author',kind:'the paper'};
const C=[{t:'Idea as a claim', p:'Principle in one or two sentences',
  pr:{q:'Scenario question',o:['A','B','C'],a:1,w:'Why'},          // prediction
  cs:[['Term','Plain definition']], ex:'Everyday example', how:'How the source applies it', q:'Short quote',
  qz:[{q:'MC question',o:['A','B','C'],a:0,w:'Why'}, {q:'Open question',m:'Model answer'}],
  ln:{h:'Hint',n:[{t:'Exact note title',g:'What the note says',y:'Why they connect',i:'What the link suggests'}],e:'New idea from the links'},
  fc:[['Question','Answer']]}];
```

## Flashcard deck format

One deck file per topic: `Learning/flashcards/<topic-id>.md`, separate from concept notes.

```markdown
---
type: flashcard-deck
source: "[[wiki/sources/<hub>]]"
created: YYYY-MM-DD
---
#flashcards/<area>/<topic-id>

## [[wiki/concepts/<Concept Note>]]
Task vs goal for an agent?::A task ends when done; a goal is an ongoing outcome.
```

- One-line `question::answer` cards, answers of one sentence.
- The heading links each group to its concept note, so a card always leads back to it.
- The deck is the vault's record of card text. Scheduling lives in the page's `cards`
  collection; if a card's text changes in the deck, update the matching `cards/` doc.
- The `#flashcards` tag and `::` syntax also work with the Obsidian Spaced Repetition
  plugin, if the learner ever wants to review inside Obsidian.

## Constraints

- Never put teaching content (analogies, quiz, predictions) into vault notes.
- Never write to the vault before the learner sends the summary.
- At most 5 ideas per page; at most 3 cards and 3 candidate links per idea.
- Do not force links: a candidate is written only if the learner chose "Link it".
- The learner's own words (connections, takes) are copied verbatim, never edited.
- The vault note "Linking is organic spaced repetition" argues against a separate
  review system; keep decks small and recall-only so linking stays the main review.
