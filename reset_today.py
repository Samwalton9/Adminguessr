"""Replace today's target admin with a different one.

Use this if there is a problem with today's target. The new target gets
a new game ID, so players who already guessed today start again when
they reload the page.

    python reset_today.py

The script does not show the new target, so you can still play.
"""

import random

import game


def main():
    admin_data = game.load_admin_data()
    if admin_data is None:
        print("There is no admin data yet. Run refresh_data.py first.")
        return

    today = game.utc_today()
    targets = game.load_targets()
    # The current target of today is in `targets`, so choose_target()
    # does not choose it again. Use a random seed that is not the date,
    # so the choice is different from the first one.
    target = game.choose_target(today, admin_data["admins"], targets, random.Random())
    game.save_target(today, target, targets)
    print(f"Replaced the target for {today.isoformat()}.")


if __name__ == "__main__":
    main()
