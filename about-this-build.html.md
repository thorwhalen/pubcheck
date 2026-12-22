# About this build

This documentation was built on **2026-12-22 02:21 UTC** from commit f5d27f7 on branch main, for **pubcheck 0.0.20** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.20) is ahead of the latest release on PyPI (0.0.19): these docs describe unreleased code.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | f5d27f7272057923ea3b033e6bfa2e38cd546803 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/pubcheck   |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/pubcheck                                                           |
| Run          | 50952830857                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | f2286a63191b89a6bc2f82516f988d0cfbc28a47 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.26  |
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

Latest release: 0.0.19, older than the documented version (0.0.20).

## Reproduce

```bash
git clone https://github.com/thorwhalen/pubcheck && cd pubcheck
git checkout f5d27f7272057923ea3b033e6bfa2e38cd546803
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
