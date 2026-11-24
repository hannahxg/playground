"""Conservative, selection-aware gain for unusually quiet field recordings."""
import math
import numpy as np


# This policy is also sent to the browser, so audition and Live use the same rule.
POLICY = dict(block_seconds=.1, quiet_db=-36.0, knee_db=6.0, target_db=-30.0,
              max_boost_db=30.0, ceiling=.88, silence_db=-100.0, relative_gate_db=-20.0)


def quiet_level(samples, rate, policy=POLICY):
    """Measure active 100 ms blocks; silence between events must not trigger gain."""
    data=np.asarray(samples,dtype='float64')
    if not data.size or not np.isfinite(data).all():
        raise ValueError('Cannot measure empty or invalid audio.')
    peak=float(np.max(np.abs(data)))
    energy=data*data
    if data.ndim==2:
        energy=energy.mean(axis=1)
    elif data.ndim!=1:
        raise ValueError('Use mono or frame-by-channel audio.')
    block=max(1,int(math.floor(float(rate)*policy['block_seconds']+.5)))
    offsets=np.arange(0,len(energy),block)
    sizes=np.minimum(block,len(energy)-offsets)
    powers=np.add.reduceat(energy,offsets)/sizes
    floor=10**(policy['silence_db']/10)
    gate=max(float(powers.max())*10**(policy['relative_gate_db']/10),floor)
    active=powers>=gate
    power=float(np.average(powers[active],weights=sizes[active])) if active.any() else 0.0
    db=10*math.log10(power) if power>0 else None
    boost=0.0
    if db is not None and db<policy['quiet_db'] and power>floor:
        amount=min(1.0,(policy['quiet_db']-db)/policy['knee_db'])
        knee=amount*amount*(3-2*amount)
        boost=min(policy['max_boost_db'],policy['target_db']-db)*knee
    wanted=10**(boost/20)
    headroom=max(1.0,policy['ceiling']/peak) if peak else 1.0
    gain=min(wanted,headroom)
    return dict(gain=gain,boost_db=20*math.log10(gain),active_db=db,peak=peak,
                headroom_limited=gain<wanted-1e-9)
