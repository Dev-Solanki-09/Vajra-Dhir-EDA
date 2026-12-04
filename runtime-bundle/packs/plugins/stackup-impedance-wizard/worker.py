import json, math, sys
p=json.loads(sys.stdin.read() or '{}')
a=p.get('arguments') or {}
z0=float(a.get('target_z0_ohm',50.0)); h=float(a.get('height_mm',0.21)); er=float(a.get('er',4.3))
w=(5.98*h/math.exp(z0*math.sqrt(er+1.41)/87.0)-0.035)/0.8
print(json.dumps({'ok':True,'recommended_width_mm':round(max(0.09,w),3),'target_z0_ohm':z0}))
