import json
import os
import time
import urllib.error
import urllib.request

base=os.getenv('ORION_URL','http://orion:1026')
headers={'Content-Type':'application/json','fiware-service':os.getenv('FIWARE_SERVICE','piscicultura'),'fiware-servicepath':os.getenv('FIWARE_SERVICEPATH','/tanque01')}
body={'description':'Historico WaterStation WS001 para Cygnus','subject':{'entities':[{'id':'urn:ngsi-ld:WaterStation:WS001','type':'WaterStation'}],'condition':{'attrs':['waterTemperature','oxygenLevel','phLevel','salinityLevel']}},'notification':{'http':{'url':'http://cygnus:5050/notify'},'attrs':['waterTemperature','oxygenLevel','phLevel','salinityLevel'],'attrsFormat':'normalized'}}
for attempt in range(45):
 try:
  req=urllib.request.Request(base+'/v2/subscriptions',data=json.dumps(body).encode(),headers=headers,method='POST')
  with urllib.request.urlopen(req,timeout=5) as resp:
   print('Subscription created:',resp.status,resp.headers.get('Location'),flush=True)
   break
 except urllib.error.HTTPError as e:
  print('Orion returned',e.code,e.read().decode(),flush=True)
  raise
 except OSError as e:
  print('Waiting for Orion:',e,flush=True)
  time.sleep(2)
else:
 raise SystemExit('Orion unavailable')
