# About this build

This documentation was built on **2026-12-16 17:18 UTC** from commit 285f4f6 on branch main, for **pubcheck 0.0.15** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 285f4f68a6ad997a065a057fd9a134b204efab40 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/pubcheck   |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/pubcheck                                                           |
| Run          | 49857116773                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 285f4f68a6ad997a065a057fd9a134b204efab40 (in the history of the built commit) |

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

Latest release: 0.0.15, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/thorwhalen/pubcheck && cd pubcheck
git checkout 285f4f68a6ad997a065a057fd9a134b204efab40
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
