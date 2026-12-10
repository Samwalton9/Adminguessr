"""Download information about English Wikipedia administrators.

Run this script about once a day. It writes data/admins.json, which the
web app reads. It only uses the public MediaWiki API, so it works both
locally and on Toolforge.

    python refresh_data.py
"""

import json
import os
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

import requests

from game import ADMINS_FILE

ENWIKI_API = "https://en.wikipedia.org/w/api.php"

# Wikimedia asks all API clients to identify themselves.
# See https://meta.wikimedia.org/wiki/User-Agent_policy
USER_AGENT = (
    "Adminguessr/0.1 (https://adminguessr.toolforge.org/; "
    "https://github.com/Samwalton9/Adminguessr)"
)

# Log types that count as administrator actions, and the name to show
# for each one.
ADMIN_LOG_TYPES = {
    "delete": "Deletions",
    "block": "Blocks",
    "protect": "Protections",
    "rights": "User rights",
}

# Some entries in those logs are not admin actions. For example, page
# movers can delete a redirect when they move a page over it.
IGNORED_LOG_ACTIONS = {"delete/delete_redir", "delete/delete_redir2", "rights/autopromote"}

# Admins need this many admin actions in the last ADMIN_ACTION_DAYS days
# to be in the game.
MIN_ADMIN_ACTIONS = 5
ADMIN_ACTION_DAYS = 30

# For the "most edited project page" facet, look at this many of the
# user's most recent edits, in all namespaces.
RECENT_EDITS = 1000
# The number of the Wikipedia: namespace.
PROJECT_NAMESPACE = 4

# Groups that we do not show, because all admins have them.
IGNORED_GROUPS = {"*", "user", "autoconfirmed", "extendedconfirmed", "sysop"}

# The API accepts at most this many page titles in one request.
MAX_TITLES_PER_REQUEST = 50

# Wait this many seconds between API requests, so we do not send too many.
SECONDS_BETWEEN_REQUESTS = 0.5

# If the API says that we sent too many requests, wait and try again.
# Give up after this many tries.
MAX_TRIES = 5

session = requests.Session()
session.headers["User-Agent"] = USER_AGENT


def api_get(api_url, params):
    """Make one API request and return the decoded JSON response."""
    params = {**params, "format": "json", "formatversion": "2", "maxlag": "5"}
    for try_number in range(1, MAX_TRIES + 1):
        time.sleep(SECONDS_BETWEEN_REQUESTS)
        response = session.get(api_url, params=params, timeout=60)

        if response.status_code == 429 and try_number < MAX_TRIES:
            # We sent too many requests. The server can tell us how many
            # seconds to wait. If it does not, wait longer after each try.
            retry_after = response.headers.get("Retry-After", "")
            wait_seconds = int(retry_after) if retry_after.isdigit() else 30 * try_number
            print(f"Too many requests. Waiting {wait_seconds} seconds...")
            time.sleep(wait_seconds)
            continue
        response.raise_for_status()

        response_json = response.json()
        error = response_json.get("error")
        if error and error.get("code") == "maxlag" and try_number < MAX_TRIES:
            # The servers are busy. Wait and try again.
            time.sleep(5)
            continue
        if error:
            raise RuntimeError(f"API error: {error}")
        return response_json


def api_query_all(api_url, params):
    """Make API query requests until there are no more results.

    Yields the "query" part of each response.
    """
    params = {"action": "query", **params}
    while True:
        response_json = api_get(api_url, params)
        if "query" in response_json:
            yield response_json["query"]
        if "continue" not in response_json:
            break
        params = {**params, **response_json["continue"]}


def fetch_admins():
    """Return a list of all current admins, with groups, edit count and registration."""
    admins = []
    for query in api_query_all(ENWIKI_API, {
        "list": "allusers",
        "augroup": "sysop",
        "auprop": "groups|editcount|registration",
        "aulimit": "max",
    }):
        admins.extend(query["allusers"])
    return admins


def count_admin_actions(since):
    """Count the admin actions each user made after the date `since`.

    Returns a dictionary of username to a Counter, which has the number
    of actions of each log type, e.g. {"Example": {"delete": 40, "block": 3}}.

    This reads the full logs for the period instead of one request per
    admin, because that needs far fewer requests.
    """
    action_counts = defaultdict(Counter)
    for log_type in ADMIN_LOG_TYPES:
        print(f"Reading the {log_type} log...")
        for query in api_query_all(ENWIKI_API, {
            "list": "logevents",
            "letype": log_type,
            "leend": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "leprop": "user|type",
            "lelimit": "max",
        }):
            for log_entry in query["logevents"]:
                full_action = f"{log_entry['type']}/{log_entry['action']}"
                # Entries where the user is hidden do not have a "user" key.
                if "user" in log_entry and full_action not in IGNORED_LOG_ACTIONS:
                    action_counts[log_entry["user"]][log_type] += 1
    return action_counts


def fetch_admin_year(username):
    """Return the year when this user first became an admin.

    Returns None if the rights log does not show it. This happens when
    the user was renamed after they became an admin, because the log
    entry has the old username. It also happens for admins from before
    the rights log started.
    """
    for query in api_query_all(ENWIKI_API, {
        "list": "logevents",
        "letype": "rights",
        "letitle": f"User:{username}",
        # Get the oldest entries first.
        "ledir": "newer",
        "leprop": "timestamp|details",
        "lelimit": "max",
    }):
        for log_entry in query["logevents"]:
            # Some old entries do not have "params".
            params = log_entry.get("params", {})
            if "sysop" in params.get("newgroups", []) and "sysop" not in params.get("oldgroups", []):
                return int(log_entry["timestamp"][:4])
    return None


def fetch_top_project_page(username):
    """Return the project page that the user edited most often in their recent edits.

    Project pages are pages in the Wikipedia: namespace. A subpage counts
    as its main page, so "Wikipedia:Sockpuppet investigations/Example"
    counts as "Sockpuppet investigations". Returns None if none of the
    user's recent edits are to project pages.

    We get all recent edits and keep the project edits here. If we ask
    the API for project edits only, the query can time out for users
    with very many edits but few project edits.
    """
    page_counts = Counter()
    edit_count = 0
    for query in api_query_all(ENWIKI_API, {
        "list": "usercontribs",
        "ucuser": username,
        "uclimit": "max",
        "ucprop": "title",
    }):
        for contribution in query["usercontribs"]:
            if contribution["ns"] == PROJECT_NAMESPACE:
                main_page = contribution["title"].removeprefix("Wikipedia:").split("/")[0]
                page_counts[main_page] += 1
            edit_count += 1
            if edit_count == RECENT_EDITS:
                break
        if edit_count >= RECENT_EDITS:
            break
    if not page_counts:
        return None
    # The edits are newest first. If two pages have the same number of
    # edits, most_common() gives the one that comes first, which is the
    # one the user edited most recently.
    return page_counts.most_common(1)[0][0]


def fetch_names_with_user_pages(usernames):
    """Return the set of usernames that have a user page which is not a redirect.

    The user page game can only use these admins.
    """
    names_with_pages = set()
    for start in range(0, len(usernames), MAX_TITLES_PER_REQUEST):
        batch = usernames[start:start + MAX_TITLES_PER_REQUEST]
        response_json = api_get(ENWIKI_API, {
            "action": "query",
            "prop": "info",
            "titles": "|".join(f"User:{username}" for username in batch),
        })
        for page in response_json["query"]["pages"]:
            if not page.get("missing") and not page.get("redirect"):
                names_with_pages.add(page["title"].removeprefix("User:"))
    return names_with_pages


def fetch_group_names(group_ids):
    """Return a dictionary of group ID to its display name, e.g. "checkuser" -> "CheckUsers"."""
    response_json = api_get(ENWIKI_API, {
        "action": "query",
        "meta": "allmessages",
        "ammessages": "|".join(f"group-{group_id}" for group_id in group_ids),
        "amlang": "en",
    })
    group_names = {}
    for message in response_json["query"]["allmessages"]:
        group_id = message["name"].removeprefix("group-")
        # If there is no message for a group, use its ID.
        group_names[group_id] = message.get("content", group_id)
    return group_names


def main():
    now = datetime.now(timezone.utc)

    print("Getting the list of admins...")
    admins = fetch_admins()
    print(f"Found {len(admins)} admins.")

    action_counts = count_admin_actions(since=now - timedelta(days=ADMIN_ACTION_DAYS))
    # Leave out bot accounts, because the game is about people.
    active_admins = [
        admin for admin in admins
        if action_counts[admin["name"]].total() >= MIN_ADMIN_ACTIONS
        and "bot" not in admin["groups"]
    ]
    print(f"{len(active_admins)} admins (not bots) made {MIN_ADMIN_ACTIONS} or more admin actions.")

    all_group_ids = set()
    for admin in active_admins:
        all_group_ids.update(admin["groups"])
    group_names = fetch_group_names(sorted(all_group_ids - IGNORED_GROUPS))

    print("Checking the user pages...")
    names_with_user_pages = fetch_names_with_user_pages([admin["name"] for admin in active_admins])

    admin_rows = []
    for number, admin in enumerate(active_admins, start=1):
        if number % 100 == 0:
            print(f"Getting more information: {number} of {len(active_admins)}...")
        # Some very old accounts do not have a registration date.
        registration = admin.get("registration")
        # The log type with the most actions. If two types have the same
        # number, this is the one that comes first in ADMIN_LOG_TYPES.
        top_log_type = action_counts[admin["name"]].most_common(1)[0][0]
        admin_rows.append({
            "name": admin["name"],
            "edit_count": admin["editcount"],
            "registration_year": int(registration[:4]) if registration else None,
            "admin_year": fetch_admin_year(admin["name"]),
            "admin_actions": action_counts[admin["name"]].total(),
            "top_action": ADMIN_LOG_TYPES[top_log_type],
            "top_project_page": fetch_top_project_page(admin["name"]),
            "has_user_page": admin["name"] in names_with_user_pages,
            "groups": sorted(
                group_names[group_id]
                for group_id in admin["groups"]
                if group_id not in IGNORED_GROUPS
            ),
        })

    ADMINS_FILE.parent.mkdir(exist_ok=True)
    # Write to a temporary file first, so that the web app never reads
    # a file that is only partly written.
    temporary_file = ADMINS_FILE.with_suffix(".tmp")
    with open(temporary_file, "w") as file:
        json.dump({"updated": now.isoformat(), "admins": admin_rows}, file, indent=1)
    os.replace(temporary_file, ADMINS_FILE)
    print(f"Wrote {len(admin_rows)} admins to {ADMINS_FILE}.")


if __name__ == "__main__":
    main()
