"""Input display for OBS: a tiny local web server (127.0.0.1 only).

Add a Browser Source in OBS with URL http://127.0.0.1:8765/ (width 520, height 260).
Background is transparent. Query options: ?raw=0 hides the raw (before) dot.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8765

PAGE = r"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Melee Tuner input</title>
<style>html,body{margin:0;background:transparent;overflow:hidden}canvas{display:block}</style></head>
<body><canvas id="c" width="520" height="260"></canvas><script>
const c=document.getElementById('c'),g=c.getContext('2d');
const showRaw=new URLSearchParams(location.search).get('raw')!=='0';
let s=null;
async function poll(){try{const r=await fetch('/state',{cache:'no-store'});s=await r.json();}catch(e){}
 setTimeout(poll,16);}
function gate(cx,cy,r,pts){g.beginPath();pts.forEach((p,i)=>{const x=cx+p[0]*r,y=cy-p[1]*r;i?g.lineTo(x,y):g.moveTo(x,y)});
 g.closePath();g.fillStyle='rgba(15,15,16,.88)';g.fill();g.strokeStyle='#525663';g.lineWidth=2;g.stroke();}
function stick(cx,cy,r,raw,out,col,pts){gate(cx,cy,r,pts);
 if(showRaw){g.strokeStyle='#e8843c';g.lineWidth=1.8;g.beginPath();g.arc(cx+raw[0]*r,cy-raw[1]*r,8,0,7);g.stroke();}
 g.fillStyle=col;g.beginPath();g.arc(cx+out[0]*r,cy-out[1]*r,6.5,0,7);g.fill();}
function btn(x,y,r,on,col,t){g.beginPath();g.arc(x,y,r,0,7);g.fillStyle=on?col:'rgba(15,15,16,.88)';g.fill();
 g.strokeStyle=col;g.lineWidth=1.8;g.stroke();g.fillStyle=on&&(t==='A'||t==='X'||t==='Y')?'#0f0f10':'#ededed';
 g.font='600 13px Segoe UI';g.textAlign='center';g.textBaseline='middle';g.fillText(t,x,y);}
function bar(x,y,w,v,col){g.fillStyle='rgba(15,15,16,.88)';g.fillRect(x,y,w,10);g.fillStyle=col;g.fillRect(x,y,w*v,10);}
function draw(){g.clearRect(0,0,c.width,c.height);if(s){const b=s.b;
 bar(20,10,150,s.lt,'#38d3e0');bar(350,10,150,s.rt,'#38d3e0');
 stick(95,140,75,s.raw,s.out,'#38d3e0',s.gate);stick(290,170,48,s.craw,s.cout,'#e0b441',s.gate);
 btn(430,150,24,b&0x1000,'#2ea86b','A');btn(385,195,17,b&0x2000,'#d9484f','B');
 btn(475,115,17,b&0x4000,'#8c919c','X');btn(430,95,17,b&0x8000,'#8c919c','Y');
 btn(370,110,13,b&0x0200,'#5965b8','Z');btn(200,60,10,b&0x0010,'#ededed','');}
 requestAnimationFrame(draw);}
poll();draw();
</script></body></html>"""


class InputDisplayServer:
    def __init__(self, get_state, port=PORT):
        self.get_state, self.port = get_state, port
        self.httpd = None

    def start(self):
        get_state = self.get_state

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path.startswith("/state"):
                    body, ctype = json.dumps(get_state()).encode(), "application/json"
                elif self.path == "/" or self.path.startswith("/?"):
                    body, ctype = PAGE.encode(), "text/html; charset=utf-8"
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", self.port), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None

    @property
    def running(self):
        return self.httpd is not None
