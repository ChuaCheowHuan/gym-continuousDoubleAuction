from typing import Any, Dict, List, Optional

from .shared_state import SharedState

import numpy as np
from decimal import Decimal, ROUND_HALF_UP

from gymnasium import spaces

from ...config_loader import constant, constants, env_default
from ..account.account import UNSET
from .state_helper import BOOK_ROW_ORDER

# Side/type decoding of the `category` action code. This table is the
# definition: `category_n` in config/tunable_constants.json is checked against
# it at construction, so the two cannot silently disagree.
_CATEGORY_MAP = {
    0: (None, 'market'),  # no action ('market' is inert, nothing is placed)
    1: ('bid', 'market'),
    2: ('bid', 'limit'),
    3: ('bid', 'modify'),
    4: ('bid', 'cancel'),
    5: ('ask', 'market'),
    6: ('ask', 'limit'),
    7: ('ask', 'modify'),
    8: ('ask', 'cancel'),
}


#: Keys of the per-agent action Dict, in the order gymnasium's `Dict` holds them
#: (it sorts keys), which is the order a flattened action lists its parts.
#: Named so the layout stamp (envs/layout_version.py) and the record can list
#: them without instantiating a space.
ACTION_KEYS = ("category", "order_slot", "price", "price_offset", "size")

#: Bumped whenever the action Dict changes shape or meaning (docs/29 S4-19).
#: 1 was the five-component Dict; 2 added `order_slot`; 3 narrowed `size_mean`
#: from [-1, 1] to [0, 1] (docs/29 S3-1); 4 replaced `size_mean` and `size_sigma`
#: with one `size` head (docs/29 S3-2, S3-3).
ACTION_LAYOUT_VERSION = 4


#: The `size` fraction at which an order reaches its configured maximum. The env
#: turns a fraction into contracts as `rint(size * mul) + min_size` with `mul`
#: half of `max_size - min_size`, so 1.0 is half the maximum and 2.0 is the
#: whole of it. `size_high` may not exceed this (issue #275).
SIZE_FRACTION_AT_MAX = 2.0


class Action_Helper(SharedState):
    def __init__(
        self,
        min_size=UNSET,
        mkt_max_size=UNSET,
        limit_size_multiple=UNSET,
        tick_size=UNSET,
        action_mask=None,
        **kwargs,
    ):
        """
        Arguments:
            min_size: Smallest order size; also the offset added to every
                      sampled size, since a size of 0 is not a valid order.
            mkt_max_size: Upper bound on market order size.
            limit_size_multiple: Limit orders may be this many times larger
                                 than market orders.
            tick_size: Price tick. Order prices are built on this grid.
            action_mask: Whether the observation's mask says what is possible
                         (`action_mask_for`). False emits all ones. None reads
                         `env_defaults.json`.

        Defaults come from `config/env_defaults.json`, read when the helper is
        built. The env always passes all four explicitly, so they apply only to
        a bare Action_Helper - and a config reload reaches that bare helper too
        (issue #358).
        """
        if min_size is UNSET:
            min_size = env_default("min_size")
        if mkt_max_size is UNSET:
            mkt_max_size = env_default("mkt_max_size")
        if limit_size_multiple is UNSET:
            limit_size_multiple = env_default("limit_size_multiple")
        if tick_size is UNSET:
            tick_size = env_default("tick_size")
        self.min_size = min_size
        self.action_mask_enabled = bool(
            env_default("action_mask") if action_mask is None else action_mask
        )
        self.mkt_max_size = mkt_max_size
        self.limit_size_multiple = limit_size_multiple
        self.limit_max_size = self.mkt_max_size * self.limit_size_multiple
        self.mkt_size_mul = (
            self.mkt_max_size - self.min_size
        ) / 2  # contracts at size 1.0, market orders
        self.limit_size_mul = (
            self.limit_max_size - self.min_size
        ) / 2  # contracts at size 1.0, other orders

        # Action space shape, from config/tunable_constants.json.
        self._act = constants("action_space")
        self._validate_action_space()

        # for random price generation
        #
        # `min_tick` is the `tick_size` env config key. It used to be a second,
        # hardcoded 1 that happened to agree with the configured tick_size, so
        # setting tick_size had no effect on the prices agents can quote.
        self.min_tick = tick_size  # price tick
        # Default anchor, overwritten by env.reset.
        self.last_price = float(constant("price_anchor_fallbacks", "action_helper_last_price"))
        # Which agents passed this step; set_actions rebuilds it every step.
        self.pass_agents = set()

        super().__init__(**kwargs)

    def _validate_action_space(self):
        """Fail loudly when the configured action space contradicts the code.

        `category_n` and `price_offset_n` are not free parameters: the first is
        the size of `_CATEGORY_MAP`, the second has to be odd so that a middle
        'join' code exists. Previously these numbers lived only in the JSON as
        documentation, so a change to either was a silent no-op.
        """
        category_n = self._act["category_n"]
        if category_n != len(_CATEGORY_MAP):
            raise ValueError(
                f"tunable_constants.json: action_space.category_n={category_n} "
                f"but the side/type mapping defines {len(_CATEGORY_MAP)} "
                f"categories. Change _CATEGORY_MAP in action_helper.py to match."
            )
        if int(self._act["max_own_orders"]) < 1:
            raise ValueError(
                f"tunable_constants.json: action_space.max_own_orders="
                f"{self._act['max_own_orders']} must be >= 1: it is the number "
                f"of own resting orders a modify or cancel can be aimed at."
            )
        if not 0.0 <= self._act["size_low"] < self._act["size_high"]:
            raise ValueError(
                f"tunable_constants.json: action_space needs 0 <= size_low < "
                f"size_high; got {self._act['size_low']} and "
                f"{self._act['size_high']}. size is a fraction of the size "
                f"ceiling, so it cannot be negative."
            )
        if self._act["size_high"] > SIZE_FRACTION_AT_MAX:
            raise ValueError(
                f"tunable_constants.json: action_space.size_high="
                f"{self._act['size_high']} is above {SIZE_FRACTION_AT_MAX}, the "
                f"size at which an order reaches mkt_max_size / limit_max_size "
                f"(mul is half the range, so {SIZE_FRACTION_AT_MAX} x mul + "
                f"min_size is the maximum). Anything higher lets a policy submit "
                f"an order above the configured maximum."
            )
        price_offset_n = self._act["price_offset_n"]
        if price_offset_n < 1 or price_offset_n % 2 == 0:
            raise ValueError(
                f"tunable_constants.json: action_space.price_offset_n="
                f"{price_offset_n} must be a positive odd number, so that the "
                f"neutral 'join' offset is the middle code."
            )

    def act_space(self, num_agents: int) -> Dict[str, Any]:
        '''
        The action space for multiple agents, returned as a dictionary.

        Every cardinality and bound below comes from
        `config/tunable_constants.json` -> action_space, except the price code,
        whose cardinality is observation_layout.k_rows.

        Each agent has its own action Dict:
            - category: Discrete(category_n) -> 0: None, 1: Buy Mkt, 2: Buy Lmt, 3: Buy Mod, 4: Buy Can,
                                     5: Sell Mkt, 6: Sell Lmt, 7: Sell Mod, 8: Sell Can
            - size: Box(size_low, size_high) -> the order size as a fraction of the
              size ceiling; contracts = rint(size * mul) + min_size
            - price: Discrete(k_rows) -> book levels 1 to k_rows
            - price_offset: Discrete(price_offset_n) -> 0: Passive (-1 tick), 1: Join (0 tick), 2: Aggressive (+1 tick)
            - order_slot: Discrete(max_own_orders + 1) -> which of the agent's OWN
              resting orders a modify or cancel targets, counted from the touch
              (1 = nearest the market). 0 = every own order on that side for a
              cancel, the oldest order for a modify. Ignored by market and limit.

        Args:
            num_agents (int): Number of agents.

        Returns:
            dict: Dictionary mapping agent IDs to their action spaces.
        '''

        agent_space = spaces.Dict(
            {
                "category": spaces.Discrete(self._act["category_n"]),
                "size": spaces.Box(
                    low=self._act["size_low"],
                    high=self._act["size_high"],
                    shape=(1,),
                    dtype=np.float32,
                ),
                # One code per book level, so this is k_rows - the same depth the
                # observation exposes and the same depth _set_price indexes into.
                "price": spaces.Discrete(self.k_rows),
                "price_offset": spaces.Discrete(self._act["price_offset_n"]),
                # Aims a modify or cancel at one of this agent's own orders - see
                # Trader._get_order_ID. Before this head existed a cancel had to
                # name its order's exact price out of thirty codes and landed 7%
                # of the time under random play (docs/29 S3-24).
                "order_slot": spaces.Discrete(int(self._act["max_own_orders"]) + 1),
            }
        )

        # Create a dictionary mapping for all agents
        space_dict = {f'agent_{i}': agent_space for i in range(num_agents)}

        return space_dict

    def set_actions(self, model_outs: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Set model outputs to actions acceptable by LOB.

        Arguments:
            model_outs: A dictionary of actions from model.

        Returns:
            acts: A list of actions acceptable by LOB.
        """

        acts = []
        # Which agents chose to do nothing this step. Recorded here rather than
        # derived by a consumer from `category == 0`, because _CATEGORY_MAP is
        # what defines that and it lives in this module: a reader of `info`
        # should not have to know the action encoding to ask "did this agent
        # pass?". This is the S1-3 detector - a league whose policies collapse
        # to always-pass still clears the promotion threshold, since 0 beats a
        # negative mean, so the collapse is invisible from returns (docs/11 2.2).
        self.pass_agents = set()
        for key, value in model_outs.items():
            act = self._set_action_mkt_depth(key, value)
            if act.get("side") is not None:
                acts.append(act)
            else:
                self.pass_agents.add(key)

        return acts

    def rand_exec_seq(
        self, actions: List[Dict[str, Any]], seed: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """
        Shuffle actions execution sequence.

        Which agent's order reaches the book first inside a step is the one
        piece of the env's randomness that decides who gets a fill, so it has
        to come from the seeded stream like the rest of it.

        This was `sklearn.utils.shuffle(actions, random_state=seed)` with the
        one caller passing `seed=None`, which falls through to sklearn's global
        `np.random.mtrand._rand` - so the queueing order ignored the seed
        entirely (docs/29 S3-5), and shuffling at most `num_agents` dicts cost a
        ~30MB dependency in every EnvRunner (S3-6).

        Arguments:
            actions: A list of actions acceptable by the LOB.
            seed: Pins this one shuffle, for a caller that wants a fixed order
                  without touching the env's stream. `None` - what `step` passes
                  - draws from the env RNG, which `reset(seed=...)` seeds.

        Returns:
            A new list; the argument is not reordered in place, as before.
        """

        rng = np.random.default_rng(seed) if seed is not None else self.np_random
        return [actions[i] for i in rng.permutation(len(actions))]

    def do_actions(self, actions: List[Dict[str, Any]]):
        """
        Process actions for all agents.

        Arguments:
            actions: A list of actions.

        Returns:
            seq_trades: A list of dictionaries containing trades triggered by
                        the actions.
            seq_order_in_book: A list of dictionaries containing information
                               of unfilled limit orders leftover by the actions.
        """

        # print(f'do_actions -> actions: {actions}')

        seq_trades = []
        seq_order_in_book = []
        for action in actions:
            ID_str = action["ID"]
            type = action["type"]
            side = action["side"]
            size = action["size"]
            price = action["price"]

            ID = int(ID_str.split('_')[1])
            slot = action.get("slot", 0)

            trader = self.traders[ID]
            self.trades, self.order_in_book = trader.place_order(
                type, side, size, price, self.LOB, self.traders, slot=slot
            )
            seq_trades.append(self.trades)
            seq_order_in_book.append(self.order_in_book)

        return seq_trades, seq_order_in_book

    def _set_action_mkt_depth(self, ID: str, model_out: Dict[str, Any]) -> Dict[str, Any]:
        """
        Sets the action of each agent from the model.

        Arguments:
            ID: agent ID, str.
            model_out: An action Dict for a single agent from the model.

        Returns:
            act: The action of an agent acceptable by the LOB.
        """

        category = model_out["category"]
        size_fraction = model_out["size"]
        price_code = model_out.get("price", 0)
        # Default to the neutral 'join' offset, which is the middle code.
        price_offset = model_out.get("price_offset", self._neutral_price_offset())
        # 0 when absent: "all" for a cancel, FIFO for a modify - the pre-slot
        # behaviour, so an action dict from before the head existed decodes.
        order_slot = int(model_out.get("order_slot", 0))

        act: Dict[str, Any] = {}
        act["ID"] = ID
        act["slot"] = order_slot

        # Mapping Category to Side and Type
        # 0: None, 1: Buy Mkt, 2: Buy Lmt, 3: Buy Mod, 4: Buy Can,
        # 5: Sell Mkt, 6: Sell Lmt, 7: Sell Mod, 8: Sell Can
        act["side"], act["type"] = _CATEGORY_MAP[int(category)]

        size = self._set_size(act["type"], size_fraction)
        # int, not float. A size is a count of contracts, so int is the type
        # that can represent it exactly; the previous `* 1.0` coerced to float
        # deliberately ("*1 for float") and that single character is why sizes
        # were floats everywhere downstream. Decimal * int is defined, whereas
        # Decimal * float raises TypeError - which is the error the orderbook
        # already carries two local workarounds for, and the one
        # cash_processor's modify path would hit. See docs/11 1.8.
        act["size"] = int(size + self.min_size)  # +self.min_size as size can't be 0

        if act["type"] == 'market':
            act["price"] = -1.0  # -1.0 to indicate market price
        else:
            act["price"] = self._set_price(self.min_tick, act["side"], price_code, price_offset)

        return act

    def action_mask_for(self, trader, n_bid: int, n_ask: int) -> np.ndarray:
        """Which of the `category_n` action categories `trader` can take now.

        One float per category in `_CATEGORY_MAP` order, 1.0 where the action
        is possible (docs/06 section 7). Two impossibilities, both exact:

        * `modify` / `cancel` on a side with none of this trader's orders
          resting - the "unmatched" dead action, which `num_unmatched_step`
          counts and which 27-30% of random agent-steps used to be.
        * a `market` or `limit` order the cash check would refuse for the
          minimum size - the "rejected" dead action. Market orders and asks are
          judged at the reference price (asks at the reference are the
          documented residue: the mask permits some they cannot place, because
          an ask needs no cash to open). A limit **bid** is judged at the
          cheapest price its price head can produce, not at the reference: the
          price code runs from the reference down to the deepest level, so a
          trader with cash for a deeper bid but not one at the reference had
          every limit bid masked (issue #356). Judged by the same
          `Trader._order_approved` that judges the order; a larger size or a
          more expensive price may still be refused, and that residue stays
          counted in `num_rejected_step`.

        Pass (category 0) is always possible, so the mask never empties. With
        `action_mask` off every entry is 1.0: the layout is the same and only
        the information is withheld, which is what makes the two comparable.
        """
        n = self._act["category_n"]
        mask = np.ones(n, dtype=np.float32)
        if not self.action_mask_enabled:
            return mask
        resting = {"bid": n_bid, "ask": n_ask}
        reference = None
        for category, (side, kind) in _CATEGORY_MAP.items():
            if side is None:
                continue
            if kind in ("modify", "cancel"):
                if resting[side] <= 0:
                    mask[category] = 0.0
                continue
            if reference is None:
                reference = self.reference_price()
            if kind == "market":
                price = -1.0
            elif side == "bid":
                # The price head's cheapest bid, not the reference: a deeper
                # bid is affordable when one at the reference is not (#356).
                price = self._cheapest_limit_bid()
            else:
                price = reference
            if not trader._order_approved(side, self.min_size, price, self.LOB, kind):
                mask[category] = 0.0
        return mask

    def _cheapest_limit_bid(self) -> float:
        """The lowest price the price head can quote for a limit bid.

        `price` runs over `k_rows` levels and `price_offset` over its codes; in
        `grid` mode the deepest level with the most passive offset is
        `R - k_rows * tick`, and in `levels` mode the deepest occupied (or
        ghost) price minus one tick, both clamped to at least one tick.
        `_set_price` is the one definition of that mapping, so the mask cannot
        disagree with the order it is judging about which price a code names.
        """
        return self._set_price(self.min_tick, "bid", self.k_rows - 1, 0)

    @property
    def mkt_order_max(self) -> int:
        """The largest market order the `size` head can request, in contracts.

        `mkt_max_size` is reached only at `size` 2.0; at the default `size_high` of 1.0 the
        largest order is about half of it (issue #418, decided on #434). Read this, not the
        config, for the reachable maximum. It goes through `_set_size`, as an order does.
        """
        return self._set_size("market", [self._act["size_high"]]) + self.min_size

    @property
    def limit_order_max(self) -> int:
        """The largest limit or modify order the `size` head can request, in contracts.

        As `mkt_order_max`, against `limit_max_size`.
        """
        return self._set_size("limit", [self._act["size_high"]]) + self.min_size

    def _neutral_price_offset(self):
        """The 'join' offset code: the middle of the price_offset codes."""
        return self._act["price_offset_n"] // 2

    def _set_size(self, type, size_fraction):
        """
        Get size.

        Arguments:
            type: 'market', 'limit', 'modify' or 'cancel'
            size_fraction: The policy's `size` head, a fraction of the size
                ceiling. Values outside [size_low, size_high] are clipped.

        Returns:
            A whole number of contracts (0 up to the multiplier); the caller
            adds `min_size`.
        """
        # No draw here. The policy samples `size` itself, so the size an order
        # gets is the action PPO scored. Until docs/29 S3-3 the env drew it from
        # a Gaussian the policy only parameterised, which put the realised size
        # outside the log-probability in the importance ratio, and S3-2 was the
        # sigma that did it: <= 1 on sizes of 25 to 500 moved nothing.
        fraction = float(
            np.clip(
                np.asarray(size_fraction, dtype=np.float64).reshape(-1)[0],
                self._act["size_low"],
                self._act["size_high"],
            )
        )
        mul = self.mkt_size_mul if type == 'market' else self.limit_size_mul
        # int(): np.rint already rounds to a whole number, but float(...) is a
        # Python float (40.0), and np.int64 is not an int subclass, so neither
        # is usable as a size without a further conversion.
        return int(np.rint(fraction * mul))

    def _set_price(
        self, min_tick: float, side: str, price_code: int, price_offset: Optional[int] = None
    ) -> float:
        """
        Set price according to price_code (a book level, 0 to k_rows - 1) and
        price_offset (0 to price_offset_n - 1).

        price_offset, for the default price_offset_n of 3:
            0: Passive (-1 tick from base)
            1: Join (0 tick from base)
            2: Aggressive (+1 tick from base)

        The neutral code is the middle one, so a wider price_offset_n extends
        the range symmetrically: with 5 codes the offsets run -2..+2 ticks.

        Returns:
            set_price: Price, a float that sits exactly on the `min_tick`
            grid, so that `Decimal(str(price))` - the conversion the book
            applies on the way in - names the same price level every time.
        """

        # Deterministic Reference Price (always use last_price as requested)
        ref_price = self.last_price
        if price_offset is None:
            price_offset = self._neutral_price_offset()
        # maps (0, 1, 2) to (-1, 0, +1) for the default price_offset_n of 3
        offset_multiplier = price_offset - self._neutral_price_offset()

        # level_idx: 0 to k_rows - 1, representing book levels 1 to k_rows
        level_idx = price_code

        if self.book_mode == "grid":
            # The observation's coordinate is the action's (docs/29 S3-15):
            # code j is the cell j ticks from the reference on the passive
            # side, whatever is resting there. No ghost logic is needed - every
            # code names a price - and a bid can cross only through the
            # offset head, by one tick, or a market order.
            R = self.reference_price()
            if side == 'bid':
                set_price = R - level_idx * min_tick + offset_multiplier * min_tick
            else:
                set_price = R + level_idx * min_tick - offset_multiplier * min_tick
            set_price = max(min_tick, set_price)
            return self._snap_price(set_price, min_tick)

        # Use unnormalized raw prices array for action price calculation.
        # Always present: reset builds it, and every step rebuilds it.
        book = np.array(self.agg_LOB_raw).reshape(self.book_rows, self.k_rows)

        if side == 'bid':
            price_array = book[BOOK_ROW_ORDER.index("bid_price")]  # raw bid prices
            p = price_array[level_idx]

            # If level is empty, use ghost logic relative to ref_price
            base_price = (ref_price - (level_idx + 1) * min_tick) if p == 0 else p

            # Apply offset: Bid +1 is aggressive, Bid -1 is passive
            set_price = base_price + (offset_multiplier * min_tick)

        else:  # 'ask'
            price_array = book[BOOK_ROW_ORDER.index("ask_price")]  # raw ask prices
            # Positive, like the bid row; the sign convention is gone (S4-17).
            p = price_array[level_idx]

            # If level is empty, use ghost logic relative to ref_price
            base_price = (ref_price + (level_idx + 1) * min_tick) if p == 0 else p

            # Apply offset: Ask -1 is aggressive, Ask +1 is passive
            set_price = base_price - (offset_multiplier * min_tick)

        # Final safety checks
        set_price = max(min_tick, set_price)
        return self._snap_price(set_price, min_tick)

    @staticmethod
    def _snap_price(set_price: float, min_tick: float) -> float:
        """`set_price` on the `min_tick` grid, exactly, as the book will key it."""
        # Snap to the tick grid, in Decimal, before handing the price over.
        #
        # Two things above put a price off the grid on any non-integer tick.
        # `p` is read out of the raw snapshot, which used to be float32 - so a
        # resting level at 100.1 came back as 100.0999984741211 - and the
        # offset is added in float, so 100.1 + 0.1 is 100.19999999999999.
        # `OrderBook.process_order` keys its price map on `Decimal(str(price))`
        # and does no rounding of its own, so each of those became a *new*
        # price level one float-ulp away from the one the agent meant.
        # Measured at tick_size 0.1: an agent re-quoting the same level every
        # step opened a fresh level every step, and its own cancels and
        # upserts never found the order they targeted. docs/29 S3-4 called this
        # a rare drift on the anchor path; on the level path it was the rule.
        #
        # Decimal throughout so the result is exact: `Decimal(str(x))` is the
        # same conversion the book applies, and float(Decimal('100.2')) round
        # trips through str() as '100.2'.
        tick = Decimal(str(min_tick))
        snapped = (Decimal(str(set_price)) / tick).to_integral_value(rounding=ROUND_HALF_UP) * tick
        return float(snapped)
