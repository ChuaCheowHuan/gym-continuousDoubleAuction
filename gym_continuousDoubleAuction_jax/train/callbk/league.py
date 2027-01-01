"""The league: champions, the matchmaking pool, and the champion check: the counterpart of gym-CDA's
`train/callbk/league.py`.

`League` owns the state that indexes the champion modules (the history, the monotonic id counter,
the pool) and the decisions about it: whether an iteration's returns promote a candidate, taking
and evicting snapshots, reconciling with a saved sidecar, and the draw of opponents. It is plain
Python and runs on the host between iterations; what it changes in the rollout is arrays
(`pool_arrays`), so a promotion never recompiles anything.

Where gym-CDA's league adds and removes RLlib modules on an `Algorithm`, this one asks a `store`
(`ChampionStore`) to hold a copy of a trainable module's parameters in a fixed slot, and to let the
slot go.
"""

import math
from typing import NamedTuple

import jax
import jax.numpy as jnp
import numpy as np

from ... import config_loader
from ..policy.policy_handler import CHAMPION_PREFIX, POLICY_PREFIX, policy_id
from ..returns import usable_return
from ..rollout import RANDOM, Seating
from . import league_stats

import logging

logger = logging.getLogger(__name__)

#: The metric the promotion guard reads the candidate's trades from (gym-CDA's name for it).
MODULE_TRADES_METRIC = "module_trades_per_episode"
#: The modules the promotion threshold can be computed over.
PROMOTION_REFERENCES = ("pooled", "excluding_baselines")


class Assessment(NamedTuple):
    """What one iteration's league check found, for the caller to publish."""

    state: dict  # `result["league"]`
    mean: float  # the league mean return
    std: float  # ... and its standard deviation
    promoted: int  # champions added this iteration
    idle: int  # modules that played no episodes


class ChampionStore:
    """Frozen copies of trainable modules, in `max_champions + 1` fixed slots.

    The rollout plays the trainable modules' parameters followed by these slots, so the stack's
    shape never changes. A free slot is never drawn (its probability is 0). The one slot beyond
    `max_champions` is what a full league adds its next champion into, before it removes the
    oldest. A removed champion's weights stay in its slot until the slot is used again, so the
    games already under way against it are played to their end against it, provided promotions are
    at least one episode length apart (issue #616).
    """

    def __init__(self, template, max_champions):
        self.slots = [None] * (int(max_champions) + 1)  # champion id per slot
        self.params = [jax.tree_util.tree_map(jnp.zeros_like, template) for _ in self.slots]

    def add(self, champion_id, params):
        """Put a copy of `params` in a free slot. Raises if there is none."""
        if champion_id in self.slots:
            raise ValueError(f"{champion_id} is already held")
        try:
            slot = self.slots.index(None)
        except ValueError:
            raise RuntimeError("no free champion slot") from None
        self.params[slot] = jax.tree_util.tree_map(jnp.asarray, params)
        self.slots[slot] = champion_id  # last: a failed copy leaves the slot free
        return slot

    def remove(self, champion_id):
        """Free the champion's slot. Its weights stay there until `add` takes the slot."""
        self.slots[self.slots.index(champion_id)] = None

    def slot_of(self, champion_id):
        return self.slots.index(champion_id)

    def stack(self):
        """The frozen modules as one stack (leading axis: slot)."""
        return jax.tree_util.tree_map(lambda *x: jnp.stack(x), *self.params)


class League:
    def __init__(
        self,
        num_trainable,
        num_random,
        *,
        std_dev_multiplier,
        max_champions,
        min_iterations_between_champions,
        original_opponent_weight,
        champion_weight,
        min_champion_trades,
        promotion_reference,
    ):
        if promotion_reference not in PROMOTION_REFERENCES:
            raise ValueError(
                f"promotion_reference must be one of {PROMOTION_REFERENCES}; "
                f"got {promotion_reference!r}."
            )
        for name, weight in (
            ("champion_weight", champion_weight),
            ("original_opponent_weight", original_opponent_weight),
        ):
            # A weight is a share of the draw: not a count, not negative, not unbounded. Zero is
            # allowed: it removes that kind from the draw.
            if (
                isinstance(weight, bool)
                or not isinstance(weight, (int, float))
                or not math.isfinite(weight)
                or weight < 0
            ):
                raise ValueError(f"{name} must be a finite number >= 0; got {weight!r}.")
        self.num_trainable = num_trainable
        self.num_random = num_random
        self.min_champion_trades = min_champion_trades
        self.promotion_reference = promotion_reference
        self._warned_reference_fallback = False
        self.std_dev_multiplier = std_dev_multiplier
        # With n modules no module is more than sqrt(n - 1) population standard deviations above
        # the mean, so a multiplier at or above that can never be cleared.
        ceiling = math.sqrt(max(num_trainable + num_random - 1, 0))
        if std_dev_multiplier >= ceiling:
            logger.warning(
                "std_dev_multiplier=%g can never be cleared by a league of %d modules (the best "
                "any module can do is %.2f standard deviations above the mean), so no champion "
                "will ever be promoted. Lower it, or add modules.",
                std_dev_multiplier,
                num_trainable + num_random,
                ceiling,
            )
        self.max_champions = max_champions
        self.min_iterations_between_champions = min_iterations_between_champions
        self.original_opponent_weight = original_opponent_weight
        self.champion_weight = champion_weight
        self.champion_count = 0
        self.champion_id_counter = 0  # monotonic: an id is never minted twice
        self.champion_history = []  # dicts: id, source_policy, iteration, return
        # [policy_0 .. policy_k-1] trainable, then the baselines, then the champions
        self.available_modules = [policy_id(i) for i in range(self.num_trainable + self.num_random)]

    @classmethod
    def from_config(cls, num_trainable, num_random, **override):
        """A league with the settings of `train_config.json` -> `league_self_play`."""
        group = config_loader.group("train_config.json", "league_self_play")
        keys = (
            "std_dev_multiplier", "max_champions", "min_iterations_between_champions",
            "original_opponent_weight", "champion_weight", "min_champion_trades",
            "promotion_reference",
        )  # fmt: skip
        values = {k: group[k] for k in keys}
        unknown = set(override) - set(keys)
        if unknown:
            raise ValueError(f"unknown league settings {sorted(unknown)}")
        values.update(override)
        return cls(num_trainable, num_random, **values)

    # --- the champion check ------------------------------------------------------------------

    def assess(
        self, store, source_params, policy_returns, env_runner_results, iteration, gate=None
    ):
        """Run the champion check on one iteration's returns; promote if it clears. `store` is a
        `ChampionStore` and `source_params(module_id)` the parameters of a trainable module.
        `gate(module_id)`, when given, is asked last, before a promotion: `(passed, detail)` from the
        head-to-head check of `league_eval` (issue #509; gym-CDA's league has none, so without a gate
        the state is gym-CDA's). Returns an `Assessment`, or None when there were no usable returns."""
        valid_returns, idle_modules = league_stats.split_returns(policy_returns)
        if not valid_returns:
            logger.warning("No valid policy returns found this iteration.")
            return None
        if idle_modules:
            logger.info(
                "iteration %s: %s played no episodes and are excluded from the league statistics",
                iteration,
                ", ".join(idle_modules),
            )
        reference_returns, reference_used = self.threshold_returns(policy_returns, valid_returns)
        league_mean = np.mean(reference_returns)
        league_std = np.std(reference_returns)
        threshold = league_mean + (self.std_dev_multiplier * league_std)
        trainable_policies = [policy_id(i) for i in range(self.num_trainable)]
        best_candidate, best_return = league_stats.best_trainable(
            policy_returns, trainable_policies
        )
        logger.info(
            "iteration %s league stats: mean=%.2f std=%.2f threshold=%.2f best_trainable=%s (%.2f)",
            iteration, league_mean, league_std, threshold, best_candidate, best_return,
        )  # fmt: skip
        # Promotions are champions present after the trigger that were not there before, not the
        # change in `champion_count`: a full league evicts its oldest first.
        champions_before = {c["id"] for c in self.champion_history}
        # A policy that has stopped trading earns exactly 0, and 0 beats a league of modules that
        # are losing money; refuse it. `None` (no trade counts in the result) is reported but does
        # not block: a guard that blocks on missing data would stop the league growing for good.
        refused_passive = False
        if best_candidate and best_return > threshold and self.min_champion_trades > 0:
            trades = league_stats.candidate_trades(
                env_runner_results, best_candidate, MODULE_TRADES_METRIC
            )
            if trades is None:
                logger.warning(
                    "iteration %s: no %r for %s in the result, so the does-it-trade guard could "
                    "not run; promoting on return alone.",
                    iteration, MODULE_TRADES_METRIC, best_candidate,
                )  # fmt: skip
            elif trades < self.min_champion_trades:
                refused_passive = True
                logger.warning(
                    "iteration %s: %s cleared the return threshold (%.2f > %.2f) but traded %.2f "
                    "times per episode, under the %g required; not promoting a policy that has "
                    "stopped trading.",
                    iteration, best_candidate, best_return, threshold, trades,
                    self.min_champion_trades,
                )  # fmt: skip
        refused_head_to_head, gate_detail = False, None
        if best_candidate and best_return > threshold and not refused_passive:
            if self.should_create(best_return, iteration):
                passed = True
                if gate is not None:
                    passed, gate_detail = gate(best_candidate)
                    if not passed:
                        refused_head_to_head = True
                        logger.warning(
                            "iteration %s: %s cleared the return threshold but did not beat the "
                            "champions head to head (%s); not promoting.",
                            iteration, best_candidate, gate_detail,
                        )  # fmt: skip
                if passed:
                    self.create_snapshot(
                        store, source_params, best_candidate, best_return, iteration
                    )
                    # Only if a champion was actually added: a failed attempt takes nothing away,
                    # even from a history already over the limit (a lowered `max_champions`).
                    if {c["id"] for c in self.champion_history} - champions_before:
                        self._evict_over_limit(store)
        promoted = len({c["id"] for c in self.champion_history} - champions_before)
        league_state = {
            "size": self.num_trainable + self.num_random + self.champion_count,
            "mean_return": float(league_mean),
            "std_return": float(league_std),
            "threshold": float(threshold),
            "promoted": promoted,
            "refused_passive": int(refused_passive),
            "reference": reference_used,
            "available_modules": len(self.available_modules),
            "idle_modules": len(idle_modules),
            "champions": [c["id"] for c in self.champion_history],
        }
        if gate is not None:
            league_state["refused_head_to_head"] = int(refused_head_to_head)
            league_state["gate"] = gate_detail
        if self.champion_history:
            league_state["iterations_since_champion"] = (
                iteration - self.champion_history[-1]["iteration"]
            )
        return Assessment(league_state, league_mean, league_std, promoted, len(idle_modules))

    def threshold_returns(self, policy_returns, valid_returns):
        """The returns the promotion threshold is computed over, and which set that is.

        `pooled` is every module that played, the random baselines included. `excluding_baselines`
        leaves them out (their return is what a random agent earns in whatever role it is dealt).
        With n modules nobody is more than sqrt(n - 1) standard deviations above the mean, so
        while the non-baseline set is too small to be cleared the threshold falls back to the
        pooled one, once warned."""
        if self.promotion_reference == "pooled":
            return valid_returns, "pooled"
        baselines = {
            policy_id(i) for i in range(self.num_trainable, self.num_trainable + self.num_random)
        }
        kept = [
            v
            for module_id, v in policy_returns.items()
            if module_id not in baselines and usable_return(v) is not None
        ]
        if math.sqrt(max(len(kept) - 1, 0)) <= self.std_dev_multiplier:
            if not self._warned_reference_fallback:
                self._warned_reference_fallback = True
                logger.warning(
                    "promotion_reference 'excluding_baselines' has %s module(s) to compare, and "
                    "with that few nobody can be more than sqrt(n - 1) = %.2f standard deviations "
                    "above the mean, under the %g needed: using the pooled threshold until there "
                    "are enough champions.",
                    len(kept), math.sqrt(max(len(kept) - 1, 0)), self.std_dev_multiplier,
                )  # fmt: skip
            return valid_returns, "pooled"
        return kept, "excluding_baselines"

    def should_create(self, return_value, iteration):
        """Whether a champion snapshot is allowed now: not within
        `min_iterations_between_champions` of the last one."""
        if self.champion_history:
            last_champion_iter = self.champion_history[-1]["iteration"]
            if iteration - last_champion_iter < self.min_iterations_between_champions:
                logger.info(
                    "Skipping champion creation: only %s iterations since the last champion "
                    "(min: %s)",
                    iteration - last_champion_iter,
                    self.min_iterations_between_champions,
                )
                return False
        return True

    def create_snapshot(self, store, source_params, source_policy_id, return_value, iteration):
        """Freeze a copy of `source_policy_id` as the next champion. A failure leaves the league
        as it was (the id is spent, so it is never minted twice)."""
        self.champion_id_counter += 1
        champion_id = f"{CHAMPION_PREFIX}{self.champion_id_counter}"
        module_added = False
        logger.info(
            "Creating champion snapshot %s from %s (return %.2f, iteration %s)",
            champion_id, source_policy_id, return_value, iteration,
        )  # fmt: skip
        try:
            params = source_params(source_policy_id)
            self.available_modules.append(champion_id)
            store.add(champion_id, params)
            module_added = True
            self.champion_history.append(
                {
                    "id": champion_id,
                    "source_policy": source_policy_id,
                    "iteration": iteration,
                    "return": return_value,
                }
            )
            self.champion_count += 1
            logger.info(
                "Champion %s created. League size now %s (%s trainable + %s random + %s "
                "champions). Active champions: %s",
                champion_id,
                self.num_trainable + self.num_random + self.champion_count,
                self.num_trainable, self.num_random, self.champion_count,
                [c["id"] for c in self.champion_history],
            )  # fmt: skip
        except Exception as e:
            if champion_id in self.available_modules:
                self.available_modules.remove(champion_id)
            if module_added:
                try:
                    store.remove(champion_id)
                except Exception as undo_error:
                    logger.warning(
                        "Could not remove the half-created module %s after a failed snapshot: %s.",
                        champion_id, undo_error,
                    )  # fmt: skip
            logger.error("Error creating champion %s: %s", champion_id, e, exc_info=True)

    def _evict_over_limit(self, store):
        """Drop the oldest champions beyond `max_champions`, after a snapshot succeeded
        (make-before-break: a failed snapshot never shrinks the league)."""
        while len(self.champion_history) > self.max_champions:
            logger.info("Max champions (%s) exceeded, removing the oldest", self.max_champions)
            self.remove_oldest(store)

    def remove_oldest(self, store):
        """Remove the oldest champion to keep the rolling window."""
        if not self.champion_history:
            return
        oldest = self.champion_history.pop(0)
        champion_id = oldest["id"]
        logger.info(
            "Removing oldest champion %s (from iteration %s, return %s)",
            champion_id, oldest["iteration"], oldest["return"],
        )  # fmt: skip
        if champion_id in self.available_modules:
            self.available_modules.remove(champion_id)
        self.champion_count -= 1
        try:
            store.remove(champion_id)
        except Exception as e:
            logger.warning("Could not remove module %s from the store: %s", champion_id, e)
        logger.info(
            "Champion removed. Active champions: %s", [c["id"] for c in self.champion_history]
        )

    # --- the sidecar -------------------------------------------------------------------------

    def state(self):
        """Champion bookkeeping as plain JSON-able data (written beside every checkpoint)."""
        return {
            "champion_id_counter": self.champion_id_counter,
            "champion_count": self.champion_count,
            "champion_history": [dict(c) for c in self.champion_history],
            "available_modules": list(self.available_modules),
            "num_trainable": self.num_trainable,
            "num_random": self.num_random,
        }

    def load(self, state):
        """Take a sidecar's bookkeeping as this league's own. `restore` then reports only where the
        sidecar and the champions actually present disagree (issue #580)."""
        self.champion_history = [dict(c) for c in state.get("champion_history", [])]
        self.champion_count = len(self.champion_history)
        self.champion_id_counter = max(
            self.champion_id_counter, state.get("champion_id_counter", 0)
        )
        self.available_modules = list(state.get("available_modules", self.available_modules))

    def restore(self, state, present_modules=None):
        """Reconcile this league's bookkeeping with a sidecar and reality: the sidecar wins over
        this object, the modules that are actually present win over both (matchmaking may only
        return a module that exists). Returns a list of human-readable repairs (empty: all three
        agreed)."""
        repairs = []
        sidecar_history = [dict(c) for c in state.get("champion_history", [])]
        if [c["id"] for c in sidecar_history] != [c["id"] for c in self.champion_history]:
            repairs.append(
                f"champion history {[c['id'] for c in self.champion_history]} -> "
                f"{[c['id'] for c in sidecar_history]} (taken from the sidecar; the "
                f"unpickled callback disagreed)"
            )
            self.champion_history = sidecar_history
        if present_modules is not None:
            present_champions = {m for m in present_modules if m.startswith(CHAMPION_PREFIX)}
            for champion in list(self.champion_history):
                if champion["id"] not in present_champions:
                    self.champion_history.remove(champion)
                    repairs.append(
                        f"dropped {champion['id']}: the restored algorithm has no such module"
                    )
            known = {c["id"] for c in self.champion_history}
            for module_id in sorted(present_champions - known):
                self.champion_history.append(
                    {
                        "id": module_id,
                        "source_policy": None,
                        "iteration": state.get("training_iteration", 0),
                        "return": None,
                    }
                )
                repairs.append(
                    f"adopted {module_id}: present in the checkpoint but missing "
                    f"from the league state (appended as newest)"
                )
        pool = [policy_id(i) for i in range(self.num_trainable + self.num_random)] + [
            c["id"] for c in self.champion_history
        ]
        if pool != self.available_modules:
            repairs.append(f"matchmaking pool {self.available_modules} -> {pool}")
            self.available_modules = pool
        if self.champion_count != len(self.champion_history):
            self.champion_count = len(self.champion_history)
        highest_seen = max(
            [
                int(c["id"][len(CHAMPION_PREFIX) :])
                for c in self.champion_history
                if c["id"][len(CHAMPION_PREFIX) :].isdigit()
            ]
            + [0]
        )
        counter = max(self.champion_id_counter, state.get("champion_id_counter", 0), highest_seen)
        if counter != self.champion_id_counter:
            repairs.append(
                f"champion ID counter {self.champion_id_counter} -> {counter} "
                f"(a restarted counter would re-mint existing champion IDs)"
            )
            self.champion_id_counter = counter
        return repairs

    # --- the opponent draw -------------------------------------------------------------------

    def pool_weights(self):
        """(module ids, probabilities) of the opponent pool, as gym-CDA's mapping function draws
        from it: the baselines and champions weighted `original_opponent_weight` and
        `champion_weight`, uniformly when every weight is 0. Empty with no candidates."""
        candidates = self.available_modules[self.num_trainable :]
        if not candidates:
            return [], np.zeros(0)
        weights = []
        for c in candidates:
            if c.startswith(CHAMPION_PREFIX):
                weights.append(self.champion_weight)
            elif c.startswith(POLICY_PREFIX):
                weights.append(self.original_opponent_weight)
            else:
                weights.append(1.0)
        weights = np.array(weights, dtype=np.float64)
        total = weights.sum()
        if total <= 0.0:
            if not getattr(self, "_warned_zero_total", False):
                self._warned_zero_total = True
                logger.warning(
                    "every candidate in the matchmaking pool has weight 0 (champion_weight=%s, "
                    "original_opponent_weight=%s): drawing uniformly instead",
                    self.champion_weight, self.original_opponent_weight,
                )  # fmt: skip
            return candidates, np.full(len(weights), 1.0 / len(weights))
        return candidates, weights / total

    def pool_arrays(self, store, n_slots):
        """The pool as fixed-size arrays for the rollout: (module index [K], probability [K]),
        `K = num_random + n_slots`, the store's slots. A baseline is `RANDOM`; a champion is its slot in the
        store, offset by `num_trainable` (the stack the rollout plays is the trainable modules,
        then the store's slots). Absent entries have probability 0."""
        k = self.num_random + n_slots
        index = np.full(k, RANDOM, np.int32)
        prob = np.zeros(k, np.float64)
        ids, p = self.pool_weights()
        baseline_at = 0
        for module_id, pr in zip(ids, p):
            if module_id.startswith(CHAMPION_PREFIX):
                slot = store.slot_of(module_id)
                position = self.num_random + slot
                index[position] = self.num_trainable + slot
            else:
                position = baseline_at
                baseline_at += 1
            prob[position] = pr
        return jnp.asarray(index), jnp.asarray(prob, jnp.float32)

    def reseat_arrays(self, store, n_slots):
        """The pool as the arguments of `make_reseat(...)`'s function: pass them into the jitted
        iteration as arguments, so a promotion or an eviction changes values, not shapes, and
        nothing recompiles."""
        return self.pool_arrays(store, n_slots)


def make_reseat(num_trainable, n_seats):
    """`draw(key, n_envs, index, prob)`: the seating of `n_envs` new episodes. The trainable seats
    stay; every other seat draws its module from (`index`, `prob`) independently. Bind the pool
    with `functools.partial(draw, index=..., prob=...)` to get the `reseat(key, n_envs)` that
    `rollout.collect` takes."""

    def draw(key, n_envs, index, prob):
        picked = jax.random.categorical(
            key,
            jnp.where(prob > 0, jnp.log(jnp.where(prob > 0, prob, 1.0)), -jnp.inf),
            shape=(n_envs, n_seats - num_trainable),
        )
        trained = jnp.tile(jnp.arange(num_trainable, dtype=jnp.int32)[None, :], (n_envs, 1))
        return Seating(jnp.concatenate([trained, index[picked]], axis=1))

    return draw
