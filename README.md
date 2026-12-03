# The Daily Trivia Podcast website

Builds itself from the podcast feed every hour. When a new episode goes live,
it shows up here with its audio player and a "Play along" page for its questions.

- site.json — name, tagline, feed address and links. Leave a link blank to hide its button.
- scripts/build.py — reads the feed and builds the pages.
- data/episodes.json — every episode the site has seen (created automatically).

Switching hosts (e.g. Podbean to RSS.com): change feed_url in site.json. Old episodes stay.
Instant refresh: Actions tab > "Update site from podcast feed" > Run workflow.
