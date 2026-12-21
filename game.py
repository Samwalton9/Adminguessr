"""Game rules: the daily target and the comparison between two admins."""

import json
import os
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

# On Toolforge, the web service and the daily job run in different
# containers. They can only share files in the tool's home directory,
# which is in $TOOL_DATA_DIR. Locally, we use the folder of this file.
DATA_DIR = Path(os.environ.get("TOOL_DATA_DIR", Path(__file__).parent)) / "data"
ADMINS_FILE = DATA_DIR / "admins.json"
TARGETS_FILE = DATA_DIR / "targets.json"
# The user page game picks its own target each day.
USERPAGE_TARGETS_FILE = DATA_DIR / "userpage_targets.json"

MAX_GUESSES = 10
# The user page game gives fewer guesses, because the page is a big clue.
USERPAGE_MAX_GUESSES = 5

# After the last wrong guess, the player can choose the target from
# this many admins.
LAST_CHANCE_OPTION_COUNT = 4

# Do not pick an admin who was the target in this many previous days.
NO_REPEAT_DAYS = 30

# The lower bound of each bucket, and the label to show for it.
EDIT_COUNT_BUCKETS = [
    (0, "Under 25,000"),
    (25_000, "25,000–49,999"),
    (50_000, "50,000–99,999"),
    (100_000, "100,000–199,999"),
    (200_000, "200,000–499,999"),
    (500_000, "500,000+"),
]


def utc_today():
    return datetime.now(timezone.utc).date()


def load_admin_data():
    """Return the contents of admins.json, or None if it does not exist yet."""
    if not ADMINS_FILE.exists():
        return None
    with open(ADMINS_FILE) as file:
        return json.load(file)


def load_targets(targets_file=TARGETS_FILE):
    """Return the contents of a targets file: a dictionary of date to target."""
    if not targets_file.exists():
        return {}
    with open(targets_file) as file:
        return json.load(file)


def admins_with_user_pages(admins):
    """Return the admins who can be in the user page game.

    Admins without a user page, or with a user page that is only a
    redirect, cannot be in it. Data from before refresh_data.py checked
    the user pages does not have "has_user_page", so then we use all
    admins.
    """
    return [admin for admin in admins if admin.get("has_user_page", True)]


def get_target(today, admins, targets_file=TARGETS_FILE, only_name=False):
    """Return the target admin for the date `today`.

    The first request of each day picks the target and saves it in
    `targets_file`. We save a copy of the admin's information, so the
    answer does not change if the data is refreshed during the day.
    Each game uses a different targets file. If `only_name` is True, we
    only save the name and the game ID (see choose_target()).
    """
    targets = load_targets(targets_file)
    if today.isoformat() in targets:
        return targets[today.isoformat()]

    # Use the date as the random seed. Then two requests that arrive at
    # the same time pick the same admin and the same game ID. The seed
    # also has the file name, so each game makes a different choice.
    random_generator = random.Random(f"{targets_file.name} {today.isoformat()}")
    target = choose_target(today, admins, targets, random_generator, only_name)
    save_target(today, target, targets, targets_file)
    return target


def choose_target(today, admins, targets, random_generator, only_name=False):
    """Choose an admin who was not a target in the last NO_REPEAT_DAYS days.

    Returns a copy of the admin's information with a new "game_id". The
    page saves the game ID with the player's guesses. If we replace the
    target of a day (see reset_today.py), the game ID changes, and the
    page knows that the saved guesses are for a different target.

    The user page game does not compare facets, so it only needs the
    name. Then use `only_name=True`, and the copy has only "name" and
    "game_id".
    """
    recent_target_names = {
        target["name"]
        for target_date, target in targets.items()
        if today - date.fromisoformat(target_date) <= timedelta(days=NO_REPEAT_DAYS)
    }
    candidates = [admin for admin in admins if admin["name"] not in recent_target_names]
    if not candidates:
        candidates = admins

    candidates.sort(key=lambda admin: admin["name"])
    target = random_generator.choice(candidates)
    # The game ID is random. It must not come from the admin's name,
    # because then players could find the answer from it.
    game_id = f"{random_generator.getrandbits(64):016x}"
    if only_name:
        return {"name": target["name"], "game_id": game_id}
    return {**target, "game_id": game_id}


def save_target(today, target, targets, targets_file=TARGETS_FILE):
    """Save `target` as the target for the date `today` in `targets_file`."""
    # Only keep recent targets, so the file does not grow forever.
    targets = {
        target_date: old_target
        for target_date, old_target in targets.items()
        if today - date.fromisoformat(target_date) <= timedelta(days=NO_REPEAT_DAYS)
    }
    targets[today.isoformat()] = target
    DATA_DIR.mkdir(exist_ok=True)
    temporary_file = targets_file.with_suffix(".tmp")
    with open(temporary_file, "w") as file:
        json.dump(targets, file, indent=1)
    os.replace(temporary_file, targets_file)


def choose_last_chance_options(target, admins, guessed_names, random_generator):
    """Return the names for the player's last chance, in a random order.

    The names are the target and some random admins that the player
    did not guess.
    """
    other_names = sorted(
        admin["name"]
        for admin in admins
        if admin["name"] != target["name"] and admin["name"] not in guessed_names
    )
    wrong_count = min(LAST_CHANCE_OPTION_COUNT - 1, len(other_names))
    option_names = random_generator.sample(other_names, wrong_count) + [target["name"]]
    random_generator.shuffle(option_names)
    return option_names


def bucket_index(value, buckets):
    """Return the position of the bucket that `value` is in."""
    index = 0
    for position, (lower_bound, _label) in enumerate(buckets):
        if value >= lower_bound:
            index = position
    return index


def compare_ordered(guessed_value, target_value):
    """Compare two values that can be higher or lower than each other.

    Returns the result and a hint that tells if the target is higher or lower.
    """
    if guessed_value == target_value:
        return "match", None
    if guessed_value is None or target_value is None:
        return "miss", None
    if target_value > guessed_value:
        return "miss", "higher"
    return "miss", "lower"


def compare_sequence(guessed_value, target_value):
    """Compare two values in a sequence, such as letters or years.

    This is the same as compare_ordered(), but the hint is "later" or
    "earlier". The page shows them as → and ←, which are easier to
    understand than ↑ and ↓ for the alphabet and for time.
    """
    result, hint = compare_ordered(guessed_value, target_value)
    return result, {"higher": "later", "lower": "earlier"}.get(hint)


def compare_lists(guessed_values, target_values):
    """Compare two lists, such as user groups. Some shared values give a partial match."""
    guessed_set = set(guessed_values)
    target_set = set(target_values)
    if guessed_set == target_set:
        return "match"
    if guessed_set & target_set:
        return "partial"
    return "miss"


def make_facet(label, value, result, hint=None, description=None):
    return {
        "label": label,
        "value": value,
        "result": result,
        "hint": hint,
        # The page shows the description as a tooltip on the column header.
        "description": description,
    }


def describe_buckets(buckets):
    """Return a text that lists all the buckets, e.g. "Groups: Under 25 · 25–99 · ..."."""
    return "Groups: " + " · ".join(label for _lower_bound, label in buckets)


def compare(guessed, target):
    """Compare the guessed admin with the target admin.

    Returns one dictionary for each facet. Each one has the guessed
    admin's value, the result ("match", "partial" or "miss") and,
    for some facets, a hint ("higher", "lower", "later" or "earlier").
    """
    guessed_letter = guessed["name"][0].upper()
    target_letter = target["name"][0].upper()

    guessed_edits = bucket_index(guessed["edit_count"], EDIT_COUNT_BUCKETS)
    target_edits = bucket_index(target["edit_count"], EDIT_COUNT_BUCKETS)

    # Data from before this facet was added does not have "top_action".
    # This can happen for one day, until refresh_data.py runs.
    guessed_top_action = guessed.get("top_action", "Unknown")
    target_top_action = target.get("top_action", "Unknown")

    # The same for "top_project_page". It is None for users who have no
    # project edits.
    guessed_project_page = guessed.get("top_project_page", "Unknown") or "None"
    target_project_page = target.get("top_project_page", "Unknown") or "None"

    return [
        make_facet(
            "First letter", guessed_letter,
            *compare_sequence(guessed_letter, target_letter),
            description=(
                "The first letter of the username. → means the answer is later "
                "in the alphabet, and ← means it is earlier."
            ),
        ),
        make_facet(
            "Registered", guessed["registration_year"] or "Unknown",
            *compare_sequence(guessed["registration_year"], target["registration_year"]),
        ),
        make_facet(
            "Became admin", guessed["admin_year"] or "Unknown",
            *compare_sequence(guessed["admin_year"], target["admin_year"]),
            description=(
                "The year of the user's first promotion to admin. For some "
                "admins this is unknown, for example if they were renamed."
            ),
        ),
        make_facet(
            "Edit count", EDIT_COUNT_BUCKETS[guessed_edits][1],
            *compare_ordered(guessed_edits, target_edits),
            description=describe_buckets(EDIT_COUNT_BUCKETS),
        ),
        make_facet(
            "User groups", guessed["groups"],
            compare_lists(guessed["groups"], target["groups"]),
        ),
        make_facet(
            "Top admin action", guessed_top_action,
            "match" if guessed_top_action == target_top_action else "miss",
            description=(
                "The type of admin action that the user made most often "
                "in the last 30 days."
            ),
        ),
        make_facet(
            "Most edited project page", guessed_project_page,
            "match" if guessed_project_page == target_project_page else "miss",
            description=(
                "The Wikipedia: page that the user edited most often in their "
                "last 1,000 edits. Subpages count as their main page. \"None\" "
                "means that none of these edits were to Wikipedia: pages."
            ),
        ),
    ]


def count_possible_admins(guessed_admins, target, admins):
    """Return how many admins fit the clues from all the guesses so far.

    An admin fits if each guess gives the same clues when we compare it
    with that admin as when we compare it with the target. Admins that
    the player already guessed do not fit.
    """
    guessed_names = {guessed["name"] for guessed in guessed_admins}
    target_clues = [compare(guessed, target) for guessed in guessed_admins]

    # The target always fits. We count it here and skip it in the loop,
    # because the target is a copy from the start of the day, and the
    # data in `admins` can be newer.
    possible_count = 1
    for admin in admins:
        if admin["name"] in guessed_names or admin["name"] == target["name"]:
            continue
        admin_clues = [compare(guessed, admin) for guessed in guessed_admins]
        if admin_clues == target_clues:
            possible_count += 1
    return possible_count


def describe_sequence_range(lower, upper, to_text):
    """Return a text for a range of letters or years, e.g. "2012–2016".

    `lower` and `upper` are the first and last possible positions, or
    None if there is no limit on that side. `to_text` changes a position
    into the text to show.
    """
    if lower is None:
        return f"{to_text(upper)} or earlier"
    if upper is None:
        return f"{to_text(lower)} or later"
    if lower == upper:
        return to_text(lower)
    return f"{to_text(lower)}–{to_text(upper)}"


def describe_letter_range(lower, upper):
    # The positions of letters are their character codes.
    return describe_sequence_range(lower, upper, chr)


def describe_year_range(lower, upper):
    return describe_sequence_range(lower, upper, str)


def describe_edit_count_range(lower, upper):
    """Return a text for a range of edit count buckets, e.g. "25,000–99,999".

    `lower` and `upper` are bucket positions, or None if there is no
    limit on that side.
    """
    last_bucket = len(EDIT_COUNT_BUCKETS) - 1
    lower = 0 if lower is None else lower
    upper = last_bucket if upper is None else upper
    lowest_count = EDIT_COUNT_BUCKETS[lower][0]
    if upper == last_bucket:
        return f"{lowest_count:,}+"
    # The range ends just before the next bucket starts.
    next_bucket_start = EDIT_COUNT_BUCKETS[upper + 1][0]
    if lower == 0:
        return f"Under {next_bucket_start:,}"
    return f"{lowest_count:,}–{next_bucket_start - 1:,}"


def edit_count_position(label):
    """Return the bucket position of an edit count label, e.g. "Under 25,000" -> 0."""
    return [bucket_label for _lower_bound, bucket_label in EDIT_COUNT_BUCKETS].index(label)


# The facets that have arrows. For each one: a function that changes a
# facet value into a position that we can count with, and a function
# that describes a range of positions.
RANGE_FACETS = {
    "First letter": (ord, describe_letter_range),
    "Registered": (int, describe_year_range),
    "Became admin": (int, describe_year_range),
    "Edit count": (edit_count_position, describe_edit_count_range),
}


def describe_known_range(facet_clues):
    """Return the range that the arrows of all guesses show for one facet.

    For example, if one guess says "2011 →" and another says "2017 ←",
    the answer is in "2012–2016". Returns None if the facet has no
    arrows, or if no guess has an arrow yet.
    """
    label = facet_clues[0]["label"]
    if label not in RANGE_FACETS:
        return None
    to_position, describe_range = RANGE_FACETS[label]

    # The first and last positions that the answer can be in.
    lower = None
    upper = None
    for clue in facet_clues:
        if clue["hint"] in ("higher", "later"):
            position = to_position(clue["value"]) + 1
            lower = position if lower is None else max(lower, position)
        elif clue["hint"] in ("lower", "earlier"):
            position = to_position(clue["value"]) - 1
            upper = position if upper is None else min(upper, position)

    if lower is None and upper is None:
        return None
    return describe_range(lower, upper)


def summarize(guessed_admins, target):
    """Return what the player knows about each facet from all their guesses.

    If a guess matched a facet, the summary has that guess's value. If
    not, facets with arrows show the range that the answer is in, and
    the other facets show "?". This only uses the clues that the player
    already has, so it does not tell them anything new.
    """
    all_clues = [compare(guessed, target) for guessed in guessed_admins]
    summary = []
    # zip(*all_clues) gives the clues of all guesses for one facet at a time.
    for facet_clues in zip(*all_clues):
        matching_clue = next((clue for clue in facet_clues if clue["result"] == "match"), None)
        if matching_clue:
            summary.append(matching_clue)
            continue
        summary.append(make_facet(
            facet_clues[0]["label"],
            describe_known_range(facet_clues) or "?",
            "unknown",
            description=facet_clues[0]["description"],
        ))
    return summary
