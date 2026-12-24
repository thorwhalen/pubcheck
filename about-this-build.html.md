# About this build

This documentation was built on **2026-12-24 04:52 UTC** from commit df42d26 on branch main, for **pubcheck 0.0.24** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.24) is behind the latest release on PyPI (0.0.25): `pip install pubcheck` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | df42d262dda8669ef89717a39043fd79a77e01df |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/pubcheck   |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/pubcheck                                                           |
| Run          | 51512501743                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | df42d262dda8669ef89717a39043fd79a77e01df (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.32  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                             |
|---------------|-----------------------------|
| theme         | auto (Sphinx theme shibuya) |
| accent        | #87356b                     |
| api_generator | autosummary                 |
| ignore        | tests/, scrap/, examples/   |
| agent_outputs | true                        |
| aggregates    | md                          |
| ai_artifacts  | true                        |

## Package on PyPI

Latest release: 0.0.25, newer than the documented version (0.0.24).

## Reproduce

```bash
git clone https://github.com/thorwhalen/pubcheck && cd pubcheck
git checkout df42d262dda8669ef89717a39043fd79a77e01df
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
