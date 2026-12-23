"""`exogenous`: a hidden fundamental, settlement at it, and background traders (docs/31).

Off by default, when the env is the closed league market it always was: no trader is added
and nothing is drawn from the generator. On, the fundamental moves every step, unseen by the
agents and reported in their infos; noise and informed traders send market orders, market
makers quote around a price their inventory moves, and a replay trader can repost a recorded
book. Each background trader is an account after the agents, so every ledger path covers it
and NAV conservation still holds to the last digit.
"""

from decimal import Decimal

import numpy as np
import pytest

from gym_continuousDoubleAuction.config_loader import env_default
from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction.envs.exchg import exogenous
from gym_continuousDoubleAuction.envs.exchg.terminal_value import settlement_nav
from gym_continuousDoubleAuction.envs.settings import EnvSettings


def _act(category, price=0, offset=1, size=0.0):
    return {
        "category": np.int64(category),
        "order_slot": np.int64(0),
        "price": np.int64(price),
        "price_offset": np.int64(offset),
        "size": np.array([size], dtype=np.float32),
    }


PASS = _act(0)
# test_terminal_valuation's episode: agent_0 ends long 11 and agent_1 short 11, at 50.
SCRIPT = [
    {"agent_0": PASS, "agent_1": _act(6, 0, 1, 0.02)},
    {"agent_0": _act(1, size=0.2), "agent_1": PASS},
    {"agent_0": PASS, "agent_1": _act(2, 2, 1, 0.01)},
]

QUIET = {"noise_traders": {"count": 0}, "informed_traders": {"count": 0}}
NO_TRADERS = {**QUIET, "market_makers": {"count": 0}}


def _env(exo=None, **config):
    cfg = {"num_of_agents": 2, "max_step": 64, **config}
    if exo is not None:
        cfg["exogenous"] = {"enabled": True, **exo}
    return continuousDoubleAuctionEnv(cfg)


def _random_actions(env, rng):
    out = {}
    for agent in env.agents:
        space = env.action_spaces[agent]
        space.seed(int(rng.integers(2**31)))
        out[agent] = space.sample()
    return out


def _passive(env):
    return {agent: PASS for agent in env.agents}


def _total(env):
    return sum((Decimal(t.acc.nav) for t in env.traders), Decimal(0)) + env.fees_collected


def _start(env):
    return sum(Decimal(env.start_cash.get(t.ID, env.init_cash)) for t in env.traders)


class TestOff:
    def test_the_shipped_default_is_off(self):
        assert env_default("exogenous")["enabled"] is False
        assert EnvSettings.from_config({}).exogenous["enabled"] is False

    def test_no_trader_is_added_and_no_fundamental_reported(self):
        env = _env()
        _, infos = env.reset(seed=3)
        assert env.exogenous is None
        assert len(env.traders) == 2 and env.agent_traders == env.traders
        _, _, _, _, infos = env.step(_passive(env))
        assert "fundamental" not in infos["agent_0"]

    def test_it_draws_nothing_from_the_generator(self):
        a, b = _env(), continuousDoubleAuctionEnv({"num_of_agents": 2, "max_step": 64})
        a.reset(seed=4)
        b.reset(seed=4)
        assert a.np_random.integers(2**31) == b.np_random.integers(2**31)


class TestConfig:
    def test_a_partial_dict_is_laid_over_the_default(self):
        s = EnvSettings.from_config({"exogenous": {"enabled": True, "noise_traders": {"count": 5}}})
        assert s.exogenous["noise_traders"]["count"] == 5
        assert (
            s.exogenous["noise_traders"]["max_size"]
            == env_default("exogenous")["noise_traders"]["max_size"]
        )

    @pytest.mark.parametrize(
        "exo,match",
        [
            ({"bogus": 1}, "exogenous.bogus"),
            ({"noise_traders": {"cnt": 1}}, "exogenous.noise_traders.cnt"),
            ({"fundamental": {"process": "gbm"}}, "process"),
            ({"fundamental": {"jump_prob": 1.5}}, "jump_prob"),
            ({"noise_traders": {"count": -1}}, "count"),
            ({"market_makers": {"levels": 0}}, "levels"),
            ({"informed_traders": {"max_position": 0}}, "max_position"),
            ({"informed_traders": {"size_mode": "lognormal"}}, "size_mode"),
            ({"fundamental": {"process": "replay"}}, "replay.path"),
            ({"replay": {"start": "middle"}}, "start"),
            ({"enabled": "yes"}, "enabled"),
        ],
    )
    def test_bad_values_are_refused_by_name(self, exo, match):
        with pytest.raises(ValueError, match=match):
            continuousDoubleAuctionEnv({"num_of_agents": 2, "exogenous": exo})

    def test_settlement_needs_a_fundamental(self):
        with pytest.raises(ValueError, match="settlement"):
            continuousDoubleAuctionEnv({"num_of_agents": 2, "terminal_valuation": "settlement"})

    def test_training_config_reaches_the_env(self):
        from gym_continuousDoubleAuction.train.config import TrainConfig

        cfg = TrainConfig()
        assert cfg.exogenous == env_default("exogenous")
        env = continuousDoubleAuctionEnv({**cfg.env_config, "exogenous": {"enabled": True}})
        assert env.exogenous is not None


class TestBackgroundTraders:
    def test_they_follow_the_agents_and_only_agents_are_scored(self):
        env = _env({})
        obs, infos = env.reset(seed=0)
        exo = env_default("exogenous")
        n = sum(exo[k]["count"] for k in exogenous.KINDS)
        assert [t.ID for t in env.traders] == list(range(2 + n))
        assert env.num_background == n
        assert set(obs) == set(infos) == {"agent_0", "agent_1"}
        obs, rewards, term, trunc, infos = env.step(_passive(env))
        assert set(obs) == set(rewards) == set(infos) == {"agent_0", "agent_1"}
        assert set(term) == set(trunc) == {"agent_0", "agent_1", "__all__"}

    def test_the_spaces_do_not_change(self):
        off, on = _env(), _env({})
        assert off.observation_spaces == on.observation_spaces
        assert off.action_spaces == on.action_spaces

    def test_each_brings_its_own_cash(self):
        env = _env({})
        env.reset(seed=0)
        exo = env_default("exogenous")
        for seat in env.exogenous.seats:
            assert seat.trader.acc.nav == Decimal(exo[seat.kind]["cash"])

    def test_the_makers_quote_before_the_first_observation(self):
        env = _env(QUIET)
        env.reset(seed=1)
        mm = env_default("exogenous")["market_makers"]
        assert len(env.LOB.bids.prices) == len(env.LOB.asks.prices) == mm["levels"]
        assert env.LOB.get_best_ask() - env.LOB.get_best_bid() >= 2 * mm["half_spread_ticks"]

    @pytest.mark.parametrize("clearing", ["sequential", "batch"])
    def test_nav_is_conserved_on_every_step(self, clearing):
        env = _env({}, num_of_agents=3, step_clearing=clearing, maker_fee_bps=-1, taker_fee_bps=3)
        rng = np.random.default_rng(7)
        env.reset(seed=7)
        start = _start(env)
        traded = 0
        for _ in range(64):
            env.step(_random_actions(env, rng))
            assert _total(env) == start
            traded += sum(t.acc.num_trades for t in env.traders[3:])
        assert traded > 0

    def test_a_seed_repeats_the_episode(self):
        def run():
            env = _env({})
            rng = np.random.default_rng(0)
            env.reset(seed=11)
            path = [env.step(_random_actions(env, rng))[4]["agent_0"]["fundamental"]]
            for _ in range(30):
                path.append(env.step(_random_actions(env, rng))[4]["agent_0"]["fundamental"])
            return path, [t.acc.nav for t in env.traders]

        assert run() == run()

    def test_the_fundamental_does_not_depend_on_the_agents(self):
        def path(act):
            env = _env({})
            env.reset(seed=5)
            rng = np.random.default_rng(1)
            out = []
            for _ in range(40):
                out.append(env.step(act(env, rng))[4]["agent_0"]["fundamental"])
            return out

        assert path(lambda env, rng: _passive(env)) == path(_random_actions)

    def test_the_book_tracks_the_fundamental_and_the_informed_profit(self):
        # Agents pass, so the market is the background traders alone. The informed trader
        # sees the fundamental exactly; its settlement P&L, summed over episodes, is positive,
        # and the mid follows the fundamental.
        corr, informed = [], Decimal(0)
        for seed in range(8):
            env = _env(
                {"informed_traders": {"signal_noise_ticks": 0.0}},
                max_step=256,
                terminal_valuation="settlement",
            )
            env.reset(seed=seed)
            mids, values = [], []
            for _ in range(256):
                infos = env.step(_passive(env))[4]
                mids.append(float(env.mark_price()))
                values.append(infos["agent_0"]["fundamental"])
            corr.append(np.corrcoef(mids, values)[0, 1])
            for seat in env.exogenous.seats:
                if seat.kind == "informed_traders":
                    pnl = settlement_nav(seat.trader, env.exogenous.value)
                    informed += pnl - Decimal(env.start_cash[seat.trader.ID])
        assert np.mean(corr) > 0.5
        assert informed > 0


def _informed_sizes(size_mode, seeds=range(4), steps=128):
    """Every informed trade's size, and the fundamental path, with the agents passing."""
    sizes, paths = [], []
    for seed in seeds:
        env = _env({"informed_traders": {"max_size": 10, "size_mode": size_mode}}, max_step=steps)
        env.reset(seed=seed)
        seat = next(s for s in env.exogenous.seats if s.kind == "informed_traders")
        last, path = 0, []
        for _ in range(steps):
            path.append(env.step(_passive(env))[4]["agent_0"]["fundamental"])
            pos = int(seat.trader.acc.net_position)
            if pos != last:
                sizes.append(abs(pos - last))
            last = pos
        paths.append(path)
    return sizes, paths


class TestInformedSize:
    def test_max_sends_the_cap_when_the_touch_allows(self):
        sizes, _ = _informed_sizes("max")
        # The market makers' levels hold 20 a side, so a 10-lot cap is always filled whole.
        assert sizes and set(sizes) == {10}

    def test_uniform_draws_sizes_like_a_noise_trader(self):
        sizes, _ = _informed_sizes("uniform")
        assert sizes and min(sizes) >= 1 and max(sizes) <= 10
        assert len(set(sizes)) >= 5

    def test_uniform_leaves_the_fundamental_and_other_draws_alone(self):
        _, a = _informed_sizes("max")
        _, b = _informed_sizes("uniform")
        assert a == b


class TestSettlement:
    def _play(self, value):
        env = _env(
            {**NO_TRADERS, "fundamental": {"mean_reversion": 1.0, "volatility_ticks": 0.0}},
            max_step=len(SCRIPT),
            init_cash=10_000,
            initial_price_min=50,
            initial_price_max=50,
            terminal_valuation="settlement",
        )
        env.reset(seed=0)
        env.exogenous.anchor = value  # with full reversion and no noise, the value is this
        for actions in SCRIPT:
            _obs, rewards, _term, trunc, infos = env.step(actions)
        assert _term["__all__"] and not trunc["__all__"]  # the horizon terminates (#506)
        assert [t.acc.net_position for t in env.traders] == [11, -11]
        return env, infos

    def test_the_final_step_pays_positions_at_the_fundamental(self):
        env, infos = self._play(60.0)
        assert env.exogenous.value == 60.0
        # Long 11 marked at 50 and paid 60: +110 on 10,000. The short pays it.
        assert infos["agent_0"]["reward_terms"]["nav_term"] == pytest.approx(110 / 10_000)
        assert infos["agent_1"]["reward_terms"]["nav_term"] == pytest.approx(-110 / 10_000)
        # Nothing traded: the accounts and conservation are untouched.
        assert sum(t.acc.nav for t in env.traders) + env.fees_collected == 20_000

    def test_settlement_at_the_mark_is_the_mark(self):
        env, infos = self._play(50.0)
        for t in env.traders:
            assert settlement_nav(t, 50.0) == t.acc.nav
        assert infos["agent_0"]["reward_terms"]["nav_term"] == 0.0


class TestReplay:
    LEVELS = 3

    def _write(self, path, rows=120, empty_row=None):
        cols = [f"{s}_{k}_{i}" for s in ("bid", "ask") for k in ("px", "sz") for i in (1, 2, 3)]
        lines = ["timestamp," + ",".join(cols)]
        for t in range(rows):
            mid = 100 + (t % 10)
            vals = [mid - 0.5 - i for i in range(3)] + [2, 3, 4]
            vals += [mid + 0.5 + i for i in range(3)] + [2, 3, 4]
            cells = [str(v) for v in vals]
            if t == empty_row:
                cells = [""] * len(cells)
            lines.append(f"{t}," + ",".join(cells))
        path.write_text("\n".join(lines) + "\n")
        exogenous.load_frames.cache_clear()
        return str(path)

    def _env(self, path, **replay):
        return _env(
            {
                **NO_TRADERS,
                "fundamental": {"process": "replay"},
                "replay": {"path": path, "size_scale": 10, "start": "first", **replay},
            },
            max_step=50,
            tick_size=0.5,
            initial_price_min=1,
            terminal_valuation="settlement",
        )

    def test_the_reset_book_is_the_first_row(self, tmp_path):
        env = self._env(self._write(tmp_path / "b.csv"))
        _, infos = env.reset(seed=0)
        book = {
            "bid": {p: env.LOB.bids.get_price_list(p).volume for p in env.LOB.bids.prices},
            "ask": {p: env.LOB.asks.get_price_list(p).volume for p in env.LOB.asks.prices},
        }
        assert book == {
            "bid": {Decimal("99.5"): 20, Decimal("98.5"): 30, Decimal("97.5"): 40},
            "ask": {Decimal("100.5"): 20, Decimal("101.5"): 30, Decimal("102.5"): 40},
        }
        assert infos["agent_0"]["fundamental"] == 100.0
        assert env.last_price == 100.0

    def test_each_step_reposts_the_next_row(self, tmp_path):
        env = self._env(self._write(tmp_path / "b.csv"))
        env.reset(seed=0)
        for step in range(1, 13):
            infos = env.step(_passive(env))[4]
            mid = 100 + step % 10
            assert env.LOB.get_best_bid() == Decimal(str(mid - 0.5))
            assert infos["agent_0"]["fundamental"] == mid

    def test_prices_are_scaled_and_snapped_outwards(self, tmp_path):
        env = self._env(self._write(tmp_path / "b.csv"), price_scale=0.1)
        env.reset(seed=0)
        # 99.5 x 0.1 = 9.95 floors to 9.5 on the 0.5 grid; 100.5 x 0.1 = 10.05 ceils to 10.5.
        assert env.LOB.get_best_bid() == Decimal("9.5")
        assert env.LOB.get_best_ask() == Decimal("10.5")

    def test_agents_trade_against_it_and_nav_is_conserved(self, tmp_path):
        env = self._env(self._write(tmp_path / "b.csv"), start="random")
        rng = np.random.default_rng(2)
        env.reset(seed=2)
        start = _start(env)
        for _ in range(50):
            env.step(_random_actions(env, rng))
            assert _total(env) == start
        assert env.traders[-1].acc.num_trades > 0

    def test_a_random_start_leaves_room_for_the_episode(self, tmp_path):
        env = self._env(self._write(tmp_path / "b.csv", rows=60), start="random")
        for seed in range(20):
            env.reset(seed=seed)
            assert 0 <= env.exogenous.row0 <= 60 - 50 - 1

    def test_an_empty_row_is_refused_when_loaded(self, tmp_path):
        path = self._write(tmp_path / "b.csv", empty_row=7)
        with pytest.raises(ValueError, match="row 7"):
            self._env(path)

    def test_a_file_without_prices_is_refused(self, tmp_path):
        path = tmp_path / "b.csv"
        path.write_text("timestamp,mid\n0,1\n")
        exogenous.load_frames.cache_clear()
        with pytest.raises(ValueError, match="bid_px_1"):
            self._env(str(path))


class TestTrainingNavAudit:
    """The training callback's conservation check counts the background traders' accounts.

    Agents trade with background traders, so the agents' NAVs alone are not conserved: cash
    moves to and from accounts outside the league. A 16-seed training run with the market on
    stopped on iteration 1 with `NavConservationError` before this.
    """

    def _audit(self, env, fees_bps=0):
        from unittest.mock import MagicMock

        from gym_continuousDoubleAuction.test.test_nav_callback import (
            NAV_VIOLATIONS_METRIC,
            MockEpisode,
            _emitted,
        )
        from gym_continuousDoubleAuction.train.callbk.league_based_self_play_callback import (
            NAV_UNCHECKED_METRIC,
            SelfPlayCallback,
        )

        runner = MagicMock()
        runner.config.env_config = {
            "init_cash": env.init_cash,
            "num_of_agents": env.num_of_agents,
            "maker_fee_bps": fees_bps,
            "taker_fee_bps": fees_bps,
        }
        cb = SelfPlayCallback(
            num_trainable_policies=1, num_random_policies=1, episode_data_dir=None
        )
        metrics = MagicMock()
        info = {f"agent_{t.ID}": {"NAV": str(t.acc.nav)} for t in env.agent_traders}
        cb.on_episode_end(
            episode=MockEpisode("ep", info),
            env_runner=runner,
            metrics_logger=metrics,
            env=env,
            env_index=0,
            rl_module=None,
        )
        # A check that was skipped (accounts unreadable) proves nothing: it must not happen.
        assert _emitted(metrics, NAV_UNCHECKED_METRIC) is None
        return _emitted(metrics, NAV_VIOLATIONS_METRIC).args[1]

    @pytest.mark.parametrize("fees_bps", [0, 3])
    def test_an_intact_ledger_passes(self, fees_bps):
        env = _env({}, maker_fee_bps=fees_bps, taker_fee_bps=fees_bps)
        rng = np.random.default_rng(3)
        env.reset(seed=3)
        for _ in range(64):
            env.step(_random_actions(env, rng))
        assert sum(t.acc.num_trades for t in env.traders[2:]) > 0
        assert _total(env) == _start(env)
        assert self._audit(env, fees_bps) == 0.0

    def test_cash_created_in_a_background_account_is_caught(self):
        env = _env({})
        rng = np.random.default_rng(3)
        env.reset(seed=3)
        for _ in range(16):
            env.step(_random_actions(env, rng))
        env.traders[-1].acc.nav += 1
        assert self._audit(env) == 1.0
