# logsift

**Collapse a million log lines into a few dozen templates, and see what a deploy added to them.**

[![CI](https://github.com/seeravstm-dot/logsift/actions/workflows/ci.yml/badge.svg)](https://github.com/seeravstm-dot/logsift/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab)](pyproject.toml)
[![Ruff](https://img.shields.io/badge/lint-ruff-d7ff64)](https://github.com/astral-sh/ruff)
[![Typed: mypy strict](https://img.shields.io/badge/typed-mypy%20strict-2a6db2)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

![Two new errors, a cache miss rate up almost six times, and an exporter that went silent](docs/demo.svg)

## Why this exists

After a deploy the question is never "show me the errors". There were errors
yesterday too. The question is what is in this log that was not in the last one,
and `grep` cannot answer it, because grep needs to know the words first.

logsift learns the sentences a program prints by looking at its output. Values
become placeholders, repeated sentences become one row with a count, and two logs
can then be subtracted from each other:

- **new**: a sentence nobody has printed before
- **more / less**: the same sentence at a different rate, tested against chance
- **gone**: something that used to happen and stopped, which no alert will tell you

It needs no format configuration, no index and no server.

## Quick start

```bash
uv tool install git+https://github.com/seeravstm-dot/logsift   # or: pip install git+https://...
logsift demo                                                   # a generated bad deploy
logsift diff yesterday.log today.log                           # your own
```

## Demo

`logsift demo` generates the log of a small shop before and after a deploy, 100 000
lines each, and compares them. The picture above is its real output. Four things
were broken on purpose, and those four are the whole report.

`logsift browse app.log` opens the same templates full screen. `/` filters, `e`
keeps errors, `s` puts the rare lines first, which is usually where the story is:

![Full-screen browser with a table of templates and the first line seen for the selected one](docs/browse.svg)

## Commands

| Command | What it does |
|---|---|
| `logsift scan FILE...` | Templates with counts, level and a timeline |
| `logsift diff BEFORE AFTER` | What changed. Either side may be a saved baseline |
| `logsift learn FILE... -o base.json` | Save the templates of a healthy log |
| `logsift tail FILE... [--baseline base.json]` | Follow files, print a line only if its template is unknown |
| `logsift browse FILE...` | Full-screen browser |

`scan` and `diff` take `--json` and `--html report.html`; the report is one file
that makes no network requests. `.gz` files are read directly and `-` is stdin:

```bash
kubectl logs deploy/api --since=1h | logsift scan -
logsift diff base.json release.log --fail-on-new    # exit 1 on a new error or warning
```

Exit codes: `0` fine, `1` a `--fail-on-new` check failed, `2` bad input.

## How it works

```mermaid
flowchart LR
    F[files, .gz, stdin] --> E["events.py<br/>time, level, folded stack traces"]
    E --> M["masking.py<br/>41ms to &lt;num&gt;ms"]
    M --> D["drain.py<br/>tree of templates"]
    D --> A["analysis.py<br/>counts, G-test"]
    B[(baseline.json)] <--> A
    A --> T[table / JSON]
    A --> H[HTML report]
    A --> U[Textual browser]
    D --> W["tail.py<br/>unknown template?"]
```

- **`drain.py`** implements the [Drain](https://jiemingzhu.github.io/pub/pjhe_icws2017.pdf)
  algorithm. A line is routed by its length and first words and is compared only with
  the templates in that leaf, so cost does not grow with the number of templates.
- **`events.py`** folds a stack trace into the line that caused it and appends the
  exception class. "Unhandled exception" becomes one row per kind of failure.
- **`analysis.py`** reports a rate only if it moved at least two times *and* a G-test,
  corrected for the number of templates, rules out chance. Twice the traffic is not
  a change. The tests compare eight pairs of healthy logs and expect silence.

## How accurate is it

`benchmarks/loghub.py` measures grouping accuracy on [Loghub-2k](https://github.com/logpai/loghub):
2 000 hand-labelled lines from each of 16 real systems. A line counts only if its group
is exactly the labelled group. All systems use the same default settings.

| Apache | HDFS | HealthApp | BGL | Zookeeper | Hadoop | Thunderbird | Spark |
|---|---|---|---|---|---|---|---|
| 1.00 | 1.00 | 0.98 | 0.97 | 0.97 | 0.96 | 0.95 | 0.92 |

| Android | HPC | OpenStack | OpenSSH | Mac | Linux | Windows | Proxifier | **mean** |
|---|---|---|---|---|---|---|---|---|
| 0.92 | 0.90 | 0.81 | 0.79 | 0.74 | 0.69 | 0.57 | 0.03 | **0.825** |

Proxifier is a real failure: its messages change length with their values, and Drain
groups by length. Speed is about 60 000 lines per second on one desktop core.

## Limits

- A value among the first two words (`user alice logged in`) splits a template.
  `LOGSIFT_DEPTH=1` helps for such logs.
- Syslog lines carry no year, so the current one is assumed.
- Templates live in memory, lines do not. The size of the log does not matter, the
  variety of it does.

## Configuration

Settings come from `LOGSIFT_*` variables or a `.env` file. [`.env.example`](.env.example)
lists all of them with their defaults.

## Development

```bash
uv sync
uv run ruff check . && uv run mypy && uv run pytest -n auto
docker build -t logsift . && docker run --rm -v "$PWD:/data" logsift scan app.log
```

## Roadmap

- [x] Template mining, comparison, baselines
- [x] HTML report, full-screen browser, following files
- [x] Accuracy measured on labelled real logs
- [ ] Journald and Loki as sources
- [ ] Merge templates that differ only in length

## License

[MIT](LICENSE)
