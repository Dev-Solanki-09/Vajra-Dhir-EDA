import json, math, sys
p=json.loads(sys.stdin.read() or '{}')
a=p.get('arguments') or {}
f=float(a.get('freq_mhz',2440.0))*1e6; zl=float(a.get('z_load_ohm',35.0)); q=2.0
w=2*math.pi*f; x_l=(50.0*q)/(1+q*q)
print(json.dumps({'ok':True,'freq_mhz':f/1e6,'series_l_nh':round((x_l/w)*1e9,2),'shunt_c_pf':round((q/(50.0*w))*1e12,2),'z_load_ohm':zl}))
