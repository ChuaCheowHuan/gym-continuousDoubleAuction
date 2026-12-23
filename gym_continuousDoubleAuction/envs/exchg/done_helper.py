from typing import Dict, List, Set, Tuple

from .venue import Venue


class EpisodeStatus(object):
    """Which traders are out of the episode, and whether the episode is over (issue #152).

    Was `Done_Helper`, a mixin that read the env's `LOB`, `agents`, `traders`, `t_step` and
    `episode_horizon` off `self`. It owns `done_set` now and is handed the rest.
    """

    def __init__(self) -> None:
        self.done_set: Set[str] = set()

    def reset(self) -> None:
        """A new episode: nobody is out."""
        self.done_set = set()

    def set_done(self, terminateds: Dict[str, bool], trader, venue: Venue) -> Dict[str, bool]:
        """
        When trader is broke (NAV <= 0), he's done ;)

        Records the agent in `done_set` AND marks it terminated. The two used
        to be separate: this recorded bankruptcy and `set_all_done` then
        rebuilt the whole dictionary as all-`False`, so `terminateds[agent]`
        was `False` for every agent on every step no matter what `done_set`
        held. A bankrupt agent kept emitting transitions, kept accruing reward,
        and kept resting executable orders - and its module return, which is
        what champion promotion reads, was then dominated by a constant
        unrelated to its policy. That is docs/29 S2-4.

        Termination is decided and applied in the same call, which is also what
        settles the `done_set`-is-monotone worry: an agent is terminated at the
        moment its NAV is non-positive, so there is no later step at which a
        recovered agent could be terminated on a stale record. Once out it
        stays out for the episode, which is what RLlib's contract requires -
        an agent that has reported `terminated` must not reappear.

        Arguments:
            terminateds: A dictionary.
            trader: A trader object.

        Returns:
            terminateds: A dictionary.
        """
        agent = f'agent_{trader.ID}'
        if trader.acc.nav <= 0 and agent not in self.done_set:
            self.done_set.add(agent)  # done_set is a set
            terminateds[agent] = True
            # Its orders outlive it otherwise - see the docstring.
            if trader.cancel_all_orders(venue.LOB):
                # The post-action snapshot predates this; the next step must
                # rebuild its pre-action view rather than reuse it.
                venue.invalidate_snapshot()

        return terminateds

    def is_live(self, trader) -> bool:
        """Whether this trader still takes part in the episode.

        `set_step_outputs` asks before building an agent's observation, reward
        and info, so a terminated agent stops being scored rather than merely
        being flagged.
        """
        return f'agent_{trader.ID}' not in self.done_set

    def set_all_done(
        self,
        terminateds: Dict[str, bool],
        agents: List[str],
        num_traders: int,
        t_step: int,
        episode_horizon: int,
    ) -> Tuple[Dict[str, bool], Dict[str, bool], List[str]]:
        """
        Complete the per-agent `terminateds` and derive the two `__all__` keys.

        Args:
            terminateds (dict): Per-agent flags, already carrying `True` for
                any agent `set_done` terminated on this step.
            agents: The agents active going into this step.
            num_traders: How many traders there are, live or not.
            t_step: Index of the step being completed.
            episode_horizon: Steps in this episode.

        Returns:
            (dict, dict, list): `terminateds`, `truncateds`, and the agents still active.
        """
        # Fill in the agents still live, without disturbing the `True`s
        # `set_done` put here - overwriting them is what made this a no-op.
        # Agents terminated on an *earlier* step are omitted entirely: RLlib
        # expects a terminated agent to stop appearing, and re-reporting it
        # would send a second terminal transition for the same agent.
        for agent in agents:
            terminateds.setdefault(agent, False)
        truncateds = {agent: False for agent in terminateds}

        # The *currently active* set, as distinct from `possible_agents`. RLlib's
        # MultiAgentEnv draws that distinction and this env never used to update either.
        agents = [agent for agent in agents if agent not in self.done_set]

        # Check if all traders are done
        all_agents_done = len(self.done_set) == num_traders

        # Check if max step has been reached.
        #
        # `t_step` is the 0-based index of the step being completed right now:
        # `step()` increments it *after* this runs, so the number of steps the
        # episode has taken is `t_step + 1`. Written that way rather than as a
        # comparison against `max_step - 1`, which is what made this off by one
        # - `t_step > max_step - 1` first held at `t_step == max_step`, i.e. on
        # the (max_step + 1)-th step, so every episode ran one step long and
        # TrainConfig.train_batch_size (`max_step * num_episodes_per_iter`)
        # understated the batch by one step per episode.
        # `episode_horizon`, not `max_step`: the two agree in the fixed
        # mode and differ when the horizon was drawn at reset.
        episode_timed_out = t_step + 1 >= episode_horizon

        # The horizon is a true end, not a truncation (issue #506): the terminal valuation is
        # taken on this step and no state follows it, so every agent still in the episode is
        # terminated. Reported as a truncation, it made PPO bootstrap the last step from the
        # value of an observation no agent ever acts on. `truncateds` is never set by the env;
        # RLlib truncates only where its own sampling stops.
        if episode_timed_out:
            for agent in terminateds:
                terminateds[agent] = True
            agents = []

        terminateds["__all__"] = bool(all_agents_done or episode_timed_out)
        truncateds["__all__"] = False

        return terminateds, truncateds, agents
