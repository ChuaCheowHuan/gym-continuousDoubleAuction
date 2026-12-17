# cda_jepa#5: Top-level package `src` is shadowed by a user's own `src/`, breaking `import cda_jepa.encoder`

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:18Z
- Closed: 2026-11-09T04:21:57Z
- Labels: bug, S2-major, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/5

## Description

## What is wrong

I-JEPA's code is installed as a top-level **namespace** package named `src` (it has no `__init__.py`), and `cda_jepa/encoder.py` does `from src.masks.utils import apply_masks`. A regular package anywhere on `sys.path` beats a namespace package, and the working directory comes first on `sys.path`.

## Reproduced

With a normal (non-editable) install of cda_jepa and gym-CDA, run from a directory that contains `src/__init__.py`, which is the common "src layout":

```
$ python -c "import cda_jepa.encoder"
    from src.masks.utils import apply_masks
ModuleNotFoundError: No module named 'src.masks'
```

Without an `__init__.py`, the user's `src/` silently *merges* into the namespace (`src.__path__` lists both directories), so a local `src/masks/utils.py` would replace I-JEPA's.

gym-CDA imports this module on demand when a run selects `jepa`, so the failure surfaces far from its cause. Owning the name `src` in site-packages can also collide with other distributions that ship one.

## Suggested fix

Either vendor `apply_masks` (it is a `torch.gather` over index lists), or install the fork under a private name (for example `cda_jepa._ijepa`) behind a small import shim. Add a test that imports the encoder from a working directory containing `src/__init__.py`.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:21:56Z

Fixed in 4a14c46b3981ceefc9ba8210b945f2d4b2bb67ee. The encoder no longer imports I-JEPA's top-level src; the gather is inline and a shadowing-src/ import test was added.
