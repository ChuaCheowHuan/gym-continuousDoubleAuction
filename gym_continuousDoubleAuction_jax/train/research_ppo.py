"""The research market's PPO settings on the JAX trainer (Phase 7h): `cda_selfplay`'s `config/ppo.json` laid over `ppo.PPOConfig` and the network shape.

`config/tunable_constants.json` -> `jax_research_ppo` holds them (rule 1). The trainer is the Phase 5 one (`trainer.init` and `trainer.iteration`), not the research
market's own loop, so the settings that have the same name act the same way and the rest are what this trainer does (register entry 66).
"""

from .. import config_loader
from . import ppo
from .model import model_handler as mh


def settings() -> dict:
    return {
        k: v
        for k, v in config_loader.constants("jax_research_ppo").items()
        if not k.startswith("_")
    }


def ppo_config(train_batch_size: int, **override) -> ppo.PPOConfig:
    """The PPO settings of the research loop for iterations of `train_batch_size` samples of the trained module: `minibatches` minibatches an epoch, a
    constant entropy bonus, no KL penalty, the gradient clipped at `max_grad_norm`."""
    g = settings()
    values = dict(
        gamma=float(g["gamma"]),
        lambda_=float(g["gae_lambda"]),
        lr=float(g["lr"]),
        num_epochs=int(g["epochs"]),
        minibatch_size=max(1, int(train_batch_size) // int(g["minibatches"])),
        entropy_coeff=float(g["ent_coef"]),
        entropy_coeff_final=float(g["ent_coef"]),
        clip_param=float(g["clip"]),
        vf_clip_param=float(g["vf_clip"]),
        vf_loss_coeff=float(g["vf_coef"]),
        use_kl_loss=False,
        grad_clip=float(g["max_grad_norm"]),
    )
    values.update(override)
    return ppo.from_config(train_batch_size, **values)


def model_config(env) -> mh.ModelConfig:
    """Separate policy and value networks of two `activation` layers of `hidden` units, with the env's action heads."""
    g = settings()
    h = int(g["hidden"])
    return mh.model_config(
        env.obs_dim,
        fcnet_hiddens=[h, h],
        fcnet_activation=g["activation"],
        vf_share_layers=False,
        sizes=env.action_heads,
        kind=env.action_kind,
    )
