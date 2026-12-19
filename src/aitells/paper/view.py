"""Render a paper report as one self-contained HTML document (SPEC section 11).

Everything is rendered here, on the Python side, and every piece of text that
comes from the paper goes through ``html.escape``. The script at the end is a
constant: it only filters and navigates what is already on the page.
"""

from __future__ import annotations

from collections import Counter
from html import escape
from itertools import groupby, pairwise
from typing import Any

from aitells.languages import describe
from aitells.measures import get_measure
from aitells.model import Group, Scope, Strength
from aitells.paper.report import MARKDOWN_SKIPPED, PaperReport, reader_line, section_label
from aitells.registry import get_signal
from aitells.report import DISCLAIMER, describe_threshold, format_value, judge_line, shorten

LIST_EXCERPT_WIDTH = 160
_OPEN_EXCLUDED_MAX_CHARS = 200

_STRENGTH_RANK = {strength.value: rank for rank, strength in enumerate(Strength)}
_FORMAT_LABELS = {
    "text": "Plain text",
    "markdown": "Markdown",
    "docx": "Word document",
    "pdf": "PDF",
}

Numbered = tuple[int, dict[str, Any]]


def render_html(paper_report: PaperReport) -> str:
    data = paper_report.to_dict()
    numbered: list[Numbered] = list(enumerate(data["findings"], start=1))
    in_text = [(n, f) for n, f in numbered if f["scope"] == Scope.SPAN.value]
    whole = [(n, f) for n, f in numbered if f["scope"] != Scope.SPAN.value]
    title = escape(data["source"]["name"])
    return "".join(
        [
            '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n',
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n',
            f"<title>{title} · aitells report</title>\n",
            f"<style>{_CSS}</style>\n</head>\n<body>\n",
            _header(data),
            '<div class="layout">\n',
            _paper(data, in_text, paper_report.paper.text),
            _panel(data, in_text, whole, paper_report),
            "</div>\n",
            f"<script>{_JS}</script>\n</body>\n</html>\n",
        ]
    )


# --- header -----------------------------------------------------------------


def _header(data: dict[str, Any]) -> str:
    source = data["source"]
    meta = _FORMAT_LABELS.get(source["format"], source["format"])
    if source["pages"]:
        meta += f" · {_count(source['pages'], 'page')}"
    reader = (
        f'<p class="meta">{escape(reader_line(data["reader"]))}</p>\n' if data["reader"] else ""
    )
    warn = ' class="meta warn"' if data["language"]["matches"] is False else ' class="meta"'
    reader = f"<p{warn}>{escape(describe(data['language']))}</p>\n" + reader
    return (
        '<header class="top">\n'
        '<p class="kicker">aitells report</p>\n'
        f"<h1>{escape(source['name'])}</h1>\n"
        f'<p class="meta">{escape(meta)}</p>\n'
        f"{reader}"
        f'<p class="disclaimer">{escape(DISCLAIMER)}</p>\n'
        "</header>\n"
    )


# --- the paper --------------------------------------------------------------


def _paper(data: dict[str, Any], in_text: list[Numbered], text: str) -> str:
    out = ['<main class="paper" aria-label="Paper text">\n']
    if not data["blocks"]:
        out.append('<p class="empty">No text was found in this file.</p>\n')
    seen_sections: set[int] = set()
    last_page: int | None = None

    def page_marker(block: dict[str, Any]) -> str:
        nonlocal last_page
        page = block["page"]
        if not page or page == last_page:
            return ""
        last_page = page
        return f'<p class="page">Page {page}</p>\n'

    # Consecutive excluded blocks with the same reason are shown as one group.
    for (kind, reason), run in groupby(data["blocks"], key=lambda b: (b["kind"], b["reason"])):
        blocks = list(run)
        if kind == "excluded":
            out.append(page_marker(blocks[0]))
            out.append(_section_anchor(blocks[0], seen_sections))
            out.append(_excluded(blocks, reason))
            last_page = blocks[-1]["page"] or last_page
            continue
        for block in blocks:
            out.append(page_marker(block))
            if kind == "heading":
                seen_sections.add(block["section"])
                tag = f"h{min(block['level'] + 1, 6)}"
                out.append(
                    f'<{tag} class="ph" id="s-{block["section"]}">{escape(block["text"])}</{tag}>\n'
                )
            else:
                out.append(_section_anchor(block, seen_sections))
                marked = _mark_paragraph(block, in_text, text)
                out.append(f'<p class="para" id="b-{block["index"]}">{marked}</p>\n')
    out.append("</main>\n")
    return "".join(out)


def _section_anchor(block: dict[str, Any], seen: set[int]) -> str:
    """A link target for a section that has no heading (front matter)."""
    if block["section"] in seen:
        return ""
    seen.add(block["section"])
    return f'<span class="anchor" id="s-{block["section"]}"></span>'


def _excluded(blocks: list[dict[str, Any]], reason: str) -> str:
    label = f"Not analysed: {reason}"
    if len(blocks) > 1:
        label += f" ({len(blocks)} blocks)"
    short = len(blocks) == 1 and len(blocks[0]["text"]) <= _OPEN_EXCLUDED_MAX_CHARS
    inner = "".join(
        f'<div class="ex-text" id="b-{block["index"]}">{escape(block["text"])}</div>'
        for block in blocks
    )
    return (
        f'<details class="excluded"{" open" if short else ""}>'
        f"<summary>{escape(label)}</summary>{inner}</details>\n"
    )


def _mark_paragraph(block: dict[str, Any], in_text: list[Numbered], text: str) -> str:
    """The paragraph's text with every finding that touches it marked.

    The paragraph is cut at every finding boundary; each piece is wrapped in
    one ``<mark>`` naming all the findings that cover it, so overlapping
    findings need no nested markup.
    """
    begin, end = block["start"], block["end"]
    touching = [(n, f) for n, f in in_text if f["start"] < end and f["end"] > begin]
    cuts = {begin, end}
    for _, finding in touching:
        cuts.add(max(finding["start"], begin))
        cuts.add(min(finding["end"], end))
    parts = []
    for left, right in pairwise(sorted(cuts)):
        piece = escape(text[left:right])
        active = [(n, f) for n, f in touching if f["start"] <= left and f["end"] >= right]
        if not active:
            parts.append(piece)
            continue
        _, lead = max(active, key=lambda nf: (_STRENGTH_RANK[nf[1]["strength"]], -nf[0]))
        numbers = " ".join(str(n) for n, _ in active)
        tooltip = "\n".join(
            f"{n} · {f['signal_id']} {f['name']} ({f['group']}, {f['strength']})" for n, f in active
        )
        anchors = "".join(
            f'<span class="anchor" id="m-{n}"></span>' for n, f in active if f["start"] == left
        )
        parts.append(
            f'<mark class="hl" data-findings="{numbers}" data-g="{lead["group"]}" '
            f'data-s="{lead["strength"]}" title="{escape(tooltip)}">{anchors}{piece}</mark>'
        )
        parts.extend(
            f'<a class="ref" href="#p-{n}" aria-label="Finding {n}: {escape(f["name"])}">{n}</a>'
            for n, f in active
            if f["end"] == right
        )
    return "".join(parts)


# --- the side panel ---------------------------------------------------------


def _panel(
    data: dict[str, Any], in_text: list[Numbered], whole: list[Numbered], report: PaperReport
) -> str:
    out = ['<aside class="panel" aria-label="Findings">\n', _tiles(data)]
    if data["findings"]:
        out.append(_filters(data))
    out.append(_measurements(data, whole))
    out.append(_by_section(data))
    out.append(_signals(data, report))
    if whole:
        out.append(_points("Whole document", whole, data, link=False))
    if in_text:
        out.append(_points("In the text", in_text, data, link=True))
    out.append("</aside>\n")
    return "".join(out)


def _tiles(data: dict[str, Any]) -> str:
    summary = data["summary"]
    skipped = sum(1 for block in data["blocks"] if block["kind"] == "excluded")
    tiles = [
        (f"{data['stats']['words']:,}", "words analysed"),
        (f"{summary['total']:,}", "finding" if summary["total"] == 1 else "findings"),
        (f"{summary['per_1000_words']:.2f}", "findings per 1000 words"),
        (f"{skipped:,}", "block not analysed" if skipped == 1 else "blocks not analysed"),
    ]
    cells = "".join(
        f'<div class="tile"><span class="tile-n">{number}</span>'
        f'<span class="tile-l">{label}</span></div>'
        for number, label in tiles
    )
    return f'<section class="tiles" aria-label="Summary">{cells}</section>\n'


def _filters(data: dict[str, Any]) -> str:
    groups = Counter(f["group"] for f in data["findings"])
    strengths = Counter(f["strength"] for f in data["findings"])
    group_boxes = "".join(
        f'<label><input type="checkbox" class="flt" data-kind="g" value="{group.value}" checked>'
        f'<span class="sw" data-g="{group.value}"></span>{group.value}'
        f'<span class="cnt">{groups[group.value]}</span></label>'
        for group in Group
        if groups[group.value]
    )
    strength_boxes = "".join(
        f'<label><input type="checkbox" class="flt" data-kind="s" value="{strength.value}" checked>'
        f'<span class="ul" data-s="{strength.value}">Aa</span>{strength.value}'
        f'<span class="cnt">{strengths[strength.value]}</span></label>'
        for strength in Strength
        if strengths[strength.value]
    )
    return (
        '<section class="card" aria-label="Legend">\n<h2>Legend</h2>\n'
        f'<fieldset class="legend"><legend>Signal group</legend>{group_boxes}</fieldset>\n'
        f'<fieldset class="legend"><legend>Strength</legend>{strength_boxes}</fieldset>\n'
        '<p class="showing" aria-live="polite"></p>\n</section>\n'
    )


def _measurements(data: dict[str, Any], whole: list[Numbered]) -> str:
    finding_number = {finding["signal_id"]: number for number, finding in whole}
    rows = []
    for item in data["measurements"]:
        measure = get_measure(item["id"])
        if item["value"] is None:
            value = "\u2013"
            status = escape(f"Not measured: needs {measure.needs}.")
        elif not item["signal_id"]:
            value = format_value(item)
            status = "No threshold yet."
        else:
            value = format_value(item)
            status = escape(f"{item['signal_id']} flags {describe_threshold(item)}") + " \u00b7 "
            if item["flagged"]:
                number = finding_number[item["signal_id"]]
                status += f'<a class="mflag" href="#p-{number}">Flagged, finding {number}</a>'
            else:
                status += "not flagged"
        rows.append(
            f'<div class="m"><dt>{escape(item["name"])}</dt>'
            f'<dd class="mv">{escape(value)}</dd>'
            f'<dd class="mr">{escape(measure.reading)}</dd>'
            f'<dd class="ms">{status}</dd></div>'
        )
    model = data["model"]
    scored = f'<p class="notrun">Language model: {escape(model)}</p>\n' if model else ""
    if data["judge"]:
        scored += f'<p class="notrun">{escape(judge_line(data["judge"]))}</p>\n'
    return (
        '<section class="card">\n<h2>Measurements</h2>\n'
        f'<dl class="meas">{"".join(rows)}</dl>\n{scored}</section>\n'
    )


def _by_section(data: dict[str, Any]) -> str:
    sections = data["sections"]
    if not sections:
        return ""
    top = max(section["per_1000_words"] for section in sections)
    rows = []
    for section in sections:
        value = section["per_1000_words"]
        bar = (
            f'<span class="bar" style="width:{value / top * 100:.1f}%"></span>'
            if top and value
            else ""
        )
        rows.append(
            f'<tr><td><a href="#s-{section["index"]}">'
            f"{escape(section_label(section['title']))}</a></td>"
            f'<td class="n">{section["words"]:,}</td><td class="n">{section["findings"]:,}</td>'
            f'<td class="n">{value:.2f}<span class="track">{bar}</span></td></tr>'
        )
    return (
        '<section class="card">\n<h2>By section</h2>\n<table class="sec">'
        '<thead><tr><th scope="col">Section</th><th scope="col" class="n">Words</th>'
        '<th scope="col" class="n">Findings</th><th scope="col" class="n">Per 1000 words</th>'
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table>\n</section>\n"
    )


def _signals(data: dict[str, Any], report: PaperReport) -> str:
    out = ['<section class="card">\n<h2>Signals found</h2>\n']
    counts = data["summary"]["by_signal"]
    if not counts:
        out.append('<p class="none">None of the signals that were run found anything.</p>\n')
    for signal_id, count in counts.items():
        signal = get_signal(signal_id)
        out.append(
            f'<details class="sig" data-g="{signal.group.value}"><summary>'
            f'<span class="sig-name"><span class="sw"></span>'
            f'<span class="sid">{signal.id}</span> {escape(signal.name)} '
            f'<span class="chip">{signal.group.value} · {signal.strength.value}</span></span>'
            f'<span class="cnt">{count}</span></summary>'
            f"<p>{escape(signal.description)}</p>"
            f"<p><strong>False positives.</strong> {escape(signal.caveat)}</p></details>\n"
        )
    not_run = report.signals_not_run
    if not_run:
        names = []
        for signal_id in not_run:
            name = f"{signal_id} {get_signal(signal_id).name}"
            models = get_signal(signal_id).models
            if report.paper.format == "markdown" and signal_id in MARKDOWN_SKIPPED:
                name += " (the input is Markdown)"
            elif models:
                name += f" (needs the language model {' or '.join(models)})"
            elif get_signal(signal_id).judges:
                name += f" (needs the judge {' or '.join(get_signal(signal_id).judges)})"
            names.append(escape(name))
        out.append(f'<p class="notrun">Not run: {", ".join(names)}</p>\n')
    out.append("</section>\n")
    return "".join(out)


def _points(heading: str, items: list[Numbered], data: dict[str, Any], *, link: bool) -> str:
    out = [f'<section class="card points-card">\n<h2>{heading}</h2>\n<ol class="points">\n']
    for number, finding in items:
        label = (
            f'<span class="num">{number}</span><span class="sw"></span>'
            f'<span class="sid">{finding["signal_id"]}</span> {escape(finding["name"])}'
        )
        head = (
            f'<a class="pl" href="#m-{number}">{label}</a>'
            if link
            else f'<span class="pl">{label}</span>'
        )
        out.append(
            f'<li class="point" id="p-{number}" data-g="{finding["group"]}" '
            f'data-s="{finding["strength"]}">{head}'
            f'<span class="chip">{finding["group"]} · {finding["strength"]}</span>'
        )
        if finding["excerpt"]:
            excerpt = shorten(finding["excerpt"], LIST_EXCERPT_WIDTH)
            out.append(f'<q class="ex">{escape(excerpt)}</q>')
        out.append(f'<p class="msg">{escape(finding["message"])}</p>')
        if link:
            where = section_label(data["sections"][finding["section"]]["title"])
            if finding["page"]:
                where += f" · p. {finding['page']}"
            out.append(f'<p class="where">{escape(where)}</p>')
        out.append("</li>\n")
    out.append("</ol>\n</section>\n")
    return "".join(out)


def _count(number: int, noun: str) -> str:
    return f"{number:,} {noun}" if number == 1 else f"{number:,} {noun}s"


# --- constant style and script ----------------------------------------------

_CSS = """
:root{color-scheme:light dark;--bg:#ffffff;--panel:#f6f6f4;--text:#191919;--muted:#666666;
--line:#e2e2de;--g-lexical:#257de0;--g-structural:#f47230;--g-statistical:#00b894;
--g-formatting:#f2a600;--g-content:#ee7fac;--bar:#257de0;
--ui:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
@media (prefers-color-scheme:dark){:root{--bg:#191919;--panel:#222222;--text:#efefef;
--muted:#9c9c9c;--line:#383838;--g-lexical:#338ced;--g-structural:#e76624;
--g-statistical:#00a888;--g-formatting:#d28e05;--g-content:#e24d8b;--bar:#338ced}}
*{box-sizing:border-box}
html{scroll-behavior:smooth;scroll-padding-top:16px}
@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 var(--ui)}
[hidden]{display:none!important}
a{color:inherit}
[data-g="lexical"]{--c:var(--g-lexical)}
[data-g="structural"]{--c:var(--g-structural)}
[data-g="statistical"]{--c:var(--g-statistical)}
[data-g="formatting"]{--c:var(--g-formatting)}
[data-g="content"]{--c:var(--g-content)}
.top{max-width:1240px;margin:0 auto;padding:32px 24px 16px}
.kicker{margin:0;color:var(--muted);font-size:12px;letter-spacing:.06em;text-transform:uppercase}
h1{margin:4px 0 4px;font-size:26px;font-weight:600;line-height:1.2;overflow-wrap:anywhere}
.meta{margin:0;color:var(--muted)}
.meta.warn{color:var(--text);font-weight:600}
.disclaimer{margin:14px 0 0;padding:10px 14px;max-width:74ch;border:1px solid var(--line);
border-radius:8px;background:var(--panel)}
.layout{display:grid;grid-template-columns:minmax(0,1fr) 400px;gap:40px;align-items:start;
max-width:1240px;margin:0 auto;padding:12px 24px 72px}
.paper{min-width:0;max-width:74ch;
font:17px/1.7 "Iowan Old Style","Palatino Linotype",Palatino,Georgia,serif}
.ph{margin:1.7em 0 .5em;font-family:var(--ui);font-weight:600;line-height:1.3;
overflow-wrap:anywhere}
h2.ph{font-size:22px}h3.ph{font-size:19px}h4.ph,h5.ph,h6.ph{font-size:17px}
.paper>.ph:first-child{margin-top:.3em}
.para{margin:0 0 1.05em;white-space:pre-wrap;overflow-wrap:anywhere}
.page{display:flex;align-items:center;gap:10px;margin:1.6em 0 1em;color:var(--muted);
font:12px/1 var(--ui);letter-spacing:.04em;text-transform:uppercase}
.page::after{content:"";flex:1;border-top:1px solid var(--line)}
.empty{color:var(--muted);font-family:var(--ui)}
.excluded{margin:0 0 1.05em;padding:6px 0 6px 14px;border-left:3px solid var(--line);
color:var(--muted);font:14px/1.5 var(--ui)}
.excluded summary{cursor:pointer}
.ex-text{margin:8px 0 0;white-space:pre-wrap;overflow-wrap:anywhere}
mark.hl{color:inherit;cursor:pointer;padding:1px 0;border-bottom:2px solid var(--c);
border-radius:2px 2px 0 0;background:color-mix(in srgb,var(--c) 18%,transparent)}
mark.hl[data-s="weak"]{border-bottom-style:dotted}
mark.hl[data-s="strong"]{border-bottom-width:3px;
background:color-mix(in srgb,var(--c) 32%,transparent)}
mark.hl.off{cursor:auto;border-bottom-color:transparent;background:none}
mark.hl.sel,mark.hl:has(.anchor:target){outline:2px solid var(--text);outline-offset:2px}
.ref{margin:0 2px 0 1px;color:var(--muted);font:600 11px/1 var(--ui);vertical-align:super;
text-decoration:none}
.ref:hover,.ref:focus-visible{color:var(--text);text-decoration:underline}
.panel{position:sticky;top:16px;display:grid;gap:14px;max-height:calc(100vh - 32px);
overflow:auto;padding:0 4px 4px 0;font-size:14px}
.tiles{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.tile,.card{border:1px solid var(--line);border-radius:10px;background:var(--panel)}
.tile{padding:12px 14px}
.tile-n{display:block;font-size:24px;font-weight:600;line-height:1.15;
font-variant-numeric:tabular-nums}
.tile-l{color:var(--muted);font-size:13px}
.card{padding:14px 16px}
.card h2{margin:0 0 10px;color:var(--muted);font-size:12px;font-weight:600;
letter-spacing:.06em;text-transform:uppercase}
.legend{display:flex;flex-wrap:wrap;gap:6px 16px;margin:0 0 10px;padding:0;border:0}
.legend legend{padding:0;margin-bottom:4px;color:var(--muted);font-size:13px}
.legend label{display:inline-flex;align-items:center;gap:6px}
.flt{display:none;margin:0}
.js .flt{display:inline-block}
.js .legend label{cursor:pointer}
.sw{display:inline-block;flex:none;width:10px;height:10px;border-radius:2px;background:var(--c)}
.ul{border-bottom:2px solid var(--muted);line-height:1.1}
.ul[data-s="weak"]{border-bottom-style:dotted}
.ul[data-s="strong"]{border-bottom-width:3px}
.cnt{color:var(--muted);font-variant-numeric:tabular-nums}
.showing{margin:0;color:var(--muted);font-size:13px}
.showing:empty{display:none}
.sec{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
.sec th{padding:0 0 6px;color:var(--muted);font-size:12px;font-weight:500;text-align:left;
vertical-align:bottom}
.sec td{padding:6px 0;border-top:1px solid var(--line);vertical-align:top}
.sec .n{padding-left:10px;text-align:right;white-space:nowrap}
.sec th.n{white-space:normal}
.sec td:first-child{overflow-wrap:anywhere}
.track{display:block;height:6px;margin-top:4px}
.bar{display:block;height:6px;min-width:3px;border-radius:0 4px 4px 0;background:var(--bar)}
.sig{padding:8px 0;border-top:1px solid var(--line)}
.sig:first-of-type{border-top:0;padding-top:0}
.sig summary{display:flex;align-items:baseline;gap:8px;cursor:pointer;list-style:none}
.sig summary::-webkit-details-marker{display:none}
.sig summary::before{content:"+";flex:none;width:10px;color:var(--muted);font-weight:600}
.sig[open] summary::before{content:"\\2212"}
.sig-name{flex:1;min-width:0}
.sig-name .sw{margin-right:6px}
.sig summary .cnt{flex:none;color:var(--text);font-weight:600}
.sig p{margin:8px 0 0;color:var(--muted);font-size:13px}
.sid{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:13px}
.chip{color:var(--muted);font-size:12px;font-weight:400}
.none,.notrun{margin:0;color:var(--muted);font-size:13px}
.meas{margin:0}
.m{display:grid;grid-template-columns:1fr auto;gap:2px 12px;padding:8px 0;
border-top:1px solid var(--line)}
.m:first-child{padding-top:0;border-top:0}
.m:last-child{padding-bottom:0}
.m dt{font-weight:600}
.m dd{margin:0}
.mv{font-weight:600;font-variant-numeric:tabular-nums;text-align:right;white-space:nowrap}
.mr,.ms{grid-column:1/-1;color:var(--muted);font-size:13px}
.mflag{color:var(--text);font-weight:600}
.notrun{margin-top:10px}
.points{display:grid;gap:8px;margin:0;padding:0;list-style:none}
.point{padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:var(--bg)}
.point.sel,.point:target{outline:2px solid var(--text);outline-offset:1px}
.pl{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 6px;font-weight:600;
text-decoration:none}
a.pl:hover,a.pl:focus-visible{text-decoration:underline}
.num{min-width:20px;font-variant-numeric:tabular-nums}
.ex{display:block;margin:6px 0 4px;overflow-wrap:anywhere;
font:15px/1.5 "Iowan Old Style","Palatino Linotype",Palatino,Georgia,serif}
.msg,.where{margin:0;color:var(--muted);font-size:13px}
.where{margin-top:2px}
@media (max-width:960px){.layout{grid-template-columns:minmax(0,1fr);gap:16px}
.panel{display:contents}.paper{order:1;margin-top:8px}.points-card{order:2}}
@media print{.panel{position:static;max-height:none;overflow:visible}.flt{display:none!important}}
"""

_JS = """
(function () {
  document.documentElement.classList.add("js");
  var rank = { weak: 0, moderate: 1, strong: 2 };
  var points = {};
  document.querySelectorAll(".point").forEach(function (item) {
    points[item.id.slice(2)] = item;
  });
  var marks = document.querySelectorAll("mark.hl");
  var refs = document.querySelectorAll("a.ref");
  var filters = document.querySelectorAll("input.flt");
  var showing = document.querySelector(".showing");

  function firstShown(mark) {
    var best = null;
    mark.dataset.findings.split(" ").forEach(function (number) {
      var item = points[number];
      if (item && !item.hidden && (!best || rank[item.dataset.s] > rank[best.dataset.s])) {
        best = item;
      }
    });
    return best;
  }

  function apply() {
    var off = { g: {}, s: {} };
    filters.forEach(function (box) {
      if (!box.checked) { off[box.dataset.kind][box.value] = true; }
    });
    var total = 0;
    var shown = 0;
    Object.keys(points).forEach(function (number) {
      var item = points[number];
      item.hidden = Boolean(off.g[item.dataset.g] || off.s[item.dataset.s]);
      total += 1;
      if (!item.hidden) { shown += 1; }
    });
    marks.forEach(function (mark) {
      var best = firstShown(mark);
      mark.classList.toggle("off", !best);
      if (best) {
        mark.dataset.g = best.dataset.g;
        mark.dataset.s = best.dataset.s;
      }
    });
    refs.forEach(function (ref) {
      var item = points[ref.getAttribute("href").slice(3)];
      ref.hidden = Boolean(item && item.hidden);
    });
    if (showing) {
      showing.textContent =
        shown === total ? "" : "Showing " + shown + " of " + total + " findings";
    }
  }

  filters.forEach(function (box) { box.addEventListener("change", apply); });
  var calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function select(number, showEntry) {
    document.querySelectorAll(".sel").forEach(function (element) {
      element.classList.remove("sel");
    });
    var item = points[number];
    var own = [];
    marks.forEach(function (mark) {
      if (mark.dataset.findings.split(" ").indexOf(number) !== -1) { own.push(mark); }
    });
    if (item) { item.classList.add("sel"); }
    own.forEach(function (mark) { mark.classList.add("sel"); });
    var target = showEntry ? item : own[0];
    if (target) {
      target.scrollIntoView({
        block: showEntry ? "nearest" : "center",
        behavior: calm ? "auto" : "smooth"
      });
    }
  }

  document.addEventListener("click", function (event) {
    var hit = event.target.closest ? event.target.closest("mark.hl, a.ref, a.pl, a.mflag") : null;
    if (!hit) { return; }
    if (hit.tagName === "MARK") {
      var best = firstShown(hit);
      if (best) { select(best.id.slice(2), true); }
      return;
    }
    event.preventDefault();
    select(hit.getAttribute("href").slice(3), !hit.classList.contains("pl"));
  });
})();
"""
