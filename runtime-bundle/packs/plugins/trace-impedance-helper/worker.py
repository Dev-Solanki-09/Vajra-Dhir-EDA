import json, math, sys
p=json.loads(sys.stdin.read() or '{}')
a=p.get('arguments') or {}
w=float(a.get('width_mm',0.34)); h=float(a.get('height_mm',0.21)); er=float(a.get('er',4.3))
z0=(87.0/math.sqrt(er+1.41))*math.log((5.98*h)/(0.8*w+0.035))
print(json.dumps({'ok':True,'z0_ohm':round(z0,2),'width_mm':w,'height_mm':h}))
