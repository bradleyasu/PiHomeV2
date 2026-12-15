"""Add a calendar from your phone.

The Calendars sheet shows a QR code for ``http://<pi>:8989/calendar/add?k=<token>``.
That opens a small form (name + the calendar's secret iCal address) that posts
back to the same path; the form travels in the request body, so the secret
address never appears in a URL or a request log. The token is made when the sheet
opens and forgotten when it closes, so only someone looking at the screen can add.

Kivy-free (tests in ``tests/test_addpage.py``): ``handle()`` takes the parsed
parameters and returns the page to send plus what to add, if anything.
"""

import html
import secrets

PATH = "/calendar/add"


def new_token():
    return secrets.token_urlsafe(9)


def page_url(host, port, token):
    return "http://{}:{}{}?k={}".format(host, port, PATH, token)


def normalize_url(url):
    """webcal:// -> https://; anything that isn't http(s) is refused (None)."""
    url = (url or "").strip()
    if url.lower().startswith("webcal://"):
        url = "https://" + url[len("webcal://"):]
    if not url.lower().startswith(("https://", "http://")) or len(url) < 12 or " " in url:
        return None
    return url


def looks_like_ics(text):
    return "BEGIN:VCALENDAR" in (text or "")[:2000].upper()


def _one(params, key):
    v = params.get(key) or [""]
    return (v[0] if isinstance(v, list) else str(v)).strip()


def handle(params, token, fetch, method="GET"):
    """Answer one request. ``fetch(url)`` returns the feed text or raises.

    Returns (html, added) where added is (name, url) to save, or None.
    """
    if not token or not secrets.compare_digest(_one(params, "k"), token):
        return page(None, error="This link has expired. Open Calendars on PiHome and scan the new code."), None
    if method != "POST":
        return page(token), None
    name = _one(params, "name")[:40] or "Calendar"
    url = normalize_url(_one(params, "url"))
    if url is None:
        return page(token, name=name, error="That doesn't look like a calendar address. "
                    "It should start with https:// or webcal://"), None
    try:
        text = fetch(url)
    except Exception:
        return page(token, name=name, error="PiHome couldn't open that address. "
                    "Check it is the secret address in iCal format."), None
    if not looks_like_ics(text):
        return page(token, name=name, error="That address didn't return a calendar. "
                    "Use the secret address in iCal format (.ics)."), None
    return done_page(name), (name, url)


_STYLE = """
body{margin:0;font-family:-apple-system,system-ui,sans-serif;background:#1F1C19;color:#F4EFE8}
main{max-width:460px;margin:0 auto;padding:28px 20px}
h1{font-size:24px;margin:0 0 6px}p{color:#C9C2B8;line-height:1.45;margin:0 0 18px}
label{display:block;font-weight:700;font-size:14px;margin:16px 0 6px;color:#D9D1C7}
input{width:100%;box-sizing:border-box;font-size:16px;padding:13px 14px;border-radius:12px;
border:1px solid rgba(255,255,255,.16);background:#2A2623;color:#F4EFE8}
button{margin-top:22px;width:100%;font-size:17px;font-weight:800;padding:15px;border:0;
border-radius:26px;background:#F0A57F;color:#1E1A17}
.err{background:rgba(240,120,110,.14);color:#F4B3AA;padding:12px 14px;border-radius:12px}
small{display:block;color:#A9A198;margin-top:18px;line-height:1.45}
"""


def page(token, name="", error=""):
    err = '<p class="err">{}</p>'.format(html.escape(error)) if error else ""
    if token is None:
        body = "<h1>Add a calendar</h1>" + err
    else:
        body = """<h1>Add a calendar to PiHome</h1>
<p>Paste the calendar's secret address in iCal format. In Google Calendar it's under
Settings, your calendar, Integrate calendar.</p>{err}
<form method="post" action="{path}?k={token}">
<label for="name">Name</label>
<input id="name" name="name" maxlength="40" placeholder="Family" value="{name}">
<label for="url">Secret iCal address</label>
<input id="url" name="url" type="url" required placeholder="https://calendar.google.com/...basic.ics"
autocomplete="off" autocapitalize="off" spellcheck="false">
<button type="submit">Add calendar</button>
</form>
<small>The address goes straight to your PiHome on this network and is kept there.</small>""".format(
            err=err, path=PATH, token=html.escape(token), name=html.escape(name))
    return _wrap(body)


def done_page(name):
    return _wrap("<h1>Added {}</h1><p>It shows on PiHome in a moment. "
                 "You can add another from the same code, or close this page.</p>".format(html.escape(name)))


def _wrap(body):
    return ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<title>PiHome Calendar</title><style>{}</style></head><body><main>{}</main></body></html>"
            ).format(_STYLE, body)
