"""Refreshes the Latest videos and newest Shorts rows from the public YouTube channel page.

Stops with an error, changing nothing, if YouTube does not return a readable list.
"""
import datetime, html, io, json, pathlib, re, sys, urllib.request
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[2]
CHANNEL = "https://www.youtube.com/@robertsyuniverseofficial/"
LATEST, SHORTS = 3, 8
ID = re.compile(r"[\w-]{11}")
e = lambda s: html.escape(s, quote=True)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read()


def page(tab):
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", get(CHANNEL + tab).decode("utf-8", "replace"), re.S)
    if not m:
        sys.exit(f"YouTube did not return a readable {tab} page. Nothing was changed.")
    return json.loads(m[1])


def walk(o, key):
    if isinstance(o, dict):
        for k, v in o.items():
            if k == key:
                yield v
            yield from walk(v, key)
    elif isinstance(o, list):
        for v in o:
            yield from walk(v, key)


def videos(data):
    out = {}
    for v in walk(data, "lockupViewModel"):
        length = next((b["text"] for b in walk(v.get("contentImage"), "thumbnailBadgeViewModel") if re.fullmatch(r"(\d+:)?\d+:\d\d", b.get("text", ""))), None)
        if length and ID.fullmatch(v.get("contentId", "")):  # no length: live or upcoming
            out[v["contentId"]] = (v["metadata"]["lockupMetadataViewModel"]["title"]["content"].strip(), length)
    return out


def shorts(data):
    out = {}
    for v in walk(data, "shortsLockupViewModel"):
        vid = v.get("entityId", "").replace("shorts-shelf-item-", "")
        title = re.sub(r"\s*#\S+", "", v.get("overlayMetadata", {}).get("primaryText", {}).get("content", "")).strip()
        if ID.fullmatch(vid) and title:
            out[vid] = title
    return out


def minutes(length):
    p = [int(x) for x in length.split(":")]
    return max(1, round((p[-1] + 60 * p[-2] + (3600 * p[0] if len(p) == 3 else 0)) / 60))


def picture(path, urls, size):
    f = ROOT / path
    if f.exists():
        return
    for u in urls:
        try:
            im = Image.open(io.BytesIO(get(u))).convert("RGB")
            break
        except OSError:
            continue
    else:
        sys.exit(f"No thumbnail found for {path}. Nothing was changed.")
    w, h = size  # crop to the exact shape, then resize
    k = min(im.width / w, im.height / h)
    cw, ch = w * k, h * k
    box = ((im.width - cw) / 2, (im.height - ch) / 2, (im.width + cw) / 2, (im.height + ch) / 2)
    im.resize(size, Image.LANCZOS, box=box).save(f, quality=82)


def video_card(vid, title, length):
    name, _, line = (x.strip() for x in title.partition("|"))
    extra = f'\n            <span class="line">{e(line)}</span>' if line else ""
    return f'''        <li class="card">
          <a href="https://www.youtube.com/watch?v={vid}" target="_blank" rel="noopener noreferrer">
            <span class="thumb"><img src="assets/video/{vid}.webp" width="800" height="450" alt="" loading="lazy"></span>
            <span class="name">{e(name)}</span>{extra}
            <span class="mins">{minutes(length)} min</span>
            <span class="vh">(watch on YouTube, opens in a new tab)</span>
          </a>
        </li>'''


def short_card(vid, title):
    return f'''        <li><a href="https://www.youtube.com/shorts/{vid}" target="_blank" rel="noopener noreferrer">
          <img src="assets/shorts/{vid}.webp" width="405" height="720" alt="" loading="lazy"><span>{e(title)}</span><span class="vh">(Short on YouTube, opens in a new tab)</span></a></li>'''


def block(text, key):
    m = re.search(rf"(<!-- auto:{key}:start -->\n)(.*?)(\s*<!-- auto:{key}:end -->)", text, re.S)
    if not m:
        sys.exit(f"The {key} markers are missing from index.html. Nothing was changed.")
    return m


def write_llms(text):
    """llms.txt: a plain summary for AI tools, rebuilt from the page so it never goes out of date."""
    plain = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s))).strip()
    out = ["# Robert's YUniverse", "", "> Robert's YUniverse is a podcast and food series about Korean food, K-culture, global business and the future of pet health, hosted by Robert Yu.", "",
           "Robert Yu is the CEO of Yuyu Pharma and the founder of Yuyu Ventures.", "", "## Links", "",
           "- [Website](https://ryustudio.co/)", f"- [YouTube channel]({CHANNEL.rstrip('/')})", "- [Contact](https://ryustudio.co/#about)"]
    for sec in re.findall(r'<section id="[a-z]+" class="shelf".*?</section>', text, re.S):
        rows = []
        for url, body in re.findall(r'<li[^>]*>\s*<a href="(https://www\.youtube\.com/[^"]+)"[^>]*>(.*?)</a>', sec, re.S):
            spans = [(c, plain(t)) for c, t in re.findall(r'<span(?: class="(\w+)")?>(.*?)</span>', body, re.S)]
            name = next(t for c, t in spans if c in ("name", "") and t)
            line = next((t for c, t in spans if c == "line"), "")
            rows.append(f"- [{name}]({url})" + (f": {line}" if line else ""))
        if rows:
            out += ["", "## " + plain(re.search(r"<h2.*?</h2>", sec, re.S)[0]), ""] + rows
    (ROOT / "llms.txt").write_text("\n".join(out) + "\n", encoding="utf-8")


def main():
    f = ROOT / "index.html"
    text = f.read_text(encoding="utf-8")
    vids, shs = videos(page("videos")), shorts(page("shorts"))
    if not vids or not shs:
        sys.exit("YouTube returned an empty list. Nothing was changed.")

    # Latest: the newest few, plus any newer episode not yet placed in another section.
    rest = text.replace(block(text, "latest")[2], "")
    placed = set(re.findall(r"watch\?v=([\w-]{11})", rest))
    pick = [v for i, v in enumerate(vids) if i < LATEST or v not in placed]
    rest = text.replace(block(text, "shorts")[2], "")
    placed = set(re.findall(r"/shorts/([\w-]{11})", rest))
    new = [v for v in shs if v not in placed][:SHORTS]

    for v in pick:
        picture(f"assets/video/{v}.webp", [f"https://i.ytimg.com/vi/{v}/{q}.jpg" for q in ("maxresdefault", "hqdefault")], (800, 450))
    for v in new:
        picture(f"assets/shorts/{v}.webp", [f"https://i.ytimg.com/vi/{v}/{q}.jpg" for q in ("oar2", "oardefault", "hqdefault")], (405, 720))

    for key, cards in (("latest", [video_card(v, *vids[v]) for v in pick]), ("shorts", [short_card(v, shs[v]) for v in new])):
        m = block(text, key)
        text = text[:m.start(2)] + "\n".join(cards) + text[m.end(2):]
    f.write_text(text, encoding="utf-8")
    write_llms(text)
    for folder in ("video", "shorts"):  # pictures no longer used
        for p in (ROOT / "assets" / folder).glob("*.webp"):
            if f"assets/{folder}/{p.name}" not in text:
                p.unlink()
    (ROOT / ".github" / "last-checked.txt").write_text(datetime.date.today().isoformat() + "\n")
    print(f"{len(vids)} episodes and {len(shs)} Shorts read. Latest: {pick}. Shorts: {new}.")


main()
