from decimal import Decimal

import logging

import numpy as np

import gymnasium as gym

from ray.rllib.env.multi_agent_env import MultiAgentEnv

from .exchg.exchg_helper import Exchg_Helper
from .exchg.exogenous import ExogenousMarket
from .agent.trader import Trader
from .exchg.reward_helper import RewardModel
from .settings import EnvSettings
from ..config_loader import env_default
from ..logging_setup import get_logger

logger = get_logger(__name__)


# The exchange environment
class continuousDoubleAuctionEnv(Exchg_Helper, MultiAgentEnv):
    # `render_modes`, not the pre-gymnasium `render.modes`. The old key made
    # `gymnasium.make` warn on every construction - it looks for the new one
    # and reports what it found instead.
    #
    # A mutable class attribute is what gymnasium's `Env.metadata` is, and mypy
    # refuses a `ClassVar` override of it, so RUF012 is silenced rather than
    # annotated (issue #360).
    metadata = {'render_modes': ['human']}  # noqa: RUF012

    def __init__(self, config=None):
        # Handle config parameter for RLlib compatibility
        self.config = config or {}

        # Every key falls back to config/env_defaults.json when the caller omits
        # it. There are no literal defaults here: a training run supplies all of
        # them from train_config.json via TrainConfig.env_config, and a bare env
        # picks up the standalone defaults from the JSON. Read and validated in
        # one place, `EnvSettings` (issue #257).
        settings = EnvSettings.from_config(self.config)
        self.settings = settings
        self.num_of_agents = settings.num_of_agents
        init_cash = settings.init_cash
        self.maker_fee_bps = settings.maker_fee_bps
        self.taker_fee_bps = settings.taker_fee_bps
        self.allow_multiple_orders_per_level = settings.allow_multiple_orders_per_level
        self.max_step = settings.max_step
        # Episode horizon: fixed at max_step, or drawn per episode from
        # [max_step_min, max_step_max] at reset (docs/18 section 3.4). The
        # horizon the agent is shown through `time_left` is the latest
        # possible end, `time_left_horizon`, so a random draw stays unknown.
        self.episode_length_mode = settings.episode_length_mode
        self.max_step_min = settings.max_step_min
        self.max_step_max = settings.max_step_max
        self.time_left_horizon = settings.time_left_horizon
        # The horizon of the episode in progress; `reset` sets it.
        self.episode_horizon = self.time_left_horizon
        is_render = settings.is_render
        self.n_hist = settings.n_hist
        # Market rules redrawn at every reset, or {} for one market (docs/18
        # section 3.5). `market` is what the episode in progress drew.
        self.market_variety = dict(settings.market_variety)
        self.market = {}

        # Initialize parent classes
        super().__init__(
            reward_model=RewardModel(**settings.reward_kwargs()), **settings.helper_kwargs()
        )

        self.next_states = {}
        self.rewards = {}
        self.terminateds = {}  # Changed from dones
        self.truncateds = {}  # New in Ray 2.4
        self.episode_status.reset()
        self.infos = {}

        # step when actions by all traders are executed, not tick time
        # within a step, multiple trades(ticks) could happened
        self.t_step = 0
        # self.max_step = max_step

        self.is_render = is_render

        # list of agents or traders
        self.traders = [
            Trader(
                ID,
                init_cash,
                self.maker_fee_bps,
                self.taker_fee_bps,
                self.allow_multiple_orders_per_level,
            )
            for ID in range(0, self.num_of_agents)
        ]

        # The `exogenous` key (docs/31): a hidden fundamental and the traders that do not
        # learn. Off, nothing is built and `traders` holds the agents alone. On, each
        # background trader is a `Trader` after the agents in ID order, so every ledger
        # path (matching, counterparties, marks, liquidation, NAV conservation) covers it;
        # only the agents get observations, rewards and infos (`agent_traders`).
        self.exogenous = None
        if settings.exogenous["enabled"]:
            self.exogenous = ExogenousMarket(
                settings.exogenous,
                first_id=self.num_of_agents,
                fees=(self.maker_fee_bps, self.taker_fee_bps, self.allow_multiple_orders_per_level),
            )
            self.traders.extend(self.exogenous.traders)
            self.start_cash.update(self.exogenous.cash)
            self.num_background = len(self.exogenous.traders)

        # Agent IDs. `agents` / `possible_agents` are built from a sorted list
        # rather than from the set, because iteration order of a set of strings
        # is not stable across processes (PYTHONHASHSEED). RLlib zips these
        # against per-agent spaces on the EnvRunners, so an unstable order can
        # silently mismatch agents to spaces in a multi-process run.
        agent_ids = [f"agent_{i}" for i in range(self.num_of_agents)]
        self._agent_ids = set(agent_ids)
        self.agents = list(agent_ids)
        self.possible_agents = list(agent_ids)

        # Each snapshot is self.snapshot_dim floats (book_rows * k_rows book
        # features + extra_dim market scalars, all from
        # config/tunable_constants.json -> observation_layout, and set on the
        # instance by State_Helper); n_hist of them are stacked, then
        # self.private_dim per-agent floats are appended.
        #
        # The book prefix is shared - it is the same public order book for
        # every agent - and only the private tail differs. See
        # State_Helper.PRIVATE_FIELDS for what is in it and why: the reward is
        # f(nav, prev_nav, max_nav, ...) and none of that was observable, so
        # two agents holding opposite positions saw the byte-identical vector
        # and needed opposite actions (finding S1-2).
        #
        # NOTE: these are the *plural* attributes (`observation_spaces` /
        # `action_spaces`) that RLlib's new API stack reads. The singular
        # `observation_space` / `action_space` on MultiAgentEnv are marked
        # @OldAPIStack in Ray 2.56 and mean something different (the space of a
        # single agent, not a per-agent dict).
        #
        # Finite bounds, from `observation_bounds` in tunable_constants.json
        # via State_Helper (docs/29 S4-15): every feature is a ratio, a log or
        # a tanh with a known or measured range, and `set_next_state` clips to
        # these and counts what it clipped, so the Box is a true statement
        # about what the env emits rather than the `(-inf, inf)` it used to
        # declare, which disabled RLlib's space checks and observation filters.
        # Between the stack and the private block: the recent-trade block,
        # `trade_history` prints of TRADE_HISTORY_FIELDS (0 wide when off).
        width = self.n_hist * self.snapshot_dim + self.tape_dim + self.private_dim
        if self.obs_low.shape != (width,):
            raise ValueError(
                f"observation_bounds built {self.obs_low.shape[0]} floats but the "
                f"observation is {width}."
            )
        self.observation_spaces = {
            agent_id: gym.spaces.Box(low=self.obs_low, high=self.obs_high, dtype=np.float32)
            for agent_id in agent_ids
        }

        # Updated action space to use the new Compact Flat structure
        self.action_spaces = self.act_space(self.num_of_agents)

        # The SINGULAR spaces, which are a different thing from the plural pair
        # above and are what everything outside RLlib's new API stack reads.
        # RLlib marks them @OldAPIStack and defines them as the space of a
        # *single* agent, which is exactly what they are set to here - so
        # setting them disturbs nothing the new stack does.
        #
        # Leaving them as the `None` inherited from MultiAgentEnv is why the
        # entry point this project's own setup.py documents did not work:
        #
        #     gymnasium.make("continuousDoubleAuction-v0")
        #     TypeError: action space does not inherit from
        #     `gymnasium.spaces.Space`, actual type: <class 'NoneType'>
        #
        # `PassiveEnvChecker` reads the singular attributes and refuses None.
        # Nothing in the test suite or the CI packaging job exercised `make` -
        # both construct the class directly - so it stayed broken while every
        # job was green. See docs/29 S2-12.
        first_agent = agent_ids[0]
        self.observation_space = self.observation_spaces[first_agent]
        self.action_space = self.action_spaces[first_agent]

    def _cfg(self, key):
        """One env config value, falling back to `config/env_defaults.json`.

        Written as an explicit membership test rather than `dict.get(key,
        default)` so the fallback is only looked up when it is actually needed,
        and so a missing key raises from the loader - naming the file and the
        keys it does define - instead of resolving to a literal written here.
        """
        return self.config[key] if key in self.config else env_default(key)

    def get_action_space(self, agent_id):
        """Action space for a single agent (not the per-agent dict)."""
        return self.action_spaces[agent_id]

    def get_observation_space(self, agent_id):
        """Observation space for a single agent (not the per-agent dict)."""
        return self.observation_spaces[agent_id]

    @property
    def fees_collected(self):
        """The exchange's ledger: every fee the traders have paid this episode.

        Money is conserved with it counted: `sum(NAV) + fees_collected` equals
        the starting cash. A rebate makes an account's share negative, so the
        total can be smaller than the fees any one trader paid.
        """
        return sum((t.acc.fees_paid for t in self.traders), Decimal(0))

    # Updated reset method to return proper format for new API
    def reset(self, *, seed=None, options=None):
        # Call parent reset if it exists.
        #
        # This is what seeds `self.np_random`, gymnasium's per-env Generator,
        # and it is the only thing the `seed` argument does. It used to do
        # nothing observable, because every random draw in the env went to the
        # global `np.random` instead: the price anchor here, order sizes in
        # `_set_size`, and the queueing order in `rand_exec_seq`. All three now
        # read `self.np_random`, so `reset(seed=...)` means what the Gymnasium
        # API says it means (docs/29 S3-5).
        #
        # `seed=None` deliberately does not re-seed - the contract is that an
        # env which already has a generator keeps its stream across resets, so
        # consecutive episodes differ.
        #
        # Called unconditionally: `hasattr(super(), 'reset')` is always true for
        # an env deriving from gymnasium's, so the guard only hid a missing parent
        # if one ever stopped existing. `options` is handed on rather than dropped
        # (issue #247); this env defines none of its own.
        super().reset(seed=seed, options=options)

        # This episode's market, drawn before the book is built since the book
        # takes the matching rule. Off by default, when nothing is drawn and the
        # generator's stream is the same as without the key.
        self.market = self._draw_market()

        # A fresh book. The tick grid is not the book's concern: it keys
        # prices on whatever Decimal it is handed, and `Action_Helper.min_tick`
        # is what puts every quoted price on the configured grid.
        self.LOB = self.new_order_book()  # new limit order book, under the matching rule
        self.agg_LOB = {}
        self.agg_LOB_raw = {}
        self.agg_LOB_aft = {}

        self.next_states = {}
        self.rewards = {}
        self.terminateds = {}  # Changed from dones
        self.truncateds = {}  # New in Ray 2.4
        self.episode_status.reset()
        self.infos = {}

        # `set_all_done` narrows this to the agents still live, so a new
        # episode has to restore it. `possible_agents` is the fixed roster and
        # is never narrowed, which is the distinction RLlib draws between the
        # two.
        self.agents = list(self.possible_agents)

        self.seq_trades = []
        self.seq_order_in_book = []

        self.model_actions = None
        self.LOB_actions = None
        self.shuffled_actions = None

        self.t_step = 0
        self.liquidations = []

        # Establish initial price anchor, from the seeded generator.
        low = self._cfg("initial_price_min")
        high = self._cfg("initial_price_max")
        self.last_price = float(self.np_random.integers(low, high + 1))

        # The horizon of this episode. Drawn from the env's own generator so a
        # seeded reset reproduces it, like the price anchor above.
        if self.episode_length_mode == "random":
            self.episode_horizon = int(
                self.np_random.integers(self.max_step_min, self.max_step_max + 1)
            )
        else:
            self.episode_horizon = self.max_step

        self.reset_traders_acc()
        # The fundamental starts at the anchor (replay moves the anchor to the recording's
        # mid), and the makers' first quotes are in the book the reset observation shows.
        if self.exogenous is not None:
            self.exogenous.reset(self)

        # Return observations and info dict (new format)
        observations = self.reset_traders_agg_LOB()
        # print(f'reset (observations): {observations}')

        # The drawn horizon is reported once, here, and never in the
        # observation - `time_left` counts against `time_left_horizon`.
        infos = {
            agent_id: {"episode_horizon": self.episode_horizon} for agent_id in self._agent_ids
        }
        if self.market:
            for info in infos.values():
                info["market"] = dict(self.market)
        if self.exogenous is not None:
            for info in infos.values():
                info["fundamental"] = self.exogenous.value

        return observations, infos

    def _draw_market(self):
        """One value per `market_variety` key from the seeded generator, applied.

        Keys are drawn in `EnvSettings.MARKET_VARIETY_KEYS` order, so a seeded
        reset repeats its market whatever order the config listed them in. The
        matching rule takes effect when `reset` builds the book, the clearing
        mode on every step, and the fees on every account (`reset_acc` keeps an
        account's rates).
        """
        drawn = {}
        for key in EnvSettings.MARKET_VARIETY_KEYS:
            if key in self.market_variety:
                choices = self.market_variety[key]
                drawn[key] = choices[int(self.np_random.integers(len(choices)))]
        if "matching_rule" in drawn:
            self.matching_rule = drawn["matching_rule"]
        if "step_clearing" in drawn:
            self.step_clearing = drawn["step_clearing"]
        if "maker_fee_bps" in drawn or "taker_fee_bps" in drawn:
            self.maker_fee_bps = drawn.get("maker_fee_bps", self.maker_fee_bps)
            self.taker_fee_bps = drawn.get("taker_fee_bps", self.taker_fee_bps)
            for trader in self.traders:
                trader.acc.maker_fee_bps = Decimal(str(self.maker_fee_bps))
                trader.acc.taker_fee_bps = Decimal(str(self.taker_fee_bps))
        return drawn

    # Updated step method to return 5 values: obs, rewards, terminated, truncated, infos
    def step(self, actions):

        self.model_actions = actions
        # self.print_table("Model actions:\n", actions)

        self.next_states, self.rewards, self.terminateds, self.truncateds, self.infos = (
            {},
            {},
            {},
            {},
            {},
        )

        # The pre-action snapshot. `prep_next_state` took one after the last
        # step's orders, and nothing touches the book between then and now
        # except `set_done` pulling a bankrupt trader's orders - which marks
        # the snapshot stale. So it is rebuilt only then, or when the render
        # wants the "@ t-1" table; measured at 5.9% of a step otherwise
        # (docs/29 S4-11).
        if self._snapshot_stale or (self.is_render and logger.isEnabledFor(logging.DEBUG)):
            self.agg_LOB = self.set_agg_LOB()  # LOB state at t before processing LOB

        # print(actions)
        # {
        # 'agent_3': (np.int32(0), np.int32(3), array([0.7106466], dtype=float32), array([0.21718845], dtype=float32), np.int32(7)),
        # 'agent_1': (np.int32(2), np.int32(1), array([-0.37776113], dtype=float32), array([0.45237976], dtype=float32), np.int32(11)),
        # 'agent_0': (np.int32(2), np.int32(3), array([0.26284337], dtype=float32), array([0.6805017], dtype=float32), np.int32(4)),
        # 'agent_2': (np.int32(0), np.int32(0), array([0.45744383], dtype=float32), array([0.19705606], dtype=float32), np.int32(7))
        # }

        actions = self.set_actions(actions)  # format actions from nn output to be acceptable by LOB
        # The background traders: the fundamental moves, the makers requote, and the
        # takers' orders join the agents' in the shuffle below (docs/31).
        if self.exogenous is not None:
            actions = actions + self.exogenous.before_actions(self)
        self.LOB_actions = actions
        # self.print_table("Formatted actions acceptable by LOB:\n", actions)

        actions = self.rand_exec_seq(actions, None)  # randomized traders execution sequence
        self.shuffled_actions = actions
        # self.print_table("Shuffled action queueing sequence for LOB executions:\n", actions)

        self.seq_trades, self.seq_order_in_book = self.do_actions(actions)  # Begin processing LOB
        self.mark_to_mkt()  # mark to market
        # Close out anyone below maintenance margin, before the observation,
        # reward and info are built from the accounts (docs/04 section 8).
        self.liquidations = self.liquidate()
        # The peak is the best NAV a step ENDED on, set once the cascade is over.
        for trader in self.traders:
            trader.acc.update_peak()

        # after processing LOB
        state_input = self.prep_next_state()
        self.next_states, self.rewards, self.terminateds, self.truncateds, self.infos = (
            self.set_step_outputs(state_input)
        )
        # self.next_states, self.rewards, self.terminateds, self.truncateds, self.infos = self.set_step_outputs_new_api(state_input)

        if self.exogenous is not None:
            for info in self.infos.values():
                info["fundamental"] = self.exogenous.value

        self.render()
        self.t_step += 1

        # print(f'step: self.terminateds {self.terminateds}')
        # print(f'step: self.truncateds {self.truncateds}')

        # Return 5 values as required by new API
        return self.next_states, self.rewards, self.terminateds, self.truncateds, self.infos

    # render
    def render(self):
        # Two gates, not one. `is_render` is the caller's intent; the DEBUG
        # check is whether the output has anywhere to go. `_render` builds
        # tabulate tables and pandas DataFrames of the whole book, the tape and
        # every account, on every step - none of which is worth constructing
        # for a logger that will drop it.
        if self.is_render == True and logger.isEnabledFor(logging.DEBUG):
            # if self.t_step % 300 == 0:
            self._render()

    def _render(self):
        logger.debug(
            '*' * 50 + ' t_step = %s ' + '*' * 50,
            self.t_step,
        )

        self.print_table("Model actions:\n", self.model_actions)
        self.print_table("Formatted actions acceptable by LOB:\n", self.LOB_actions)
        self.print_table(
            "Shuffled action queueing sequence for LOB executions:\n", self.shuffled_actions
        )

        logger.debug(
            'rewards:\n%s\nterminateds:\n%s\ntruncateds:\n%s\ninfos:\n%s',
            self.rewards,
            self.terminateds,
            self.truncateds,
            self.infos,
        )

        self.print_table("\nagg LOB @ t-1\n", self.agg_LOB)
        self.print_table("\nagg LOB @ t\n", self.agg_LOB_aft)

        logger.debug('LOB:\n%s', self.LOB)  # the entire LOB, with tape

        # Read-only. This used to null `model_actions`, `LOB_actions` and
        # `shuffled_actions` and clear `seq_trades` / `seq_order_in_book`, so
        # toggling the render changed what the *next* step's info saw (docs/29
        # S4-7). Every one of those is reassigned at the top of `step()` and in
        # `do_actions`, so the clearing bought nothing but the side effect.
        self.print_trades_all_seq(self.seq_trades)
        self.print_order_in_book_all_seq(self.seq_order_in_book)

        # print("mark_to_mkt profit@t:")
        # self.mark_to_mkt() # mark to market
        self.print_mark_to_mkt("mark_to_mkt profit@t:")

        self.print_accs("\nAccounts:\n")
        logger.debug(
            'total_sys_profit = %s; total_sys_nav = %s',
            self.total_sys_profit(),
            self.total_sys_nav(),
        )

    def close(self):
        pass
