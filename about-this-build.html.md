# About this build

This documentation was built on **2026-12-26 11:16 UTC** from commit 748fd6c on branch main, for **pubcheck 0.0.29** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 748fd6c53361feab47b6a76d852c9a5b14fa4df3 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/pubcheck   |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/pubcheck                                                           |
| Run          | 51939683386                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 748fd6c53361feab47b6a76d852c9a5b14fa4df3 (in the history of the built commit) |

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

Latest release: 0.0.29, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/thorwhalen/pubcheck && cd pubcheck
git checkout 748fd6c53361feab47b6a76d852c9a5b14fa4df3
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
