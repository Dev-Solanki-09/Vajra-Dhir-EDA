import json, sys
p=json.loads(sys.stdin.read() or '{}')
a=p.get('arguments') or {}
i=float(a.get('current_a',3.0)); l=float(a.get('length_m',1.0)); awg=int(a.get('awg',18))
r_per_m={16:0.0132,18:0.0210,20:0.0333,22:0.0529,24:0.0842}.get(awg,0.0210)
drop=round(2*l*r_per_m*i,3)
print(json.dumps({'ok':True,'awg':awg,'roundtrip_drop_v':drop,'pass_5pct_12v':drop<0.6}))
