# Public Release Audit

Updated: 2026-05-05

## Status

Not published yet. Local build is suitable for another review pass before GitHub Pages.

## Fixed Before Public Use

- Removed family-specific page title, subtitle, default father name, default surname and manual family notes.
- Replaced the family-specific recommendation model with a public multi-factor scoring model.
- Changed the default catalog behavior to sort from more popular names to less popular names.
- Added score components: popularity, rarity balance, phonetic fit, safety, cultural readability, trend stability and meaning coverage.
- Added generic full-name preview fields for father name and surname.
- Kept male and female options visible and added a female preset.
- Added reset, presets and explicit sorting controls.
- Moved large data out of `index.html` and `mobile.html`.
- Replaced the default horizontal table with responsive candidate cards.
- Added meaning source metadata: source id, confidence and verification note.
- Added contextual scoring fields for country fit, historical context, public associations and hard recommendation caps.
- Added browser-side dynamic scoring based on selected country, father name and surname.

## Current Limitations

- Meanings are still partial; the app now marks source and confidence, but a full importer/verification pass is still required.
- International names are still a curated seed, not a full official global import.
- School-risk scoring is an audit heuristic, not a clinical or legal claim.
- Patronymic generation handles common Russian patterns and several exceptions, but still needs a larger exception dictionary.
- Historical/public association data is currently a curated starter list; it must be expanded by country before paid launch.

## Launch Blockers

- Decide whether the GitHub repository should be public immediately or private first.
- Decide whether to publish `mobile-share.html`; it is useful for sharing, but it duplicates embedded data.
- Add a privacy note before public marketing, because full-name preview fields are processed locally in the browser.
- Implement or postpone the planned family swipe/matching mode before marketing it as a collaborative product.
