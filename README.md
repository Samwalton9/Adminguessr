# Adminguessr

A daily guessing game: find today's English Wikipedia administrator. There
are two games, each with its own admin every day:

- **Classic** (`/`): ten guesses. After each guess, the game shows how the
  guessed admin compares to the answer (edit count, user groups,
  registration year and more).
- **User page** (`/userpage`): five guesses. The game shows the admin's user
  page, with their username hidden.

The code was generated with Claude Opus 5.5.

## How it works

- `refresh_data.py` uses the MediaWiki API to download information about
  admins with 5 or more admin actions (deletions, blocks, protections and
  user rights changes) in the past 30 days. It also checks which of them
  have a user page that is not a redirect. It saves this in
  `data/admins.json`. Run it once a day.
- `app.py` is the Flask web app. `game.py` contains the game rules.
- The first request of each UTC day picks the target admin and saves it in
  `data/targets.json` (classic) or `data/userpage_targets.json` (user page).
  An admin is not picked again in the same game within 30 days.
- `userpage.py` downloads the target's user page from the MediaWiki REST
  API, once for each game. It hides the username, removes the links and
  saves the result in `data/userpage-<game ID>.html`. The page shows it in
  a sandboxed `<iframe>`, so scripts and forms in it do not work.
- The page uses [Codex](https://doc.wikimedia.org/codex/) and Vue. Copies of
  them are in `static/vendor/`, because Toolforge tools must not load files
  from other websites. The versions are the same as MediaWiki core uses
  (Codex and Codex design tokens 2.8.0, Vue 3.5.45).
- The page uses dark mode when the player's device does.

### Privacy

The server stores nothing about players. Each player's guesses for the
current day are stored in their own browser (localStorage), and are
replaced when the next day starts.

In the user page game, the player's browser loads the user page's styles
and images from Wikipedia and Wikimedia Commons, like any page that shows
Wikipedia content. All other files come from this tool.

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

The tool uses the Toolforge
[Components Service](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Deploy_your_tool).
`toolforge.yaml` lists the parts of the tool: the website (`web`) and the
daily data refresh (`refresh-data`). Toolforge makes one container image
from this Git repository for both of them. The `Procfile` tells the image
how to start the website (`web`) and how to refresh the data (`refresh`).
`.python-version` sets the Python version.

The website and the daily job run in different containers, so they keep
the data in the tool's home directory (`$TOOL_DATA_DIR/data`). This is
why they both have `mount: all`.

These steps assume the tool is called `adminguessr`. Push your changes to
GitHub first, because Toolforge gets the code and `toolforge.yaml` from
there.

```
ssh login.toolforge.org
become adminguessr

# Give Toolforge the configuration. Do this one time only: after this,
# each deployment gets toolforge.yaml from GitHub again.
curl https://raw.githubusercontent.com/Samwalton9/Adminguessr/main/toolforge.yaml | toolforge config create

# Make the image and start the website and the daily job.
toolforge deploy create
toolforge deploy show

# Get the data for the first time. This takes about 15 minutes.
toolforge jobs run first-refresh --image tool-adminguessr/tool-adminguessr:latest \
    --command refresh --mount=all --wait 1800
```

To deploy changes later, push them to GitHub, then:

```
toolforge deploy create
```

To see the logs, use `toolforge webservice buildservice logs -f` or
`toolforge jobs logs refresh-data`.

### Move from the old setup

Before `toolforge.yaml`, the tool used `toolforge build start`,
`toolforge webservice start` and a `jobs.yaml` file. To move a tool from
that setup, stop the old website and delete the old job first. If you
do not, the deployment fails because the tool's URL is already in use.

```
toolforge webservice stop
toolforge jobs delete refresh-data
rm ~/service.template ~/jobs.yaml
```

Then do the `toolforge config create` and `toolforge deploy create`
steps above. The data stays in the tool's home directory, so you do not
need to get it again.

### Replace today's admin

If there is a problem with today's admin, `reset_today.py` picks a
different one. Players who already guessed today start again when they
reload the page. The script does not show the new admin.

```
toolforge jobs run reset-today --image tool-adminguessr/tool-adminguessr:latest \
    --command reset-today --mount=all --wait
```

For the user page game, use `--command reset-today-userpage`.

Locally, run `python reset_today.py`, or `python reset_today.py userpage`
for the user page game.

## License

The code of Adminguessr is under the MIT License (see `LICENSE`).
The files in `static/vendor/` have their own licenses, which are in the
same folders: Codex and the Codex design tokens use GPL-2.0-or-later, and
Vue uses MIT.
