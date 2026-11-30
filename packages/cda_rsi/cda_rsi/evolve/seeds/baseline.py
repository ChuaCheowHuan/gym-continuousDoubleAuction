"""The seed candidate: gym-CDA's training unchanged.

Every hook is optional. This file defines one that changes nothing, so the first generation's
proposals have a working example of the interface to edit.
"""

TRAIN_OVERRIDES = {}


def reward(agent_id, reward, obs, info):
    return reward
