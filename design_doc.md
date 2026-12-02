This is a simple Toolforge tool that is a daily game - there will be one target to guess each UTC day, and every player that day is guessing the same target.

The format of the game is based on Gamedle Guess
  (https://www.gamedle.wtf/guess?lang=en), but instead of a video game, the user will be guessing a Wikipedia administrator from
  English Wikipedia.

The user has 5 guesses to get it right, and - like Gamedle - the user will receive positive or negative feedback in various categories, telling them whether the admin they guessed matches the target.

# Targets
Valid targets are current English Wikipedia administrators who have made 5 or more administrator actions in the last 12 months. This information could be stored locally and only updated every so often, say once per day.

In the box where users enter their guess, the dropdown options should be all administrators who may potentially be a target, given the above criteria.

# Facets
The user should receive feedback about their guess based on the following pieces of information about an admin:
* Their edit count (this can be bucketed into lower bounds of edit count: 1,000 - 10,000, 10,000 - 100,000, 100,000 - 1,000,000, and 1,000,000+).
* Their user groups other than Administrator (e.g. CheckUser, Edit filter manager).
* The year they registered their account.
* The number of admin actions they took in the past 12 months.
* The first letter of their username.
* Other Wikimedia projects that they have more than 1,000 edits to.

When guessing, users should receive feedback on whether each facet matched the admin they're looking for. For example, if the target registered in 2013, and the guessed administrator also registered in 2013, that piece of data gets coloured green. If it's a partial match, colour yellow. A partial match might be if the target is a CheckUser and Oversighter, but the guessed admin was only a CheckUser. If the information completely doesn't match, colour red.

For applicable columns (like registration year) we can also indicate, for incorrect guesses, whether the actual value is higher or lower.

# Design
The website should use the Codex design system as much as possible.