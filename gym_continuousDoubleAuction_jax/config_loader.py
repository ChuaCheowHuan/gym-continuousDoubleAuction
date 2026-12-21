"""The same config files, read the same way as gym-CDA's (AGENTS.md rule 1).

This package keeps no copy of any value: it reads the root `config/*.json` through gym-CDA's
loader, so a default cannot drift between the two. A setting only this package needs is a key in
those files, like any other.
"""

from gym_continuousDoubleAuction.config_loader import (  # noqa: F401
    cli_default,
    config_dir,
    constant,
    constants,
    env_default,
    env_defaults,
    flat,
    group,
    load,
    reload,
)


def check_money_config() -> None:
    """Refuse a starting cash or a fee rate the money scale cannot hold (see envs/account/money.py)."""
    from .envs.account import money

    money.check_config(
        init_cash=env_default("init_cash"),
        maker_fee_bps=env_default("maker_fee_bps"),
        taker_fee_bps=env_default("taker_fee_bps"),
    )
