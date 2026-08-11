import json
import math
import os
import secrets
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

PORT = int(os.getenv("PORT", "8080"))
ADMIN_KEY = os.environ["ADMIN_KEY"]
TMAP_KEY = os.environ["TMAP_KEY"]
PUBLIC_BASE_URL = os.environ["PUBLIC_BASE_URL"].rstrip("/")
TTL_SECONDS = int(os.getenv("SESSION_TTL_SECONDS", "7200"))
TRACK_MIN_DISTANCE_METERS = 10
TRACK_MIN_INTERVAL_SECONDS = 5
TRACK_MAX_POINTS = 3000

state_lock = threading.Lock()
session = {
    "token": None,
    "expires_at": 0,
    "active": False,
    "location": None,
    "eta_minutes": None,
    "track": [],
}


def session_valid(token):
    return session["active"] and session["token"] == token and time.time() < session["expires_at"]


def distance_meters(first, second):
    """Return the approximate distance between two WGS84 points."""
    radius = 6371000
    lat1 = math.radians(first["latitude"])
    lat2 = math.radians(second["latitude"])
    delta_lat = lat2 - lat1
    delta_lng = math.radians(second["longitude"] - first["longitude"])
    value = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lng / 2) ** 2
    )
    return 2 * radius * math.atan2(math.sqrt(value), math.sqrt(1 - value))


def add_track_point(location):
    track = session["track"]
    now = time.time()
    point = {
        "latitude": location["latitude"],
        "longitude": location["longitude"],
        "recorded_at": now,
    }

    if track:
        previous = track[-1]
        elapsed = now - previous["recorded_at"]
        if (
            distance_meters(previous, point) < TRACK_MIN_DISTANCE_METERS
            and elapsed < TRACK_MIN_INTERVAL_SECONDS
        ):
            return

    if len(track) >= TRACK_MAX_POINTS:
        session["track"] = track[::2]
        track = session["track"]
    track.append(point)


def html_page(token):
    escaped_token = json.dumps(token)
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Tesla 实时位置</title>
<style>html,body,#map{{height:100%;margin:0;font-family:Arial,"Microsoft YaHei",sans-serif}}#panel{{position:absolute;z-index:2;top:14px;left:14px;right:14px;background:#fff;padding:12px 14px;border-radius:10px;border:1px solid #ddd;color:#222}}#title{{font-size:16px;font-weight:600;line-height:1.3}}#meta{{font-size:13px;color:#555;margin-top:6px;line-height:1.45}}@media(max-width:600px){{#panel{{top:10px;left:10px;right:80px;padding:10px 12px;border-radius:8px}}#title{{font-size:15px}}#meta{{font-size:12px;margin-top:4px}}}}</style>
<script src="https://map.qq.com/api/gljs?v=1.exp&key={TMAP_KEY}"></script></head>
<body><div id="panel"><div id="title">正在获取车辆位置</div><div id="meta">请稍候…</div></div><div id="map"></div>
<script>
const token={escaped_token};
let map, marker, route;
function outOfChina(lng,lat){{return lng<72.004||lng>137.8347||lat<0.8293||lat>55.8271}}
function transformLat(x,y){{let r=-100+2*x+3*y+.2*y*y+.1*x*y+.2*Math.sqrt(Math.abs(x));r+=(20*Math.sin(6*x*Math.PI)+20*Math.sin(2*x*Math.PI))*2/3;r+=(20*Math.sin(y*Math.PI)+40*Math.sin(y/3*Math.PI))*2/3;r+=(160*Math.sin(y/12*Math.PI)+320*Math.sin(y*Math.PI/30))*2/3;return r}}
function transformLng(x,y){{let r=300+x+2*y+.1*x*x+.1*x*y+.1*Math.sqrt(Math.abs(x));r+=(20*Math.sin(6*x*Math.PI)+20*Math.sin(2*x*Math.PI))*2/3;r+=(20*Math.sin(x*Math.PI)+40*Math.sin(x/3*Math.PI))*2/3;r+=(150*Math.sin(x/12*Math.PI)+300*Math.sin(x*Math.PI/30))*2/3;return r}}
function wgsToGcj(lng,lat){{if(outOfChina(lng,lat))return [lng,lat];const a=6378245,ee=.00669342162296594323;let dlat=transformLat(lng-105,lat-35),dlng=transformLng(lng-105,lat-35),rad=lat/180*Math.PI,magic=1-ee*Math.sin(rad)**2,s=Math.sqrt(magic);dlat=dlat*180/((a*(1-ee))/(magic*s)*Math.PI);dlng=dlng*180/(a/s*Math.cos(rad)*Math.PI);return [lng+dlng,lat+dlat]}}
function init(lng,lat){{const p=new TMap.LatLng(lat,lng);map=new TMap.Map("map",{{center:p,zoom:15}});marker=new TMap.MultiMarker({{map,styles:{{car:new TMap.MarkerStyle({{width:28,height:36,anchor:{{x:14,y:30}},content:"<div style='width:28px;height:28px;border-radius:50%;background:#185FA5;color:white;text-align:center;line-height:28px;font-size:15px'>车</div>"}})}},geometries:[{{id:"car",styleId:"car",position:p}}]}});route=new TMap.MultiPolyline({{map,styles:{{travelled:new TMap.PolylineStyle({{color:"#D9363E",width:6,borderWidth:2,borderColor:"#FFFFFF",lineCap:"round"}})}}}})}}
function updateTrack(track){{if(!route)return;const paths=(track||[]).map(point=>{{const [lng,lat]=wgsToGcj(point.longitude,point.latitude);return new TMap.LatLng(lat,lng)}});route.setGeometries(paths.length>1?[{{id:"track",styleId:"travelled",paths}}]:[])}}
function etaText(eta){{return Number.isFinite(eta)&&eta>=0?`　预计剩余：约 ${{Math.ceil(eta)}} 分钟`:""}}
async function refresh(){{try{{const r=await fetch(`/api/public/${{encodeURIComponent(token)}}`,{{cache:"no-store"}});const d=await r.json();if(!r.ok||!d.active){{document.getElementById("title").textContent="本次位置共享已结束";document.getElementById("meta").textContent=d.message||"链接已失效或已到达目的地";return}}if(!d.location){{document.getElementById("title").textContent="正在等待车辆位置";document.getElementById("meta").textContent="车辆坐标尚未同步";return}}const [lng,lat]=wgsToGcj(d.location.longitude,d.location.latitude);if(!map)init(lng,lat);else{{marker.updateGeometries([{{id:"car",styleId:"car",position:new TMap.LatLng(lat,lng)}}]);map.setCenter(new TMap.LatLng(lat,lng))}}updateTrack(d.track);document.getElementById("title").textContent="Tesla Model 3 实时位置";document.getElementById("meta").textContent=`最后更新：${{d.location.updated_at}}　状态：${{d.location.state||"未知"}}${{etaText(d.eta_minutes)}}`}}catch(e){{document.getElementById("title").textContent="暂时无法更新位置";document.getElementById("meta").textContent="将在 10 秒后重试"}}}}
refresh();setInterval(refresh,10000);
</script></body></html>'''


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args), flush=True)

    def send_json(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(length) or b"{}")

    def authorized(self):
        return secrets.compare_digest(self.headers.get("X-Admin-Key", ""), ADMIN_KEY)

    def do_POST(self):
        global session
        if not self.authorized():
            self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
            return
        try:
            data = self.read_json()
        except json.JSONDecodeError:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid json"})
            return
        with state_lock:
            if self.path == "/api/session":
                requested_ttl = data.get("ttl_seconds", TTL_SECONDS)
                try:
                    ttl_seconds = int(requested_ttl)
                except (TypeError, ValueError):
                    self.send_json(HTTPStatus.BAD_REQUEST, {"error": "ttl_seconds must be an integer"})
                    return
                if not 60 <= ttl_seconds <= 7200:
                    self.send_json(HTTPStatus.BAD_REQUEST, {"error": "ttl_seconds must be between 60 and 7200"})
                    return
                token = secrets.token_urlsafe(32)
                session = {
                    "token": token,
                    "expires_at": time.time() + ttl_seconds,
                    "active": True,
                    "location": None,
                    "eta_minutes": None,
                    "track": [],
                }
                self.send_json(HTTPStatus.OK, {"token": token, "url": f"{PUBLIC_BASE_URL}/p/{token}", "expires_in": ttl_seconds})
                return
            if self.path == "/api/location":
                if not session["active"] or time.time() >= session["expires_at"]:
                    session["active"] = False
                    self.send_json(HTTPStatus.CONFLICT, {"error": "no active session"})
                    return
                latitude = float(data["latitude"])
                longitude = float(data["longitude"])
                try:
                    eta_minutes = float(data.get("eta_minutes"))
                    session["eta_minutes"] = (
                        eta_minutes if math.isfinite(eta_minutes) and eta_minutes >= 0 else None
                    )
                except (TypeError, ValueError):
                    session["eta_minutes"] = None
                session["location"] = {
                    "latitude": latitude,
                    "longitude": longitude,
                    "state": str(data.get("state", "unknown")),
                    "updated_at": str(data.get("updated_at", "")),
                }
                add_track_point(session["location"])
                self.send_json(HTTPStatus.OK, {"ok": True})
                return
            if self.path == "/api/stop":
                session["active"] = False
                self.send_json(HTTPStatus.OK, {"ok": True})
                return
        self.send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path == "/api/status":
            if not self.authorized():
                self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
                return
            with state_lock:
                active = session["active"] and time.time() < session["expires_at"]
                remaining = max(0, int(session["expires_at"] - time.time())) if active else 0
                self.send_json(HTTPStatus.OK, {"active": active, "remaining_seconds": remaining, "url": f"{PUBLIC_BASE_URL}/p/{session['token']}" if active else None})
            return
        if path.startswith("/p/"):
            token = path.split("/p/", 1)[1]
            with state_lock:
                valid = session_valid(token)
            if not valid:
                self.send_response(HTTPStatus.GONE)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write("本次位置共享已结束。".encode("utf-8"))
                return
            body = html_page(token).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path.startswith("/api/public/"):
            token = path.split("/api/public/", 1)[1]
            with state_lock:
                if not session_valid(token):
                    self.send_json(HTTPStatus.GONE, {"active": False, "message": "本次位置共享已结束"})
                elif session["location"] is None:
                    self.send_json(
                        HTTPStatus.OK,
                        {"active": True, "location": None, "eta_minutes": None, "track": []},
                    )
                else:
                    self.send_json(
                        HTTPStatus.OK,
                        {
                            "active": True,
                            "location": session["location"],
                            "eta_minutes": session["eta_minutes"],
                            "track": session["track"],
                        },
                    )
            return
        self.send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})


ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
