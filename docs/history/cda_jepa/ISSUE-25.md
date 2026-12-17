# cda_jepa#25: The variance-hinge gradient test passes with the hinge detached

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T11:27:44Z
- Closed: 2026-11-08T11:54:17Z
- Labels: S3-moderate, test-gap, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/25

## Description

## What is wrong (reproduced)

`tests/test_encoder.py::TestJEPA::test_the_variance_hinge_actually_carries_a_gradient` runs the same batch twice, with `variance_coeff` 0 and 50, and requires the trunk's gradients to differ. To give both passes the same mask it calls `torch.manual_seed(0)`. But masks have come from the encoder's own generator (`TorchJEPAEncoder._mask_rng`) since gym-CDA #185, and `torch.manual_seed` does not reset that generator once it exists. The two passes draw **different** masks, so their gradients differ whether or not the hinge carries any gradient.

Reproduced on `main` (`0d1f990`, gym-CDA 2.3.0, torch 2.15, Ray 2.56.1): change `cda_jepa/encoder.py` to use `variance_penalty.detach()` in `aux_loss`, which is exactly the regression the test guards (gym-CDA's S2-9), and the test still **passes**.

## Fix

Reseed the encoder's own generator before each pass (`encoder._mask_generator = torch.Generator().manual_seed(0)`). With that change the test fails on the detached hinge and passes on the real code.
