import json, sys
p=json.loads(sys.stdin.read() or '{}')
a=p.get('arguments') or {}
ext=int(a.get('extended_parts',2)); u=float(a.get('unit_total_usd',12.4)); rate=float(a.get('inr_rate',84.5))
tot_usd=round(u+ext*3.0,2)
print(json.dumps({'ok':True,'total_usd':tot_usd,'total_inr':round(tot_usd*rate,2),'extended_fee_usd':ext*3.0}))
