from pathlib import Path
import sys,json,jax,numpy as np
sys.path.insert(0,'.')
from cda_selfplay import config,ppo,stage2
plan=json.loads(Path('docs/stage2_plan.json').read_text())
cfg=stage2.phase_config(plan['curriculum']['phases'][-1], random_order_prob_max=0)
assert cfg.paired_offset==0
init,_,act=ppo.make(cfg,config.load_ppo())
like=init(jax.random.PRNGKey(0))
d=Path('../../../runs/stage2-option-g/out/seed_1')
params=stage2._load_ckpt(str(d/'ckpt'),like.params,like.opt_state)['params']
ref=json.loads((d/'result.json').read_text())['final']
rep=stage2.final_eval(cfg,act,stage2._to_jnp(params),jax.random.PRNGKey(1000001),64)
for k in ('completion','cost','trade_floor_median_rate','learner_pnl_mean'):
 print(k,rep[k],ref[k])
 np.testing.assert_allclose(rep[k],ref[k])
