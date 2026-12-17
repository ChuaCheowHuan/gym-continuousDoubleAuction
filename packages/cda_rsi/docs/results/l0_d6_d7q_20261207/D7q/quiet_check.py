import numpy as np
from cda_rsi.l0 import arms, activity, config
from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import continuousDoubleAuctionEnv
from gym_continuousDoubleAuction.train.cli import _parse_args

meta = config.prepare("D7q", "/tmp/smoke/out", steps=4096)
base = dict(_parse_args(config.train_args(meta, 0, "/tmp/smoke/x")).env_config)
base["max_step"] = 256
priv = activity.private_dim()


def run(env_over, active, eps=4):
    out = []
    for ep in range(eps):
        env = continuousDoubleAuctionEnv(arms.merge(base, env_over))
        obs, _ = env.reset(seed=ep)
        sp = env.action_spaces["agent_0"]
        sp.seed(ep)
        quiet = n = 0
        rates = []
        while True:
            acts = {}
            for a in env.agents:
                act = sp.sample()
                if a not in active:
                    act["category"] = 0
                acts[a] = act
            obs, r, term, tr, _ = env.step(acts)
            if "agent_0" in obs:
                rt = activity.rate(obs["agent_0"], 16, 32, priv)
                rates.append(rt)
                quiet += rt < 2.0
                n += 1
            if term["__all__"] or tr.get("__all__"):
                break
        out.append((quiet / n, float(np.mean(rates[32:]))))
    return np.mean([o[0] for o in out]), np.mean([o[1] for o in out])


print("action space:", continuousDoubleAuctionEnv(base).action_spaces["agent_0"])
for reg in arms.regime_mix(step_charge=True):
    fund = (reg["env"].get("exogenous") or {}).get("enabled")
    res = {
        k: run(reg["env"], act)
        for k, act in [
            ("all4", {"agent_0", "agent_1", "agent_2", "agent_3"}),
            ("others3_me_idle", {"agent_1", "agent_2", "agent_3"}),
            ("me_only", {"agent_0"}),
        ]
    }
    print(
        reg["name"],
        "fund" if fund else "noinfo",
        {k: (round(v[0], 2), round(v[1], 2)) for k, v in res.items()},
        flush=True,
    )
