"""The Adminguessr web app.

Toolforge's Python webservice looks for a Flask object called `app` in
this file. To run it locally:

    flask --app app run --debug
"""

from flask import Flask, jsonify, render_template, request

import game

app = Flask(__name__)

NO_DATA_ERROR = "There is no admin data yet. Run refresh_data.py first."
NEW_DAY_ERROR = "A new day has started. Reload the page to play today's game."


@app.route("/")
def index():
    return render_template("index.html", max_guesses=game.MAX_GUESSES)


@app.route("/api/admins")
def admin_list():
    """Return the names that players can guess, and the date of the game."""
    admin_data = game.load_admin_data()
    if admin_data is None:
        return jsonify(error=NO_DATA_ERROR), 503
    return jsonify(
        date=game.utc_today().isoformat(),
        max_guesses=game.MAX_GUESSES,
        updated=admin_data["updated"],
        admins=sorted(admin["name"] for admin in admin_data["admins"]),
    )


@app.route("/api/guess", methods=["POST"])
def guess():
    """Compare a guessed admin with today's target."""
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

    target = game.get_target(today, admin_data["admins"])
    return jsonify(
        name=guessed["name"],
        correct=guessed["name"] == target["name"],
        facets=game.compare(guessed, target),
    )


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
    return jsonify(name=target["name"], facets=game.compare(target, target))


if __name__ == "__main__":
    app.run(debug=True)
