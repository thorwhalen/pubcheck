# About this build

This documentation was built on **2026-12-22 15:03 UTC** from commit 8efe0f2 on branch main, for **pubcheck 0.0.23** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 8efe0f23543d7ce8f39c4144d55c4e67f41876fa |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/pubcheck   |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/pubcheck                                                           |
| Run          | 51089813660                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 8efe0f23543d7ce8f39c4144d55c4e67f41876fa (in the history of the built commit) |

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

Latest release: 0.0.23, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/thorwhalen/pubcheck && cd pubcheck
git checkout 8efe0f23543d7ce8f39c4144d55c4e67f41876fa
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
