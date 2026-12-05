import numpy as np
import pandas as pd

from .state_helper import State_Helper
from .action_helper import Action_Helper
from .reward_helper import RewardModel
from .done_helper import EpisodeStatus
from .info_helper import InfoBuilder
from .liquidation_helper import LiquidationEngine
from . import terminal_value

from ..account.account import UNSET
from ..orderbook.orderbook import OrderBook
from ...config_loader import env_default
from ...logging_setup import get_logger

from tabulate import tabulate

logger = get_logger(__name__)


def _delegated(component: str, name: str) -> property:
    """A read-write property that forwards `name` to `self.<component>`.

    The env's long-standing attributes (`env.order_penalty`, `env.done_set`,
    `env.maintenance_margin`, ...) now live on the component that owns them; these keep
    them readable (and settable, as tests do) where callers have always looked.
    """
    return property(
        lambda self: getattr(getattr(self, component), name),
        lambda self, value: setattr(getattr(self, component), name, value),
    )


class Exchg_Helper(State_Helper, Action_Helper):
    """The exchange: the book, the traders' step, and the components it composes (issue #152).

    Reward, episode status, info and liquidation used to be mixins sharing this object's
    `self`. They are `reward_model`, `episode_status`, `info_builder` and
    `liquidation_engine` now; the methods below are the exchange's own entry points to them.
    State and action stay mixins: they read and write the same dozens of attributes, and
    `SharedState` names them.
    """

    #: Accepted values of the `mark_price_source` config key.
    MARK_PRICE_SOURCES = ("mid", "last")

    #: The reward coefficients, forwarded to `reward_model`.
    order_penalty = _delegated("reward_model", "order_penalty")
    trade_penalty = _delegated("reward_model", "trade_penalty")
    drawdown_penalty = _delegated("reward_model", "drawdown_penalty")
    passive_bonus = _delegated("reward_model", "passive_bonus")
    loss_multiplier = _delegated("reward_model", "loss_multiplier")
    dead_action_penalty = _delegated("reward_model", "dead_action_penalty")
    #: The liquidation settings, forwarded to `liquidation_engine`.
    liquidation = _delegated("liquidation_engine", "liquidation")
    maintenance_margin = _delegated("liquidation_engine", "maintenance_margin")
    liquidation_horizon = _delegated("liquidation_engine", "liquidation_horizon")
    #: The agents out of the episode, owned by `episode_status`.
    done_set = _delegated("episode_status", "done_set")

    def __init__(
        self,
        init_cash=UNSET,
        tick_size=UNSET,
        tape_display_length=UNSET,
        n_hist=UNSET,
        mark_price_source=UNSET,
        terminal_valuation=UNSET,
        terminal_haircut=UNSET,
        step_valuation=UNSET,
        liquidation_sharing=UNSET,
        matching_rule=UNSET,
        step_clearing=UNSET,
        reward_model=None,
        liquidation=UNSET,
        maintenance_margin=UNSET,
        liquidation_horizon=UNSET,
        **kwargs,
    ):
        # UNSET means the configured default, read when the exchange is built.
        # These were `env_default(...)` in the signature, evaluated once at
        # import, so a reloaded config never reached a bare Exchg_Helper (#358).
        if init_cash is UNSET:
            init_cash = env_default("init_cash")
        if tick_size is UNSET:
            tick_size = env_default("tick_size")
        if tape_display_length is UNSET:
            tape_display_length = env_default("tape_display_length")
        if n_hist is UNSET:
            n_hist = env_default("n_hist")
        if mark_price_source is UNSET:
            mark_price_source = env_default("mark_price_source")
        if terminal_valuation is UNSET:
            terminal_valuation = env_default("terminal_valuation")
        if terminal_haircut is UNSET:
            terminal_haircut = env_default("terminal_haircut")
        if step_valuation is UNSET:
            step_valuation = env_default("step_valuation")
        if liquidation_sharing is UNSET:
            liquidation_sharing = env_default("liquidation_sharing")
        if matching_rule is UNSET:
            matching_rule = env_default("matching_rule")
        if step_clearing is UNSET:
            step_clearing = env_default("step_clearing")

        # tick_size goes on to Action_Helper as well: it is the tick the action
        # space quotes on, not just a property of the book.
        super().__init__(n_hist=n_hist, tick_size=tick_size, **kwargs)

        # The matching regime (docs/06 section 8): how a price level is shared
        # out, and whether a step's crossing orders clear on arrival or at one
        # uniform price. Validated here so a typo fails at construction.
        if matching_rule not in OrderBook.MATCHING_RULES:
            raise ValueError(
                f"matching_rule must be one of {OrderBook.MATCHING_RULES}; got {matching_rule!r}."
            )
        if step_clearing not in self.STEP_CLEARINGS:
            raise ValueError(
                f"step_clearing must be one of {self.STEP_CLEARINGS}; got {step_clearing!r}."
            )
        self.matching_rule = matching_rule
        self.step_clearing = step_clearing

        # The configured tick. The book itself takes no tick - it never read
        # the one it used to be handed - so this is kept for callers that ask
        # the env what grid it quotes on; the live copy the action layer uses
        # is `Action_Helper.min_tick`, set from the same key.
        self.tick_size = tick_size

        self.tape_display_length = tape_display_length
        self.LOB = self.new_order_book()  # limit order book
        self.agg_LOB = {}  # aggregated or consolidated LOB
        self.agg_LOB_raw = {}  # unnormalized raw aggregated LOB
        self.agg_LOB_aft = {}  # aggregated or consolidated LOB after processing orders

        self.seq_trades = []  # list of trade lists
        self.seq_order_in_book = []  # list of new order_in_book dicts

        self.init_cash = init_cash
        # Starting cash of the traders that do not start with `init_cash`: the background
        # traders of the `exogenous` key, which bring their own (docs/31). Empty otherwise.
        self.start_cash = {}  # trader ID -> starting cash
        # How many of `traders`, at the end of the list, are background traders.
        self.num_background = 0

        if mark_price_source not in self.MARK_PRICE_SOURCES:
            raise ValueError(
                f"mark_price_source={mark_price_source!r} is not one of "
                f"{self.MARK_PRICE_SOURCES}. See env_defaults.json."
            )
        self.mark_price_source = mark_price_source
        # How the final step values an open position (terminal_value.py, docs/07 section 2.1).
        terminal_value.validate(terminal_valuation, terminal_haircut)
        self.terminal_valuation = terminal_valuation
        self.terminal_haircut = terminal_haircut
        # How the steps before the last value an open position for the reward
        # (terminal_value.py): "mark", or "liquidation" against the book each step.
        terminal_value.validate_step(step_valuation)
        self.step_valuation = step_valuation
        # How holders on one side share the book when it values them (terminal_value.py).
        terminal_value.validate_sharing(liquidation_sharing)
        self.liquidation_sharing = liquidation_sharing
        # Each trader's NAV as `step_valuation` valued it on the previous step; cleared
        # with the accounts, so an episode starts from the starting cash.
        self._step_nav = {}

        self.model_actions = None
        self.LOB_actions = None
        self.shuffled_actions = None

        # The composed components (issue #152). The reward model and the info builder
        # need nothing from this object; the episode status and the liquidation engine are
        # handed it as their `Venue` and use only that.
        self.reward_model = reward_model if reward_model is not None else RewardModel()
        self.episode_status = EpisodeStatus()
        self.info_builder = InfoBuilder()
        self.liquidation_engine = LiquidationEngine(
            self,
            liquidation=liquidation,
            maintenance_margin=maintenance_margin,
            liquidation_horizon=liquidation_horizon,
        )

        # Top of book at the last `set_market_snapshot`; None until a step.
        self.best_bid = None
        self.best_ask = None
        self.spread = None

    #: `sequential`: each order matches on arrival in the step's shuffled
    #: order. `batch`: the step's new orders clear together at one price.
    STEP_CLEARINGS = ("sequential", "batch")

    @property
    def agent_traders(self):
        """The traders that are agents, in ID order: `traders` less the background ones."""
        return self.traders[: len(self.traders) - self.num_background]

    def new_order_book(self):
        """A fresh book under this env's matching rule; `reset` builds one per episode."""
        return OrderBook(self.tape_display_length, matching_rule=self.matching_rule)

    def do_actions(self, actions):
        """Process the step's actions under `step_clearing` (docs/06 section 8).

        `sequential` is `Action_Helper.do_actions`: each order matches on
        arrival, in shuffled order. `batch` opens the book's batch first, so
        every new market or limit order (and a modify's re-entered quote) is
        queued while cancels and the cash checks run as usual, then clears the
        queue at one uniform price and settles each trader's result through
        `Trader.settle_batch`. The per-action trade lists are aligned with the
        shuffled actions either way, which is what the render path expects.
        """
        # Where this step's order ids start, for anything that wants to tell
        # a new order from a resting one after the fact (the measurements do).
        self.step_first_order_id = self.LOB.next_order_id + 1
        if self.step_clearing != "batch":
            return super().do_actions(actions)

        self.LOB.begin_batch()
        seq_trades, seq_order_in_book = super().do_actions(actions)
        # The reference is the pre-batch book's, the same one the agents saw.
        results = self._clear_batch_and_settle(self.reference_price())
        for i, action in enumerate(actions):
            tid = int(action["ID"].split("_")[1])
            if tid in results:
                seq_trades[i], seq_order_in_book[i] = results[tid]
        return seq_trades, seq_order_in_book

    def _clear_batch_and_settle(self, reference_price):
        """Clear the queued batch at one price and settle each trader's result.

        Returns `{trade_id: (trades, order_in_book)}`. The auction asks
        `_batch_affordable` whether each order's owner can pay for the fill at
        the price it settles at, so no fill overdraws cash (docs/29 S2-14); a
        market order turned away that way is a rejection, like any order the
        cash check refuses.
        """
        cleared = self.LOB.clear_batch(
            reference_price=reference_price, affordable=self._batch_affordable
        )
        for q in self.LOB.batch_unaffordable:
            self.traders[q['trade_id']].acc.num_rejected_step += 1
        results = {tid: (trades, oib) for tid, trades, oib in cleared}
        for tid, (trades, oib) in results.items():
            self.traders[tid].settle_batch(trades, oib, self.traders)
        return results

    def _batch_affordable(self, trade_id, side, quantity, price, resting_limit, order_id):
        """Whether `trade_id` can pay for a batch fill of `quantity` at `price`."""
        return self.traders[trade_id].can_pay_at_clearing(
            self.LOB,
            side,
            int(quantity),
            price,
            resting_limit=resting_limit,
            resting_order_id=order_id,
        )

    def reset_traders_acc(self):
        """
        Reset traders accounts.
        """

        for trader in self.traders:
            trader.acc.reset_acc(trader.ID, self.start_cash.get(trader.ID, self.init_cash))
        self._step_nav = {}

    def mark_price(self):
        """The price every account is marked at this step, or None.

        `mark_price_source` picks the chain:

        * ``"mid"`` - the L1 midpoint of a **two-sided** book, then the last
          tape print, then a one-sided quote. This is the default and the
          reason is docs/29 S2-5: the mark used to be the last print alone, so
          one trade at a chosen price re-marked every account in the market. A
          midpoint cannot be moved by printing a trade; it moves only when
          someone *quotes*, and a quote that moves it is one anybody else can
          hit.
        * ``"last"`` - the last tape print alone, which is the previous
          behaviour, kept so a run can reproduce it.

        **The two-sided requirement is the load-bearing part**, not an edge
        case. `State_Helper.mid_price` falls back to whichever side is present,
        because the observation needs a positive number to normalise against.
        Doing that here would hand back the manipulation by another route: a
        lone resting bid far from the market would *be* the mark, so an agent
        could re-price every account by quoting a price nobody has traded at
        and cancelling it next step. Measured, before this fallback was
        narrowed: a 1-lot self-cross whose resting leg survived moved 1,000
        NAV even though self-match prevention had stopped the print. Falling
        back to the last trade instead means moving the mark takes a real
        two-sided market - and by the time one exists, moving the mid means
        posting a better quote that someone can lift.

        Read off `LOB.get_best_bid()` / `get_best_ask()` rather than through
        `State_Helper.mid_price()`, which is the same shape of chain over
        `agg_LOB_raw`. That snapshot is taken *before* the step's orders are
        processed, so at mark time it is one step stale; the book itself is
        not. Decimal throughout, because this is a price and it goes straight
        into the ledger.
        """
        best_bid = self.LOB.get_best_bid()
        best_ask = self.LOB.get_best_ask()

        if self.mark_price_source == "mid":
            if best_bid is not None and best_ask is not None:
                return (best_bid + best_ask) / 2

        if len(self.LOB.tape) > 0:
            return self.LOB.tape[-1].get('price')

        # No trade has ever printed, so nobody holds a position and the mark
        # cannot move anyone's NAV. A one-sided quote is as good an answer as
        # exists, and it keeps `mark_to_mkt` from being a no-op that leaves
        # `prev_nav` stale.
        if self.mark_price_source == "mid":
            if best_bid is not None:
                return best_bid
            if best_ask is not None:
                return best_ask

        return None

    def mark_to_mkt(self):
        """
        Mark every trader's account at `mark_price`.

        `last_price` keeps tracking the last *traded* price whatever the mark
        source is: it is the ghost-level anchor `Action_Helper._set_price`
        quotes around and the final fallback of `State_Helper.mid_price`, and
        both of those want "where did this market last actually trade".
        """
        if len(self.LOB.tape) > 0:
            self.last_price = float(self.LOB.tape[-1].get('price'))  # anchor

        mkt_price = self.mark_price()
        if mkt_price is None:
            return 0

        for trader in self.traders:
            trader.acc.mark_to_mkt(trader.ID, mkt_price)

        return 0

    def set_market_snapshot(self):
        """Record top of book and the spread for this step.

        The spread was previously computed nowhere durable: `state_helper`
        derives `log1p(spread_ticks)` for the observation and discards the raw
        number, so the single most-used market-quality metric never reached a
        log (docs/11 2.2).

        `None` rather than 0.0 when a side is empty. The observation needs a
        finite sentinel and uses 0.0 for "no two-sided market"; a log does not,
        and 0.0 there would be indistinguishable from a genuinely crossed-to-
        touching book - the ambiguity docs/29 S3-14 is about. `None` encodes as
        JSON null.
        """
        # Decimal, as the book already reports them: these are prices, and
        # prices stay Decimal until something serialises them (docs/11 1.8).
        self.best_bid = self.LOB.get_best_bid()
        self.best_ask = self.LOB.get_best_ask()
        if self.best_bid is not None and self.best_ask is not None:
            self.spread = self.best_ask - self.best_bid
        else:
            self.spread = None

        return 0

    def set_step_outputs(self, state_input):
        """
        Set outputs for each step.

        Arguments:
            state_input: The aggregated LOB after actions executions.

        Return:
            next_states, rewards, dones, infos
        """

        # Once per step, not once per trader: the book is the same for all of
        # them, and set_info reads it off self the way it already reads
        # last_price.
        self.set_market_snapshot()

        next_states, rewards, dones, infos = {}, {}, {}, {}
        # The episode's last step, when `terminal_valuation` says to value what is still open
        # against the book rather than at the mark. `t_step + 1` is the number of steps taken
        # including this one, the rule `EpisodeStatus.set_all_done` truncates on.
        last_step = self.t_step + 1 >= self.episode_horizon
        value_at_book = self.terminal_valuation == "liquidation" and last_step
        settle = self.terminal_valuation == "settlement" and last_step
        step_at_book = self.step_valuation == "liquidation"
        # Every agent's position against the book, valued together so that holders on one
        # side share it (`liquidation_sharing`).
        book_navs = None
        if value_at_book or (step_at_book and not last_step):
            book_navs = terminal_value.terminal_navs(
                self.LOB,
                self.agent_traders,
                self.terminal_haircut,
                self.taker_fee_bps,
                self.liquidation_sharing,
            )
        for trader in self.agent_traders:
            # A trader terminated on an earlier step is not scored again. It
            # still holds an account (the NAV-conservation check sums every
            # trader, live or not), it simply stops producing transitions -
            # see `EpisodeStatus.set_done` and docs/29 S2-4.
            if not self.is_live(trader):
                continue

            next_states = self.set_next_state(
                next_states, trader, state_input
            )  # dict of tuple of tuples
            nav = None
            if value_at_book:
                nav = book_navs[trader.ID]
            elif settle:
                nav = terminal_value.settlement_nav(trader, self.exogenous.value)
            prev = None
            if step_at_book:
                # Every step's nav_term is the change in the position's value against the
                # book; the last step still ends at the terminal value. The changes
                # telescope to the same episode total, so only the timing of the charge for
                # a position the book cannot absorb moves: it is felt while it is held.
                if nav is None and not last_step:
                    nav = book_navs[trader.ID]
                prev = self._step_nav.get(trader.ID, trader.acc.prev_nav)
                self._step_nav[trader.ID] = trader.acc.nav if nav is None else nav
            rewards = self.set_reward(rewards, trader, nav, prev)
            # After the reward, so the step on which an agent goes bankrupt
            # still carries the observation and reward of its terminal
            # transition, which is what a learner needs to bootstrap it.
            dones = self.set_done(dones, trader)
            infos = self.set_info(infos, trader)

            # Reset per-step counters after reward is calculated
            trader.acc.clear_step_counters()

        dones, truncateds = self.set_all_done(dones)

        return next_states, rewards, dones, truncateds, infos

    # ---- the components' entry points: what the env and its tests call by name ----

    def set_reward(self, rewards, trader, nav=None, prev=None):
        """Score the trader's step into `rewards` (see `RewardModel.set_reward`)."""
        return self.reward_model.set_reward(rewards, trader, nav, prev)

    def set_done(self, terminateds, trader):
        """Terminate the trader if it is broke (see `EpisodeStatus.set_done`)."""
        return self.episode_status.set_done(terminateds, trader, self)

    def is_live(self, trader) -> bool:
        """Whether the trader still takes part in the episode."""
        return self.episode_status.is_live(trader)

    def set_all_done(self, terminateds):
        """Complete `terminateds`, derive truncation, and narrow `agents` to the live ones."""
        terminateds, truncateds, self.agents = self.episode_status.set_all_done(
            terminateds, self.agents, len(self.agent_traders), self.t_step, self.episode_horizon
        )
        return terminateds, truncateds

    def set_info(self, infos, trader):
        """Fill the trader's `info` for the step (see `InfoBuilder.set_info`)."""
        return self.info_builder.set_info(
            infos,
            trader,
            mark=self.mark_price(),
            pass_agents=self.pass_agents,
            last_price=self.last_price,
            best_bid=self.best_bid,
            best_ask=self.best_ask,
            spread=self.spread,
            model_actions=self.model_actions,
        )

    def liquidate(self):
        """Run this step's liquidations (see `LiquidationEngine.liquidate`)."""
        return self.liquidation_engine.liquidate()

    # The print_* methods below keep their names - they are the render path,
    # called only from `_render` - but write to the logger at DEBUG rather than
    # to stdout. `render()` checks that DEBUG is enabled before calling any of
    # them, so the tabulate and DataFrame work here does not happen for output
    # that would be dropped.

    def print_table(self, msg, data):
        """
        Tabulate data for display.
        If data is a 1D numpy array holding a flat LOB snapshot, reshape the book
        block into a `book_rows`-column table headed by BOOK_ROW_ORDER, then
        log any trailing market-level scalars on their own line.
        """
        if isinstance(data, np.ndarray) and data.ndim == 1 and data.size >= self.obs_book_dim:
            book = data[: self.obs_book_dim]
            extras = data[self.obs_book_dim :]
            # shape (cells, rows): each row of the table is one level or one
            # tick offset, depending on `book_mode`.
            reshaped = book.reshape(len(self.obs_book_rows), self.obs_book_cells).T
            headers = list(self.obs_book_rows)
            logger.debug("%s %s", msg, tabulate(reshaped, headers=headers))
            if extras.size == self.extra_dim:
                logger.debug(
                    "log_mid = %.6f; log1p_spread_ticks = %.6f",
                    extras[0],
                    extras[1],
                )
        else:
            logger.debug("%s %s", msg, tabulate(data))
        return 0

    def print_order_in_book_all_seq(self, all_order_in_book):
        for act_seq_num, order_in_book in enumerate(all_order_in_book):
            if order_in_book is not None and order_in_book != []:
                logger.debug(
                    "order_in_book (act_seq_num): %s\n%s",
                    act_seq_num,
                    tabulate([order_in_book], headers="keys"),
                )

    def print_trades_all_seq(self, all_trades):
        for act_seq_num, trades in enumerate(all_trades):
            self._print_trades(act_seq_num, trades)

    def _print_trades(self, act_seq_num, trades):
        """
        Prints trades executed by the action in this sequence in this current t-step.

        Arguments:
            act_seq_num: The order in which the action is executed in this
                         shuffled sequence in this current t-step.

        Returns:
            str: The output string.
        """

        trade_list = []
        for i, trade in enumerate(trades):
            trade_dict = self._pack_trade_dict(i, trade)
            trade_list.append(trade_dict)

        df_trade_list = pd.DataFrame(trade_list)

        if df_trade_list.empty == True:
            str = ""
        else:
            str = "TRADES (act_seq_num): {}\n".format(act_seq_num) + df_trade_list.to_string()
            logger.debug(str)

        return str

    def _pack_trade_dict(self, i, trade):
        """
        Repack trade into 1 dim dict.

        Arguments:
            i: The sequence of all actions by all traders(agents) in current t-step
            trade: A dictionary with nested dicts.

        Returns:
            trade_dict: A dictionary.
        """

        trade_dict = {}

        trade_dict['seq_Trade_ID'] = (
            i  # seq means all actions by all traders(agents) in current t-step
        )

        trade_dict['timestamp'] = trade['timestamp']
        trade_dict['price'] = trade['price']
        trade_dict['size'] = trade['quantity']
        trade_dict['time'] = trade['time']

        counter_party_dict = trade['counter_party']
        trade_dict['counter_ID'] = counter_party_dict['ID']
        trade_dict['counter_side'] = counter_party_dict['side']
        trade_dict['counter_order_ID'] = counter_party_dict['order_id']
        trade_dict['counter_new_book_size'] = counter_party_dict['new_book_quantity']

        init_party_dict = trade['init_party']
        trade_dict['init_ID'] = init_party_dict['ID']
        trade_dict['init_side'] = init_party_dict['side']
        trade_dict['init_order_ID'] = init_party_dict['order_id']
        trade_dict['init_new_LOB_size'] = init_party_dict['new_book_quantity']

        return trade_dict

    def print_mark_to_mkt(self, msg):
        """
        Log mark_to_mkt info for all traders(agents).
        """

        rows = "\n".join(
            'ID: {}; profit: {}'.format(trader.ID, trader.acc.profit) for trader in self.traders
        )
        logger.debug("%s\n%s", msg, rows)

        return 0

    def print_accs(self, msg):
        """
        Print account info for all traders(agents).
        """

        acc = {}

        ID_list = []
        cash_list = []
        cash_on_hold_list = []
        position_val_list = []
        prev_nav_list = []
        nav_list = []
        net_position_list = []
        VWAP_list = []
        profit_list = []
        total_profit_list = []
        num_trades_list = []

        for trader in self.traders:
            ID_list.append(trader.acc.ID)
            cash_list.append(trader.acc.cash)
            cash_on_hold_list.append(trader.acc.cash_on_hold)
            position_val_list.append(trader.acc.position_val)
            prev_nav_list.append(trader.acc.prev_nav)
            nav_list.append(trader.acc.nav)
            net_position_list.append(trader.acc.net_position)
            VWAP_list.append(trader.acc.VWAP)
            profit_list.append(trader.acc.profit)
            total_profit_list.append(trader.acc.total_profit)
            num_trades_list.append(trader.acc.num_trades)

        acc['ID'] = ID_list
        acc['cash'] = cash_list
        acc['cash_on_hold'] = cash_on_hold_list
        acc['position_val'] = position_val_list
        acc['prev_nav'] = prev_nav_list
        acc['nav'] = nav_list
        acc['net_position'] = net_position_list
        acc['VWAP'] = VWAP_list
        acc['profit'] = profit_list
        acc['total_profit'] = total_profit_list
        acc['num_trades'] = num_trades_list

        logger.debug("%s %s", msg, tabulate(acc, headers="keys"))

        return 0

    def total_sys_profit(self):
        """
        Computes total profit of all traders.
        """

        sum = 0
        for trader in self.traders:
            sum += trader.acc.total_profit
        return sum

    def total_sys_nav(self):
        """
        Computes total NAV of all traders.
        """

        sum = 0
        for trader in self.traders:
            sum += trader.acc.nav
        return sum
