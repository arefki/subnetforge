"""Fetch the pinned public testnet snapshot used by live validation.

Optional and read-only: requires ``bittensor==11.3.11``, creates no wallet,
and sends no transaction.  The core package and tests never import this file.
Usage: python examples/fetch_testnet_snapshot.py [output.json]
"""
import datetime, json, sys, time
import bittensor as bt

CASES = [(597,8661794),(259,8661607),(611,8661624),(692,8661658),(504,8661561)]
s = bt.Subtensor("test"); M = bt.storage.SubtensorModule
out = {"network":"test","endpoint":s.endpoint,"sdk":"bittensor 11.3.11",
 "fetched_at_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),
 "current_block":s.block,"subnets":[],
 "selection":"Pinned recent testnet epochs chosen after a read-only scan for nonzero incentive; includes one rich single-validator row, one Yuma2 row, and disagreeing active-validator rows. Inputs are epoch_block-1, outputs epoch_block."}
for net,last in CASES:
    rec={"netuid":net,"epoch_block":last,"input_block":last-1}
    for label,blk in [("before",last-1),("after",last)]:
        snap=s.at(blk); mg=snap.subnets.metagraph(netuid=net); rec["name"]=mg.name
        d={"block":blk,"tempo":mg.tempo,"last_step":mg.last_step}
        if label=="before":
            d["neurons"]=[{"uid":n.uid,"active":n.active,"validator_permit":n.validator_permit,
              "last_update":n.last_update,"alpha_stake_raw":mg.raw["alpha_stake"][i],
              "tao_stake_raw":mg.raw["tao_stake"][i],"total_stake_raw":mg.raw["total_stake"][i],
              "emission_raw":mg.raw["emission"][i]} for i,n in enumerate(mg)]
        for key,item in [("incentive_u16",M.Incentive),("consensus_u16",M.Consensus),
          ("dividends_u16",M.Dividends),("validator_trust_u16",M.ValidatorTrust),
          ("stake_weight_u16",M.StakeWeight)]:
            d[key]=snap.query(item,[net]); time.sleep(.3)
        if label=="before":
            d["weights_u16"]={str(k):[[int(a),int(b)] for a,b in v] for k,v in snap.query_map(M.Weights,[net]) if v}
        d["bonds_u16"]={str(k):[[int(a),int(b)] for a,b in v] for k,v in snap.query_map(M.Bonds,[net]) if v}
        rec[label]=d; time.sleep(1)
    snap=s.at(last-1)
    rec["hyperparameters_raw"]=snap.read("subnet_hyperparameters",netuid=net)
    rec["bonds_penalty_raw"]=snap.query(M.BondsPenalty,[net])
    rec["miner_burned_bits"]=snap.query(M.MinerBurned,[net])["bits"]
    rec["recycle_or_burn"]=snap.query(M.RecycleOrBurn,[net])
    owner=snap.query(M.SubnetOwnerHotkey,[net])  # compared locally, never stored
    rec["owner_uid"]=next((k for k,v in snap.query_map(M.Keys,[net]) if v==owner),None)
    rec["block_at_registration"]=[snap.query(M.BlockAtRegistration,[net,u]) for u in range(len(rec["before"]["neurons"]))]
    rec["last_yuma_step_block"]=snap.query(M.LastYumaStepBlock,[net])
    rec["stake_threshold_raw"]=snap.query(M.StakeThreshold,[])
    after=s.at(last)
    rec["mechanism_count"]=after.query(M.MechanismCountCurrent,[net])
    rec["mechanism_emission_split_u16"]=after.query(M.MechanismEmissionSplit,[net])
    rec["after"]["consensus_mechanism_u16"]=after.query(M.ConsensusByMechanism,[net])
    out["subnets"].append(rec)
json.dump(out,open(sys.argv[1] if len(sys.argv)>1 else "testnet-snapshot.json","w"),indent=2)
