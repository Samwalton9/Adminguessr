"""The Adminguessr web app.

Toolforge's Python webservice looks for a Flask object called `app` in
this file. To run it locally:

    flask --app app run --debug
"""

import random

import requests
from flask import Flask, Response, jsonify, render_template, request

import game
import userpage

app = Flask(__name__)

NO_DATA_ERROR = "There is no admin data yet. Run refresh_data.py first."
NEW_DAY_ERROR = "A new day has started. Reload the page to play today's game."
GAME_CHANGED_ERROR = "Today's game has changed. Reload the page to start again."
PAGE_DOWNLOAD_ERROR = "Could not get the user page from Wikipedia. Reload the page to try again."

# The browser only lets the user page load styles, images and fonts from
# Wikimedia websites, and does not run any scripts in it.
WIKIMEDIA_SOURCES = "https://*.wikipedia.org https://*.wikimedia.org"
USERPAGE_SECURITY_POLICY = (
    "default-src 'none'; "
    f"style-src 'unsafe-inline' {WIKIMEDIA_SOURCES}; "
    f"img-src data: {WIKIMEDIA_SOURCES}; "
    f"font-src data: {WIKIMEDIA_SOURCES}; "
    "base-uri https://en.wikipedia.org; "
    "form-action 'none'; "
    "frame-ancestors 'self'"
)


# The icons are SVG paths in a 20 by 20 view box, like the Codex icons.
# This is the "search" icon of Codex: a magnifying glass. Sortable uses
# it for Adminguessr too, and static/favicon.svg has the same path.
ADMINGUESSR_ICON = "M12.2 13.6a7 7 0 1 1 1.4-1.4l5.4 5.4-1.4 1.4zM3 8a5 5 0 1 0 10 0A5 5 0 0 0 3 8"

# The other games in the games menu of the header.
OTHER_GAMES = [
    {
        "name": "Sortable",
        "url": "https://sortable.toolforge.org/",
        # The sort arrows of a sortable wikitable.
        "icon": "M10 1 17 8H3zM3 12h14l-7 7z",
    },
]


class GameError(Exception):
    """An error that the API returns to the page, with an HTTP status code."""

    def __init__(self, message, status_code):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@app.context_processor
def header_variables():
    """Give every template the values that the header uses."""
    return dict(adminguessr_icon=ADMINGUESSR_ICON, other_games=OTHER_GAMES)


@app.errorhandler(GameError)
def game_error(error):
    return jsonify(error=error.message), error.status_code


@app.route("/")
def index():
    return render_template("index.html", max_guesses=game.MAX_GUESSES)


@app.route("/api/admins")
def admin_list():
    """Return the names that players can guess, and the date and ID of the game."""
    admin_data = game.load_admin_data()
    if admin_data is None:
        return jsonify(error=NO_DATA_ERROR), 503
    today = game.utc_today()
    target = game.get_target(today, admin_data["admins"])
    return jsonify(
        date=today.isoformat(),
        # Targets from before game IDs were added do not have one.
        game_id=target.get("game_id"),
        max_guesses=game.MAX_GUESSES,
        updated=admin_data["updated"],
        admins=sorted(admin["name"] for admin in admin_data["admins"]),
    )


@app.route("/api/guess", methods=["POST"])
def guess():
    """Compare a guessed admin with today's target.

    The page also sends the names of the player's earlier guesses, so we
    can count how many admins fit all the clues. The server does not
    store the guesses.
    """
    today = game.utc_today()
    request_json = request.get_json(silent=True) or {}
    if request_json.get("date") != today.isoformat():
        return jsonify(error=NEW_DAY_ERROR), 409

    admin_data = game.load_admin_data()
    if admin_data is None:
        return jsonify(error=NO_DATA_ERROR), 503

    admins_by_name = {admin["name"]: admin for admin in admin_data["admins"]}
    guessed = admins_by_name.get(request_json.get("name"))
    if guessed is None:
        return jsonify(error="That is not one of the admins you can guess."), 400

    # Ignore earlier guesses that are not in the data. This can happen if
    # the data was refreshed after the guess.
    earlier_names = request_json.get("earlier_guesses")
    if not isinstance(earlier_names, list):
        earlier_names = []
    earlier_admins = [
        admins_by_name[name]
        for name in earlier_names[:game.MAX_GUESSES]
        if isinstance(name, str) and name in admins_by_name
    ]

    target = game.get_target(today, admin_data["admins"])
    if request_json.get("game_id") != target.get("game_id"):
        return jsonify(error=GAME_CHANGED_ERROR), 409

    # The target is a copy from the start of the day, and the data can
    # change after a refresh. For a correct guess, use the copy, so that
    # all the facets match.
    if guessed["name"] == target["name"]:
        guessed = target

    return jsonify(
        name=guessed["name"],
        correct=guessed["name"] == target["name"],
        facets=game.compare(guessed, target),
        possible_admins=game.count_possible_admins(
            earlier_admins + [guessed], target, admin_data["admins"]
        ),
        summary=game.summarize(earlier_admins + [guessed], target),
    )


@app.route("/api/last-chance")
def last_chance():
    """Return the names for the last chance, after the last wrong guess.

    The page sends the names that the player guessed, with one
    "guessed" parameter for each name.
    """
    today = game.utc_today()
    if request.args.get("date") != today.isoformat():
        return jsonify(error=NEW_DAY_ERROR), 409

    admin_data = game.load_admin_data()
    if admin_data is None:
        return jsonify(error=NO_DATA_ERROR), 503

    target = game.get_target(today, admin_data["admins"])
    if request.args.get("game_id") != target.get("game_id"):
        return jsonify(error=GAME_CHANGED_ERROR), 409

    # Use the game as the random seed, so the options are the same each
    # time the page asks with the same guesses. If they were different,
    # a player could ask many times and find the name that is always there.
    random_generator = random.Random(f"{today.isoformat()} {target.get('game_id')}")
    options = game.choose_last_chance_options(
        target, admin_data["admins"], set(request.args.getlist("guessed")), random_generator
    )
    return jsonify(options=options)


@app.route("/api/answer")
def answer():
    """Return today's target. The page asks for this after the last wrong guess."""
    today = game.utc_today()
    if request.args.get("date") != today.isoformat():
        return jsonify(error=NEW_DAY_ERROR), 409

    admin_data = game.load_admin_data()
    if admin_data is None:
        return jsonify(error=NO_DATA_ERROR), 503

    target = game.get_target(today, admin_data["admins"])
    if request.args.get("game_id") != target.get("game_id"):
        return jsonify(error=GAME_CHANGED_ERROR), 409

    return jsonify(name=target["name"], facets=game.compare(target, target))


# The user page game. The player guesses the admin from their user page,
# with their username hidden. A guess is only right or wrong.

def load_userpage_game(request_date, request_game_id):
    """Return the admins and the target of today's user page game.

    Raises GameError if the page asks about a different game, for
    example because a new day has started.
    """
    today = game.utc_today()
    if request_date != today.isoformat():
        raise GameError(NEW_DAY_ERROR, 409)

    admin_data = game.load_admin_data()
    if admin_data is None:
        raise GameError(NO_DATA_ERROR, 503)

    admins = game.admins_with_user_pages(admin_data["admins"])
    target = game.get_target(today, admins, game.USERPAGE_TARGETS_FILE, only_name=True)
    if request_game_id != target["game_id"]:
        raise GameError(GAME_CHANGED_ERROR, 409)
    return admins, target


@app.route("/userpage")
def userpage_index():
    # TEMPORARY: show today's target, for testing. Only in debug mode.
    debug_target_name = None
    admin_data = game.load_admin_data()
    if app.debug and admin_data is not None:
        admins = game.admins_with_user_pages(admin_data["admins"])
        debug_target = game.get_target(
            game.utc_today(), admins, game.USERPAGE_TARGETS_FILE, only_name=True
        )
        debug_target_name = debug_target["name"]
    return render_template(
        "userpage.html",
        max_guesses=game.USERPAGE_MAX_GUESSES,
        debug_target_name=debug_target_name,
    )


# TEMPORARY: replace today's target with a random admin, for testing.
# Only in debug mode. This does the same as "python reset_today.py userpage".
@app.route("/api/userpage/debug-next-target", methods=["POST"])
def userpage_debug_next_target():
    if not app.debug:
        raise GameError("This only works in debug mode.", 403)
    admin_data = game.load_admin_data()
    if admin_data is None:
        raise GameError(NO_DATA_ERROR, 503)
    today = game.utc_today()
    admins = game.admins_with_user_pages(admin_data["admins"])
    targets = game.load_targets(game.USERPAGE_TARGETS_FILE)
    target = game.choose_target(today, admins, targets, random.Random(), only_name=True)
    game.save_target(today, target, targets, game.USERPAGE_TARGETS_FILE)
    return jsonify(ok=True)


@app.route("/api/userpage/admins")
def userpage_admin_list():
    """Return the names that players can guess, and the date and ID of the game."""
    admin_data = game.load_admin_data()
    if admin_data is None:
        raise GameError(NO_DATA_ERROR, 503)
    today = game.utc_today()
    admins = game.admins_with_user_pages(admin_data["admins"])
    target = game.get_target(today, admins, game.USERPAGE_TARGETS_FILE, only_name=True)
    return jsonify(
        date=today.isoformat(),
        game_id=target["game_id"],
        max_guesses=game.USERPAGE_MAX_GUESSES,
        updated=admin_data["updated"],
        admins=sorted(admin["name"] for admin in admins),
    )


@app.route("/api/userpage/page")
def userpage_page():
    """Return the target's user page, with the username hidden.

    The game shows this in an <iframe>. Errors are plain text, because
    the player sees them in the <iframe>.
    """
    try:
        _admins, target = load_userpage_game(request.args.get("date"), request.args.get("game_id"))
        page_html = userpage.get_page_html(target)
    except GameError as error:
        return Response(error.message, status=error.status_code, mimetype="text/plain")
    except requests.RequestException:
        return Response(PAGE_DOWNLOAD_ERROR, status=502, mimetype="text/plain")

    response = Response(page_html, mimetype="text/html")
    response.headers["Content-Security-Policy"] = USERPAGE_SECURITY_POLICY
    return response


@app.route("/api/userpage/guess", methods=["POST"])
def userpage_guess():
    """Tell the page if the guessed admin is the target."""
    request_json = request.get_json(silent=True) or {}
    admins, target = load_userpage_game(request_json.get("date"), request_json.get("game_id"))
    admin_names = {admin["name"] for admin in admins}
    guessed_name = request_json.get("name")
    # The target can be missing from the admins if the data was refreshed
    # after the target was picked.
    if not isinstance(guessed_name, str) or (
        guessed_name not in admin_names and guessed_name != target["name"]
    ):
        raise GameError("That is not one of the admins you can guess.", 400)
    return jsonify(name=guessed_name, correct=guessed_name == target["name"])


@app.route("/api/userpage/last-chance")
def userpage_last_chance():
    """Return the names for the last chance, after the last wrong guess.

    This works like last_chance() in the other game.
    """
    admins, target = load_userpage_game(request.args.get("date"), request.args.get("game_id"))
    random_generator = random.Random(f"userpage {request.args.get('date')} {target['game_id']}")
    options = game.choose_last_chance_options(
        target, admins, set(request.args.getlist("guessed")), random_generator
    )
    return jsonify(options=options)


@app.route("/api/userpage/answer")
def userpage_answer():
    """Return today's target. The page asks for this after the last wrong guess."""
    _admins, target = load_userpage_game(request.args.get("date"), request.args.get("game_id"))
    return jsonify(name=target["name"])


if __name__ == "__main__":
    app.run(debug=True)
