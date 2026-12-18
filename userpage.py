"""Get the user page of the target admin, with the username hidden.

The web app calls get_page_html() for the user page game. The first
call for each target downloads the page from English Wikipedia and saves
a cleaned copy in the data folder. Later calls read the saved copy, so
we download each page only once.
"""

import html
import os
import re
from html.parser import HTMLParser
from urllib.parse import quote

import requests

from game import DATA_DIR
from refresh_data import USER_AGENT

ENWIKI_URL = "https://en.wikipedia.org"

# The styles of the Vector 2022 skin, which most readers of English
# Wikipedia see. The page does not list them, but they style tables,
# headings and external links.
SKIN_STYLES_URL = f"{ENWIKI_URL}/w/load.php?lang=en&modules=skins.vector.styles&only=styles&skin=vector-2022"

# The text that replaces the username. It always has the same length,
# so it does not tell the player how long the username is.
USERNAME_REPLACEMENT = "█████"

# Remove these attributes from all tags, and all attributes that start
# with "data-mw". Without "href", links are not clickable. The others are
# data for wiki editors, which can contain the username and make the
# file much bigger. Do not remove "typeof" and "rel": the wiki styles use
# them, for example for the frames around images.
REMOVED_ATTRIBUTES = {"href", "data-parsoid", "about", "property", "resource"}

# Remove these tags. In the page body, <link> and <meta> are categories
# and other data that the browser does not show.
REMOVED_TAGS = {"script", "link", "meta"}

# Do not hide the username in these attributes. They are the addresses
# of images, and an image file name can contain the username. If we
# changed the address, the image would not load.
IMAGE_ADDRESS_ATTRIBUTES = {"src", "srcset"}

# Tags that do not have an end tag.
VOID_TAGS = {"area", "br", "col", "hr", "img", "input", "source", "track", "wbr"}

# Styles that we add after the wiki styles. They change some skin styles
# that are for a full wiki page, not for a page in a frame.
EXTRA_STYLES = """
html { color-scheme: light; }
/*
 * On the wiki, the page title is above the content. Some user pages put
 * icons in the title row with "position: absolute; top: 0". The top
 * padding makes an empty row in place of the title, for these icons.
 */
body {
	position: relative;
	margin: 0;
	padding: 48px 16px 8px;
	background-color: #fff;
	color: #202122;
	font-family: sans-serif;
	font-size: 0.875em;
	line-height: 1.6;
	/* The skin makes the body as high as the window. */
	height: auto;
}
/* The links do not go anywhere. The skin gives them their colours. */
a { cursor: default; }
a:hover { text-decoration: none; }
"""


def make_username_pattern(username):
    """Return a regular expression that finds the username in a text.

    It ignores case. Between any two letters of the username, it also
    accepts spaces, "_" or "%20", or none of them. So for "Example User"
    it also finds "Example_User", "ExampleUser" and "E X A M P L E U S E R".
    """
    letters = [re.escape(letter) for letter in username.replace(" ", "")]
    return re.compile(r"(?:[\s_]|%20)*".join(letters), re.IGNORECASE)


class UserPageCleaner(HTMLParser):
    """Read the HTML of a page from the MediaWiki REST API and make a cleaned copy.

    The copy has the stylesheets from the page head and all of the page
    body, but with the username hidden, links removed and editor data
    removed. Call feed() with the HTML, then get_html().
    """

    def __init__(self, username):
        super().__init__(convert_charrefs=True)
        self.username_pattern = make_username_pattern(username)
        # Load the skin styles first, so the page's own styles can change them.
        self.stylesheet_urls = [SKIN_STYLES_URL]
        # The tags and text of the body, in order. The text is not
        # escaped yet, because get_html() must hide the username first.
        self.body_parts = []
        # The positions in body_parts that hold page text.
        self.text_part_indexes = []
        self.inside_body = False
        # Inside <script> or <style>, the text is code, not HTML.
        self.code_tag = None

    def hide_username(self, text):
        return self.username_pattern.sub(USERNAME_REPLACEMENT, text)

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.code_tag = tag

        if not self.inside_body:
            attributes = dict(attrs)
            if tag == "link" and attributes.get("rel") == "stylesheet":
                # The URL starts with "/w/load.php", so add the wiki address.
                self.stylesheet_urls.append(ENWIKI_URL + attributes["href"])
            if tag != "body":
                return
            self.inside_body = True

        if tag in REMOVED_TAGS:
            return
        attribute_text = ""
        for name, value in attrs:
            if name in REMOVED_ATTRIBUTES or name.startswith("data-mw"):
                continue
            if value is None:
                attribute_text += f" {name}"
                continue
            if name not in IMAGE_ADDRESS_ATTRIBUTES:
                value = self.hide_username(value)
            attribute_text += f' {name}="{html.escape(value)}"'
        self.body_parts.append(f"<{tag}{attribute_text}>")

    def handle_startendtag(self, tag, attrs):
        # For example <img ... />. Write it as <img ...>, which means the same.
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag == self.code_tag:
            self.code_tag = None
        if self.inside_body and tag not in REMOVED_TAGS and tag not in VOID_TAGS:
            self.body_parts.append(f"</{tag}>")
        if tag == "body":
            self.inside_body = False

    def handle_data(self, data):
        if not self.inside_body or self.code_tag == "script":
            return
        if self.code_tag == "style":
            # CSS must not be escaped like HTML text.
            self.body_parts.append(data)
        else:
            self.text_part_indexes.append(len(self.body_parts))
            self.body_parts.append(data)

    def hide_username_in_text(self):
        """Hide the username in the page text, also where tags split it.

        For example, a signature can show "Exam" and "ple" in two links
        with different colours. Each link has its own piece of text, so
        we join all the pieces, find the username in the joined text,
        and then change each piece that has a part of the username.
        The first piece gets the replacement. We remove the part of the
        username from the other pieces.
        """
        text_pieces = [self.body_parts[index] for index in self.text_part_indexes]
        joined_text = "".join(text_pieces)
        username_matches = list(self.username_pattern.finditer(joined_text))

        piece_start = 0
        for index, piece in zip(self.text_part_indexes, text_pieces):
            piece_end = piece_start + len(piece)
            new_piece = ""
            # The position in joined_text up to which we have copied the piece.
            copied_up_to = piece_start
            for match in username_matches:
                if match.end() <= piece_start or match.start() >= piece_end:
                    continue
                overlap_start = max(match.start(), piece_start)
                overlap_end = min(match.end(), piece_end)
                new_piece += joined_text[copied_up_to:overlap_start]
                if overlap_start == match.start():
                    new_piece += USERNAME_REPLACEMENT
                copied_up_to = overlap_end
            new_piece += joined_text[copied_up_to:piece_end]
            self.body_parts[index] = html.escape(new_piece, quote=False)
            piece_start = piece_end

    def get_html(self):
        """Return the cleaned copy as a complete HTML document."""
        self.hide_username_in_text()
        stylesheets = "".join(
            f'<link rel="stylesheet" href="{html.escape(url)}">'
            for url in self.stylesheet_urls
        )
        # The <base> tag makes addresses in the page, such as images,
        # load from Wikipedia. The links do not have addresses any more,
        # so they cannot go to Wikipedia.
        return (
            '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
            f'<base href="{ENWIKI_URL}/wiki/">{stylesheets}'
            f"<style>{EXTRA_STYLES}</style></head>"
            + "".join(self.body_parts)
            + "</html>"
        )


def fetch_page_html(username):
    """Download the user page of `username` and return a cleaned copy."""
    title = "User:" + username.replace(" ", "_")
    response = requests.get(
        # quote() changes characters such as "?" that are not allowed in a URL path.
        f"{ENWIKI_URL}/w/rest.php/v1/page/{quote(title)}/html",
        headers={"User-Agent": USER_AGENT},
        timeout=30,
    )
    response.raise_for_status()
    cleaner = UserPageCleaner(username)
    cleaner.feed(response.text)
    cleaner.close()
    return cleaner.get_html()


def get_page_html(target):
    """Return the cleaned user page of the target admin.

    The first call for a target downloads the page and saves it in a
    file that has the game ID in its name. If the target of the day is
    replaced (see reset_today.py), the game ID changes, so we download
    the new target's page. Raises requests.RequestException if the
    download fails.
    """
    page_file = DATA_DIR / f"userpage-{target['game_id']}.html"
    if page_file.exists():
        return page_file.read_text(encoding="utf-8")

    page_html = fetch_page_html(target["name"])

    # Delete the pages of earlier games, so the files do not collect.
    for old_page_file in DATA_DIR.glob("userpage-*.html"):
        if old_page_file != page_file:
            old_page_file.unlink(missing_ok=True)
    DATA_DIR.mkdir(exist_ok=True)
    # Write to a temporary file first, so that another request never
    # reads a file that is only partly written. Each web server process
    # uses its own temporary file, because two processes can download
    # the page at the same time.
    temporary_file = page_file.with_suffix(f".{os.getpid()}.tmp")
    temporary_file.write_text(page_html, encoding="utf-8")
    os.replace(temporary_file, page_file)
    return page_html
