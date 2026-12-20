"""The environment and the engine under it.

The env class is loaded on first use of its name, not when this package is imported. It
subclasses RLlib's `MultiAgentEnv`, so importing it loads Ray, and `envs.orderbook`,
`envs.account` and `envs.agent` need none of that. Importing any of them (or this
package) therefore no longer loads Ray; `gymnasium.make("continuousDoubleAuction-v0")`
and `from gym_continuousDoubleAuction.envs import continuousDoubleAuctionEnv` still do,
at the moment they ask for the class.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # for the type checker only; nothing is imported at runtime
    from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv as continuousDoubleAuctionEnv,
    )

__all__ = ["continuousDoubleAuctionEnv"]


def __getattr__(name: str) -> Any:
    """PEP 562: import the env module the first time its class is asked for."""
    if name == "continuousDoubleAuctionEnv":
        from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
            continuousDoubleAuctionEnv,
        )

        return continuousDoubleAuctionEnv
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
