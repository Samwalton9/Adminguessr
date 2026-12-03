"""The Adminguessr web app.

Toolforge's Python webservice looks for a Flask object called `app` in
this file. To run it locally:

    flask --app app run --debug
"""

import random

from flask import Flask, jsonify, render_template, request

import game

app = Flask(__name__)

NO_DATA_ERROR = "There is no admin data yet. Run refresh_data.py first."
NEW_DAY_ERROR = "A new day has started. Reload the page to play today's game."
GAME_CHANGED_ERROR = "Today's game has changed. Reload the page to start again."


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


if __name__ == "__main__":
    app.run(debug=True)
