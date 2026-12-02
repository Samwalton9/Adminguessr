# Adminguessr

A daily guessing game: find today's English Wikipedia administrator in five
guesses. After each guess, the game shows how the guessed admin compares to
the answer (edit count, user groups, registration year and more).

## How it works

- `refresh_data.py` uses the MediaWiki API to download information about
  admins with 5 or more admin actions (deletions, blocks, protections and
  user rights changes) in the past 30 days. It saves this in
  `data/admins.json`. Run it once a day.
- `app.py` is the Flask web app. `game.py` contains the game rules.
- The first request of each UTC day picks the target admin and saves it in
  `data/targets.json`. An admin is not picked again within 30 days.
- The page uses [Codex](https://doc.wikimedia.org/codex/) and Vue. Copies of
  them are in `static/vendor/`, because Toolforge tools must not load files
  from other websites. The versions are the same as MediaWiki core uses
  (Codex and Codex design tokens 2.8.0, Vue 3.5.45).
- The page uses dark mode when the player's device does.

### Privacy

The server stores nothing about players. Each player's guesses for the
current day are stored in their own browser (localStorage), and are
replaced when the next day starts.

## Run it locally

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python refresh_data.py         # takes some minutes
flask --app app run --debug
```

Then open http://127.0.0.1:5000/.

## Run it on Toolforge

These steps assume the tool is called `adminguessr`.

```
ssh login.toolforge.org
become adminguessr
git clone https://github.com/Samwalton9/Adminguessr.git ~/www/python/src

# Make the virtual environment inside the same image that the tool uses.
webservice python3.13 shell
python3 -m venv ~/www/python/venv
~/www/python/venv/bin/pip install -r ~/www/python/src/requirements.txt
exit

# Get the data for the first time, then refresh it every day.
toolforge jobs run first-refresh --image python3.13 --wait \
    --command 'cd $HOME/www/python/src && $HOME/www/python/venv/bin/python refresh_data.py'
toolforge jobs load ~/www/python/src/jobs.yaml

webservice python3.13 start
```

To deploy changes later: `cd ~/www/python/src && git pull && webservice restart`.
