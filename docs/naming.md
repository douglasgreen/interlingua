# Replacement Name Shortlist (Phase 0)

- **Status:** Phase 0 shortlist and availability check complete; **not a final selection**.
- **Checked:** 2026-12-23
- **Working name to retire:** `Interlingua` (collides with the 1951 IALA language, ISO 639-1 `ia`; see `docs/plan.md` §10.1).

The final name is selected at the Phase 7 release gate after LLM prior-leakage probes and the v1
root inventory exist (so the name can preferably be a short compound of adopted v1 roots). This
Phase 0 pass tests candidate forms that already satisfy the v0.1 phonology (§2 of
`docs/spec/v0.1/spec.md`): all are lowercase printable ASCII, strictly `CV` syllables using the
native inventory, 3 syllables long, and end in a syllable that is not a bound suffix, so they are
valid uninflected native root-shaped forms. None is reserved as a lexicon root by this document.

## Method

For each candidate we checked:

1. **ISO 639 collision:** exact and substring search against the full ISO 639-3 table
   (`iso-639-3.tab`, 7,927 entries, downloaded from SIL on 2026-12-23; covers ISO 639-3 codes and
   includes Part 1/Part 2 mappings). All candidates are 6–7 letters, so no exact ISO 639-1/2/3/5
   code match is possible; no entry contains the candidate string either.
2. **Package registries (exact package name):**
   - PyPI: `https://pypi.org/pypi/<name>/json`
   - npm: `https://registry.npmjs.org/<name>`
   - crates.io: `https://crates.io/api/v1/crates/<name>`
   A `404` means the exact package name is unregistered at check time. (Availability can change;
   recheck immediately before reserving/publishing.)
3. **GitHub (exact namespace):**
   - `https://api.github.com/repos/<name>/<name>` (repository owner/repo namespace)
   - `https://api.github.com/users/<name>` (user/org namespace)
   - GitHub search API `q=<name> in:name` and `in:login` counts for the finalized shortlist.
4. **Constructed-language/web prior art:** exact quoted-name web searches and
   `"<name>" language OR conlang OR project` searches via TinyFish search; checked for entries
   in constructed-language registries/indexes (including `database.conlang.org`, Conlang Wiki,
   and general web results). No exact conlang entry was found for any shortlisted candidate.

## Shortlist

| Candidate | Syllables | ISO 639 match | PyPI / npm / crates.io | GitHub exact `repo` / `user` | GitHub search counts (repos / users) | Web/conlang notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`yatselu`** | ya-tse-lu | none | 404 / 404 / 404 | 404 / 404 | 0 / 0 | No exact-name hits; top pick on current cleanliness. |
| **`shavelu`** | sha-ve-lu | none | 404 / 404 / 404 | 404 / 404 | 0 / 0 | Web hits are OCR/typo matches for “Shavell”; no product/conlang/project with this spelling. |
| **`zhaluri`** | zha-lu-ri | none | 404 / 404 / 404 | 404 / 404 | 0 / 0 | A village in Georgia (Zhaluri) appears in wine/travel pages; no software/conlang collision. |
| **`woshali`** | wo-sha-li | none | 404 / 404 / 404 | 404 / 404 | 0 / 0 | Minor surname/video hits; no exact software/conlang/project hit. |
| **`tsavelu`** | tsa-ve-lu | none | 404 / 404 / 404 | 404 / 404 | 0 / 0 | Only OCR/near matches (“Savelu” music artist); no exact software/conlang hit. |
| **`zhalivo`** (backup) | zha-li-vo | none | 404 / 404 / 404 | 404 / 404 | 0 / 0 | Near names: “Zilivo AI”, Ukrainian “жахливо”; minor, but less clean than the top five. |

### Other candidates screened and rejected or deprioritized

| Candidate | Reason |
| :--- | :--- |
| `lumora` | Exact package collision on PyPI, npm, and crates.io; 3,244 GitHub name matches. |
| `tsavori` | Near/derived collision with “tsavorite”; 12 GitHub repositories and 18 user-login matches. |
| `chavelu` | GitHub user-login matches (5) and place/family-name hits (Chevelu/Chavelu); usable only as a reserve. |
| `veluma`, `toravi`, `kaviro`, `nerida`, `savena` | Packages clear, but many existing GitHub name matches (15–105) and/or common personal/place names. |
| `wazhuli`, `yavori`, `kavelu`, `soralu`, `virelu` | Exact GitHub username already taken or exact package/registry hit; `wazhuli` also hits Wazuli painting/Marvel tribe. |
| `shovari`, `yasholu`, `wizhalu` | Existing music/horse/personal/brand near-hits; no package collisions but weaker distinctiveness. |

## Provisional ranking

1. `yatselu` — clean across all registries/GitHub/web checks; distinctive `y`/`ts` orthography.
2. `shavelu` — easy to pronounce, clean exact-name footprint.
3. `zhaluri` — clean software footprint; retain awareness of Georgian place name.
4. `woshali` — clean software footprint; minor surname/name use.
5. `tsavelu` — clean software footprint; mild near-collision with “Savelu”.
6. `zhalivo` — backup only.

## Remaining Phase 7 release-gate work

This shortlist does **not** complete the final rename gate. Before public release:

1. Recheck all registries and GitHub again for name drift.
2. Prefer a final name derived from adopted v1 roots once Phase 4 lexicon entries exist, and
   reserve it so it cannot collide with roots/derived forms.
3. Probe the shortlisted names with the pinned target models (and generic web-grounded models)
   for unwanted “Interlingua”/Romance-language prior leakage or other pretraining priors; record
   results here.
4. Update this document with the final decision, then rename repository, package, docs, grammar
   paths, `$id` URIs, and public identifiers.
