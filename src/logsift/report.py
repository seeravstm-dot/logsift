"""A single HTML file: no scripts from elsewhere, no fonts, no requests."""

from __future__ import annotations

import re
from collections.abc import Sequence
from html import escape

from logsift.analysis import ChangeRow, TemplateRow

_STYLE = """
:root{color-scheme:light dark;--bg:#fbfbfa;--fg:#1c1d20;--dim:#6d7078;--line:#e2e2df;--card:#fff;
--error:#c2332b;--warning:#a86a00;--info:#2d7a4a;--debug:#7a7d85;--none:#7a7d85;--mask:#2468b0}
@media(prefers-color-scheme:dark){:root{--bg:#141518;--fg:#e6e6e3;--dim:#9195a0;--line:#2b2d33;
--card:#1b1d21;--error:#ff7b72;--warning:#e3b341;--info:#6bc98b;--mask:#79b8ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.5 system-ui,sans-serif}main{max-width:1180px;margin:0 auto;padding:40px 20px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:17px;margin:36px 0 10px}p{color:var(--dim);margin:0}
input{width:100%;margin:22px 0 0;padding:10px 12px;border:1px solid var(--line);border-radius:8px;
background:var(--card);color:inherit;font:inherit}.wrap{overflow-x:auto}
table{width:100%;border-collapse:collapse}th{text-align:left;font-weight:500;color:var(--dim);
font-size:13px}th,td{padding:8px 12px 8px 0;border-bottom:1px solid var(--line);
vertical-align:top}td.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
code{font:13px/1.55 ui-monospace,Consolas,monospace;word-break:break-word}
code b{font-weight:400;color:var(--mask)}.l{font-size:13px;white-space:nowrap}
.error{color:var(--error)}.warning{color:var(--warning)}.info{color:var(--info)}
.debug,.none{color:var(--debug)}svg{display:block}svg rect{fill:currentColor}
details summary{cursor:pointer;list-style:none}details p{padding:6px 0 2px;font-size:13px;
word-break:break-word}
"""
_SCRIPT = """
const q=document.getElementById('q');q.addEventListener('input',()=>{const s=q.value.toLowerCase();
for(const r of document.querySelectorAll('tbody tr'))
r.hidden=!r.textContent.toLowerCase().includes(s)})
"""


def _code(template: str) -> str:
    return re.sub(r"(&lt;[a-z*]+&gt;)", r"<b>\1</b>", escape(template))


def _bars(values: Sequence[int]) -> str:
    peak = max(values, default=0)
    if not peak:
        return ""
    rects = "".join(
        f'<rect x="{i * 6}" y="{24 - h}" width="5" height="{h}"/>'
        for i, v in enumerate(values)
        if v and (h := max(1, round(v / peak * 24)))
    )
    return f'<svg width="{len(values) * 6}" height="24" aria-hidden="true">{rects}</svg>'


def _cell(template: str, example: str) -> str:
    return (
        f"<td><details><summary><code>{_code(template)}</code></summary>"
        f"<p>First seen as: <code>{escape(example)}</code></p></details></td>"
    )


def _changes(rows: Sequence[ChangeRow]) -> str:
    if not rows:
        return "<h2>Changes</h2><p>No new templates and no significant change in rate.</p>"
    body = "".join(
        f'<tr><td class="l">{row.change}</td><td class="n">{row.before:,}</td>'
        f'<td class="n">{row.after:,}</td>'
        f'<td class="n">{f"x{row.ratio:.1f}" if row.ratio is not None else "-"}</td>'
        f'<td class="l {row.level}">{row.level}</td>{_cell(row.template, row.example)}</tr>'
        for row in rows
    )
    return (
        "<h2>What changed</h2><div class=wrap><table><thead><tr><th>Change<th>Before<th>After"
        f"<th>Rate<th>Level<th>Template</thead><tbody>{body}</tbody></table></div>"
    )


def html_report(
    title: str, total: int, rows: Sequence[TemplateRow], changes: Sequence[ChangeRow] | None = None
) -> str:
    body = "".join(
        f'<tr><td class="n">{row.count:,}</td><td class="n">{row.share:.1%}</td>'
        f'<td class="l {row.level}">{row.level}</td>'
        f'<td class="{row.level}">{_bars(row.timeline)}</td>{_cell(row.template, row.example)}</tr>'
        for row in rows
    )
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(title)}</title><style>{_STYLE}</style><main><h1>{escape(title)}</h1>"
        f"<p>{total:,} lines in {len(rows):,} templates</p>"
        '<input id="q" type="search" placeholder="Filter templates" aria-label="Filter templates">'
        f"{_changes(changes) if changes is not None else ''}"
        "<h2>All templates</h2><div class=wrap><table><thead><tr><th>Count<th>Share<th>Level"
        f"<th>Over time<th>Template</thead><tbody>{body}</tbody></table></div></main>"
        f"<script>{_SCRIPT}</script></html>\n"
    )
