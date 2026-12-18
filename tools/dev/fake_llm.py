"""A stand-in for LM Studio on 127.0.0.1:1234, for testing the Forecast workspace without a real model.

Run:  python tools/dev/fake_llm.py   then in Sibyl Suite: Forecast > Settings, server http://127.0.0.1:1234/v1.
It answers /v1/models and /v1/chat/completions with canned JSON that matches the schemas in sibyl/forecast/engine.py.
"""
import json, http.server, datetime, random
d=lambda n:(datetime.date.today()+datetime.timedelta(days=n)).isoformat()
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def _send(self,obj):
        b=json.dumps(obj).encode(); self.send_response(200); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self): self._send({"data":[{"id":"test-instruct-7b"}]})
    def do_POST(self):
        req=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        sch=req.get("response_format",{}).get("json_schema",{}).get("schema",{})
        props=sch.get("properties",{})
        if "premortem" in props:
            ans={"title":"Storm season strains relief networks","summary":"Several regions face overlapping hazards. Funding gaps limit response.","drivers":["El Niño fading","Aid budgets cut","Urban exposure"],
              "scenarios":[{"label":"Contained","description":"Hazards stay regional; aid copes.","adverse":False,"severity":2,"probability":45},
                           {"label":"Strained","description":"Two major events overlap; appeals underfunded.","adverse":True,"severity":3,"probability":35},
                           {"label":"Cascading","description":"A major disaster triggers displacement and disease outbreaks.","adverse":True,"severity":5,"probability":20}],
              "signposts":[{"question":"Will GDACS issue a Red alert for a tropical cyclone?","criteria":"GDACS lists a Red alert","deadline":d(40),"adverse":True,"severity":4,"probability":30},
                           {"question":"Will the UN flash appeal reach 50% funding?","criteria":"OCHA FTS shows ≥50%","deadline":d(60),"adverse":False,"severity":2,"probability":40},
                           {"question":"Will a cholera outbreak be declared in a displacement camp?","criteria":"WHO DON report","deadline":d(75),"adverse":True,"severity":4,"probability":25},
                           {"question":"Will a magnitude 7+ earthquake cause 100+ deaths?","criteria":"USGS PAGER red","deadline":d(85),"adverse":True,"severity":5,"probability":15}],
              "premortem":"If 'Contained' is wrong it will be because funding cuts reduced early warning capacity."}
        elif "scenarios" in props:
            ans={"scenarios":[40+random.randint(-5,5),35,25],"signposts":[25,45,30,12]}
        elif "probability" in props:
            ans={"probability":random.randint(20,40),"rationale":"Base rate of similar events is about 30% per quarter.","adverse":True,"severity":3}
        else:
            ans=None
        content=json.dumps(ans) if ans is not None else "## Briefing\nThings happened."
        self._send({"model":"test-instruct-7b","choices":[{"message":{"content":content},"finish_reason":"stop"}]})
http.server.ThreadingHTTPServer(("127.0.0.1",1234),H).serve_forever()
