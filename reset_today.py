"""Replace today's target admin with a different one.

Use this if there is a problem with today's target. The new target gets
a new game ID, so players who already guessed today start again when
they reload the page.

    python reset_today.py            # the classic game
    python reset_today.py userpage   # the user page game

The script does not show the new target, so you can still play.
"""

import random
import sys

import game


def main():
    admin_data = game.load_admin_data()
    if admin_data is None:
        print("There is no admin data yet. Run refresh_data.py first.")
        return

    if sys.argv[1:] == ["userpage"]:
        targets_file = game.USERPAGE_TARGETS_FILE
        admins = game.admins_with_user_pages(admin_data["admins"])
        only_name = True
    else:
        targets_file = game.TARGETS_FILE
        admins = admin_data["admins"]
        only_name = False

    today = game.utc_today()
    targets = game.load_targets(targets_file)
    # The current target of today is in `targets`, so choose_target()
    # does not choose it again. Use a random seed that is not the date,
    # so the choice is different from the first one.
    target = game.choose_target(today, admins, targets, random.Random(), only_name)
    game.save_target(today, target, targets, targets_file)
    print(f"Replaced the target in {targets_file.name} for {today.isoformat()}.")


if __name__ == "__main__":
    main()
