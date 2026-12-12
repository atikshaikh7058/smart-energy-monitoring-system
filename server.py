#!/usr/bin/env python3
"""
IoT-Based Smart Energy Monitoring, Cost Analysis and Appliance Control System
Backend API Server (Zero External Dependency)
Supports:
- POST /api/v1/telemetry        (Ingest sensor telemetry with appliance breakdown)
- GET  /api/v1/telemetry/live   (Fetch latest reading, appliance metrics, budget & surge alerts)
- GET  /api/v1/appliances       (Fetch detailed appliance status & costs)
- POST /api/v1/appliance/control(Toggle individual appliance state ON/OFF)
- POST /api/v1/budget/set       (Configure monthly budget target for alerts)
- GET  /api/v1/billing          (Progressive slab billing & projections)
- POST /api/v1/appliance/relay  (Toggle main power relay ON/OFF)
- GET  /api/v1/anomalies        (Fetch flagged electrical & safety anomalies)
- GET  /api/v1/device/networks  (Scan nearby Wi-Fi APs)
- POST /api/v1/device/provision (Captive portal device onboarding)
- Serves static dashboard from /public
"""

import json
import time
import os
import random
import mimetypes
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse

# --- In-Memory State & Configuration ---
PORT = 8080
PUBLIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "public")

# Initial device state
device_state = {
    "device_id": "ESP32_METRO_01",
    "relay_state": "ON",             # Master Relay: "ON" or "OFF"
    "last_updated": time.time(),
    "telemetry": {
        "voltage": 230.2,            # Volts (True-RMS)
        "current": 1.45,             # Amperes (True-RMS)
        "active_power": 323.5,       # Watts
        "power_factor": 0.97,        # dimensionless
        "cumulative_energy": 42.68,  # Total kWh
        "frequency": 50.0            # Hz
    },
    "network": {
        "ssid": "Home_WiFi_2.4G",
        "ip": "192.168.1.104",
        "rssi": -58,
        "mode": "STA",
        "status": "CONNECTED"
    },
    # Individual Appliance Tracking
    "appliances": {
        "ac": {
            "id": "ac",
            "name": "Inverter Air Conditioner (1.5T)",
            "category": "Climate Control",
            "icon": "fa-snowflake",
            "power_w": 1250.0,
            "current_a": 5.43,
            "state": "ON",
            "today_kwh": 5.40,
            "monthly_kwh": 64.8,
            "monthly_cost": 421.2,
            "share_pct": 52.0
        },
        "fridge": {
            "id": "fridge",
            "name": "Smart Refrigerator (Frost-Free)",
            "category": "Kitchen",
            "icon": "fa-cubes-stacked",
            "power_w": 185.0,
            "current_a": 0.82,
            "state": "ON",
            "today_kwh": 1.45,
            "monthly_kwh": 22.5,
            "monthly_cost": 146.25,
            "share_pct": 18.0
        },
        "geyser": {
            "id": "geyser",
            "name": "Water Storage Geyser",
            "category": "Bathroom Heating",
            "icon": "fa-shower",
            "power_w": 0.0,
            "current_a": 0.0,
            "state": "OFF",
            "today_kwh": 1.90,
            "monthly_kwh": 17.5,
            "monthly_cost": 113.75,
            "share_pct": 14.0
        },
        "tv": {
            "id": "tv",
            "name": "Smart TV & Home Theater",
            "category": "Living Room Entertainment",
            "icon": "fa-tv",
            "power_w": 95.0,
            "current_a": 0.42,
            "state": "ON",
            "today_kwh": 0.70,
            "monthly_kwh": 10.2,
            "monthly_cost": 66.3,
            "share_pct": 8.0
        },
        "lighting": {
            "id": "lighting",
            "name": "Ceiling Fans & LED Lights",
            "category": "Lighting & Ventilation",
            "icon": "fa-lightbulb",
            "power_w": 110.0,
            "current_a": 0.48,
            "state": "ON",
            "today_kwh": 0.95,
            "monthly_kwh": 10.8,
            "monthly_cost": 70.2,
            "share_pct": 8.0
        }
    },
    # Financial Settings & Surge Tracker
    "financial": {
        "budget_limit": 1500.0,      # Monthly Budget target in ₹
        "last_power_w": 320.0,       # For detecting rapid power deltas
        "surge_active": False,
        "surge_delta_w": 0,
        "surge_cost_hr": 0.0
    },
    "history": [],                   # Last 30 time-series points for live charts
    "anomalies": [],                 # Electrical safety alerts
    "financial_alerts": []           # Bill surge & money-saving warnings
}

# Pre-populate some history points
base_time = time.time() - 90
for i in range(15):
    t = base_time + (i * 6)
    v = 229.0 + (i % 3) * 0.8
    c = 1.2 + (i % 4) * 0.3
    p = round(v * c * 0.96, 1)
    device_state["history"].append({
        "timestamp": time.strftime("%H:%M:%S", time.localtime(t)),
        "voltage": round(v, 1),
        "current": round(c, 2),
        "active_power": p
    })

def calculate_billing(cumulative_kwh):
    """
    Piecewise progressive slab tariff model:
    - Tier 1: 0 - 100 kWh   @ ₹3.50/kWh
    - Tier 2: 101 - 300 kWh @ ₹6.50/kWh
    - Tier 3: > 300 kWh     @ ₹9.50/kWh
    Fixed monthly charge: ₹110.00
    Duty/Taxes: 9%
    """
    fixed_charge = 110.00
    tier1_rate = 3.50
    tier2_rate = 6.50
    tier3_rate = 9.50
    
    energy_charge = 0.0
    units = max(0.0, float(cumulative_kwh))
    
    if units <= 100:
        energy_charge = units * tier1_rate
        active_tier = "Tier 1 (Subsidized)"
    elif units <= 300:
        energy_charge = (100 * tier1_rate) + ((units - 100) * tier2_rate)
        active_tier = "Tier 2 (Standard)"
    else:
        energy_charge = (100 * tier1_rate) + (200 * tier2_rate) + ((units - 300) * tier3_rate)
        active_tier = "Tier 3 (High Usage)"
        
    subtotal = energy_charge + fixed_charge
    tax = subtotal * 0.09
    total_bill = subtotal + tax
    
    day_of_month = max(1, time.localtime().tm_mday)
    projected_units = (units / day_of_month) * 30.0
    if projected_units <= 100:
        proj_energy = projected_units * tier1_rate
    elif projected_units <= 300:
        proj_energy = (100 * tier1_rate) + ((projected_units - 100) * tier2_rate)
    else:
        proj_energy = (100 * tier1_rate) + (200 * tier2_rate) + ((projected_units - 300) * tier3_rate)
    projected_bill = (proj_energy + fixed_charge) * 1.09

    return {
        "cumulative_kwh": round(units, 2),
        "energy_charge": round(energy_charge, 2),
        "fixed_charge": fixed_charge,
        "tax_amount": round(tax, 2),
        "current_total_bill": round(total_bill, 2),
        "active_tier": active_tier,
        "projected_kwh": round(projected_units, 2),
        "projected_month_bill": round(projected_bill, 2)
    }

def evaluate_financial_alerts(current_power, prev_power, cumulative_kwh, total_bill, budget_limit, appliances):
    """
    Intelligent Financial Alert Engine:
    1. Sudden Bill Surge (Power spike > 650W)
    2. Budget Threshold Warnings (75%, 90%)
    3. Slab Escalation Proximity Alerts
    4. Actionable Cost-Cutting Tips
    """
    alerts = []
    savings_tips = []
    now_str = time.strftime("%H:%M:%S")

    # 1. Sudden Bill Surge Detection
    delta_w = current_power - prev_power
    if delta_w >= 650.0:
        # Determine likely cause
        cause = "High-Wattage Appliance"
        if appliances.get("geyser", {}).get("power_w", 0) > 1000:
            cause = "Water Geyser (2000W)"
        elif appliances.get("ac", {}).get("power_w", 0) > 1000:
            cause = "Air Conditioner Inverter High Load"

        hourly_cost = round((delta_w / 1000.0) * 6.50, 2)
        device_state["financial"]["surge_active"] = True
        device_state["financial"]["surge_delta_w"] = int(delta_w)
        device_state["financial"]["surge_cost_hr"] = hourly_cost

        alerts.append({
            "type": "SUDDEN_BILL_SURGE",
            "severity": "CRITICAL",
            "title": f"🚨 Sudden Bill Surge Detected (+{int(delta_w)}W)",
            "msg": f"Rapid power surge detected from {cause}! This increases your billing rate by approx ₹{hourly_cost}/hour. Switch off if unattended to save electricity.",
            "time": now_str,
            "cost_impact": f"+₹{hourly_cost}/hr",
            "delta_w": int(delta_w)
        })
    elif current_power < 1200.0:
        device_state["financial"]["surge_active"] = False
        device_state["financial"]["surge_delta_w"] = 0

    # 2. Monthly Budget Threshold Warning
    pct_used = round((total_bill / budget_limit) * 100, 1)
    if pct_used >= 90.0:
        alerts.append({
            "type": "BUDGET_CRITICAL",
            "severity": "CRITICAL",
            "title": f"⚠️ 90% Monthly Budget Breached ({pct_used}%)",
            "msg": f"Accrued bill (₹{total_bill:.2f}) has reached {pct_used}% of your ₹{budget_limit:.0f} target. Only ₹{max(0, budget_limit - total_bill):.2f} remaining!",
            "time": now_str,
            "pct": pct_used
        })
    elif pct_used >= 75.0:
        alerts.append({
            "type": "BUDGET_WARNING",
            "severity": "HIGH",
            "title": f"💡 75% Budget Milestone Reached ({pct_used}%)",
            "msg": f"You have utilized {pct_used}% of your monthly electricity budget.",
            "time": now_str,
            "pct": pct_used
        })

    # 3. Slab Escalation Alerts
    if 80.0 <= cumulative_kwh < 100.0:
        remaining = round(100.0 - cumulative_kwh, 1)
        alerts.append({
            "type": "SLAB_ESCALATION",
            "severity": "MEDIUM",
            "title": f"⚡ Nearing Tier 2 Slab ({remaining} kWh left)",
            "msg": f"Only {remaining} units left in subsidized Tier 1 (₹3.50/u). Exceeding 100 units will bill subsequent power at Tier 2 (₹6.50/u).",
            "time": now_str,
            "units_left": remaining
        })
    elif 275.0 <= cumulative_kwh < 300.0:
        remaining = round(300.0 - cumulative_kwh, 1)
        alerts.append({
            "type": "SLAB_ESCALATION",
            "severity": "HIGH",
            "title": f"⚡ Critical Tariff Notice ({remaining} kWh left for Tier 3)",
            "msg": f"Only {remaining} units left before Tier 3 (₹9.50/unit) penalty rate is applied!",
            "time": now_str,
            "units_left": remaining
        })

    # 4. Proactive Money-Saving Recommendations
    if appliances.get("ac", {}).get("state") == "ON" and appliances.get("ac", {}).get("power_w", 0) > 800:
        savings_tips.append({
            "appliance": "Inverter Air Conditioner",
            "icon": "fa-snowflake",
            "action": "Increase thermostat from 18°C to 24°C",
            "impact": "Saves ~6% power per degree (approx ₹380/month)",
            "badge": "High Saving"
        })

    if appliances.get("geyser", {}).get("state") == "ON" and appliances.get("geyser", {}).get("power_w", 0) > 1000:
        savings_tips.append({
            "appliance": "Water Geyser",
            "icon": "fa-shower",
            "action": "Switch off Geyser after 20 minutes of heating",
            "impact": "Prevents standby heat dissipation (saves ~₹25/day)",
            "badge": "Immediate Action"
        })

    savings_tips.append({
        "appliance": "Standby Loads",
        "icon": "fa-plug",
        "action": "Isolate idle TV consoles, microwave clocks & chargers",
        "impact": "Eliminates phantom power drain (saves ~₹90/month)",
        "badge": "Passive Saving"
    })

    return alerts, savings_tips

def check_anomalies(v, c, pf):
    """Rule-based multivariate electrical safety anomaly detector"""
    alerts = []
    now_str = time.strftime("%H:%M:%S")
    
    if v < 190.0:
        alerts.append({"type": "VOLTAGE_SAG", "severity": "HIGH", "msg": f"Severe Voltage Sag detected: {v}V (<190V)", "time": now_str})
    elif v > 260.0:
        alerts.append({"type": "OVER_VOLTAGE", "severity": "CRITICAL", "msg": f"High Overvoltage Surge: {v}V (>260V)", "time": now_str})
        
    if c > 12.0:
        alerts.append({"type": "OVER_CURRENT", "severity": "CRITICAL", "msg": f"Over-current threshold breached: {c}A (>12A)", "time": now_str})
        
    if pf < 0.70 and c > 0.5:
        alerts.append({"type": "POOR_POWER_FACTOR", "severity": "MEDIUM", "msg": f"Inefficient inductive load detected. PF: {pf} (<0.70)", "time": now_str})
        
    return alerts


class SmartMeterHandler(BaseHTTPRequestHandler):
    def _send_json(self, status_code, payload):
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode("utf-8"))

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/v1/telemetry/live":
            billing_data = calculate_billing(device_state["telemetry"]["cumulative_energy"])
            budget_limit = device_state["financial"]["budget_limit"]
            spent = billing_data["current_total_bill"]
            budget_pct = min(100.0, round((spent / budget_limit) * 100, 1))

            fin_alerts, savings_tips = evaluate_financial_alerts(
                device_state["telemetry"]["active_power"],
                device_state["financial"]["last_power_w"],
                device_state["telemetry"]["cumulative_energy"],
                spent,
                budget_limit,
                device_state["appliances"]
            )

            # Update percentage share of appliances
            total_active_w = max(1.0, sum(a.get("power_w", 0) for a in device_state["appliances"].values()))
            for a in device_state["appliances"].values():
                a["share_pct"] = round((a.get("power_w", 0) / total_active_w) * 100, 1)

            response_data = {
                "device_id": device_state["device_id"],
                "relay_state": device_state["relay_state"],
                "last_updated": device_state["last_updated"],
                "telemetry": device_state["telemetry"],
                "network": device_state.get("network", {}),
                "appliances": device_state["appliances"],
                "billing": billing_data,
                "budget": {
                    "budget_limit": budget_limit,
                    "spent": spent,
                    "remaining": max(0.0, round(budget_limit - spent, 2)),
                    "percentage": budget_pct
                },
                "surge_info": {
                    "active": device_state["financial"]["surge_active"],
                    "delta_w": device_state["financial"]["surge_delta_w"],
                    "cost_hr": device_state["financial"]["surge_cost_hr"]
                },
                "financial_alerts": fin_alerts,
                "savings_tips": savings_tips,
                "history": device_state["history"][-25:],
                "anomalies": device_state["anomalies"][-5:]
            }
            self._send_json(200, response_data)
            return

        elif path == "/api/v1/appliances":
            self._send_json(200, {
                "appliances": device_state["appliances"],
                "timestamp": time.strftime("%H:%M:%S")
            })
            return

        elif path == "/api/v1/device/networks":
            available_networks = [
                {"ssid": "Home_WiFi_2.4G", "signal": 95, "rssi": -52, "security": "WPA2-PSK", "channel": 6},
                {"ssid": "Campus_IoT_Secure", "signal": 84, "rssi": -61, "security": "WPA3-Enterprise", "channel": 11},
                {"ssid": "Airtel_Fiber_SmartGrid", "signal": 68, "rssi": -72, "security": "WPA2-PSK", "channel": 1},
                {"ssid": "Jio_5G_HomeMesh", "signal": 54, "rssi": -78, "security": "WPA2-PSK", "channel": 9}
            ]
            self._send_json(200, {"networks": available_networks, "scanned_at": time.strftime("%H:%M:%S")})
            return

        elif path == "/api/v1/billing":
            billing_data = calculate_billing(device_state["telemetry"]["cumulative_energy"])
            self._send_json(200, billing_data)
            return

        elif path == "/api/v1/anomalies":
            self._send_json(200, {"anomalies": device_state["anomalies"][-10:]})
            return

        elif path == "/api/v1/device/status":
            self._send_json(200, {
                "device_id": device_state["device_id"],
                "relay_state": device_state["relay_state"],
                "online": (time.time() - device_state["last_updated"]) < 15
            })
            return

        # Serve static web frontend
        if path == "/" or path == "":
            file_path = os.path.join(PUBLIC_DIR, "index.html")
        else:
            file_path = os.path.join(PUBLIC_DIR, path.lstrip("/"))

        if os.path.isfile(file_path):
            mime_type, _ = mimetypes.guess_type(file_path)
            if file_path.endswith("manifest.json"):
                mime_type = "application/manifest+json; charset=utf-8"
            elif file_path.endswith(".js"):
                mime_type = "application/javascript; charset=utf-8"
            elif file_path.endswith(".svg"):
                mime_type = "image/svg+xml"

            self.send_response(200)
            self.send_header("Content-Type", mime_type or "text/html")
            self.send_header("Access-Control-Allow-Origin", "*")
            if file_path.endswith("sw.js"):
                self.send_header("Service-Worker-Allowed", "/")
                self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.end_headers()
            with open(file_path, "rb") as f:
                self.wfile.write(f.read())
        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"404 Not Found")

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        content_len = int(self.headers.get("Content-Length", 0))
        post_body = self.rfile.read(content_len) if content_len > 0 else b"{}"

        try:
            body = json.loads(post_body.decode("utf-8"))
        except Exception:
            body = {}

        # 1. Ingest Sensor Telemetry (from Simulator or physical ESP32)
        if path == "/api/v1/telemetry":
            v = float(body.get("voltage", device_state["telemetry"]["voltage"]))
            c = float(body.get("current", device_state["telemetry"]["current"]))
            p = float(body.get("active_power", round(v * c * 0.95, 1)))
            pf = float(body.get("power_factor", 0.95))
            e = float(body.get("cumulative_energy", device_state["telemetry"]["cumulative_energy"]))

            # Update appliances breakdown if provided by simulator
            app_data = body.get("appliances", {})
            for app_id, metrics in app_data.items():
                if app_id in device_state["appliances"]:
                    target_app = device_state["appliances"][app_id]
                    # If appliance or master relay is OFF, override to 0
                    if device_state["relay_state"] == "OFF" or target_app["state"] == "OFF":
                        target_app["power_w"] = 0.0
                        target_app["current_a"] = 0.0
                    else:
                        target_app["power_w"] = float(metrics.get("power_w", target_app["power_w"]))
                        target_app["current_a"] = float(metrics.get("current_a", target_app["current_a"]))

                    # Increment daily energy
                    if "today_kwh" in metrics:
                        target_app["today_kwh"] = round(float(metrics["today_kwh"]), 2)
                    if "monthly_kwh" in metrics:
                        target_app["monthly_kwh"] = round(float(metrics["monthly_kwh"]), 2)
                        target_app["monthly_cost"] = round(target_app["monthly_kwh"] * 6.50, 2)

            # Master relay cutoff override
            if device_state["relay_state"] == "OFF":
                c = 0.0
                p = 0.0
                for a in device_state["appliances"].values():
                    a["power_w"] = 0.0
                    a["current_a"] = 0.0

            # Store previous power to evaluate sudden surges
            device_state["financial"]["last_power_w"] = device_state["telemetry"]["active_power"]

            device_state["telemetry"] = {
                "voltage": round(v, 1),
                "current": round(c, 2),
                "active_power": round(p, 1),
                "power_factor": round(pf, 2),
                "cumulative_energy": round(e, 4),
                "frequency": float(body.get("frequency", 50.0))
            }
            device_state["last_updated"] = time.time()

            # Record history point
            time_label = time.strftime("%H:%M:%S")
            device_state["history"].append({
                "timestamp": time_label,
                "voltage": round(v, 1),
                "current": round(c, 2),
                "active_power": round(p, 1)
            })
            if len(device_state["history"]) > 60:
                device_state["history"].pop(0)

            # Check rule-based anomalies
            detected_anomalies = check_anomalies(v, c, pf)
            for alert in detected_anomalies:
                device_state["anomalies"].append(alert)

            # Return appliance states back to simulator
            appliance_states = {k: v["state"] for k, v in device_state["appliances"].items()}

            self._send_json(200, {
                "status": "ACCEPTED",
                "relay_state": device_state["relay_state"],
                "appliance_states": appliance_states,
                "server_time": time.time()
            })
            return

        # 2. Control Individual Appliance (ON / OFF)
        elif path == "/api/v1/appliance/control":
            app_id = body.get("appliance_id", "")
            new_state = body.get("state", "").upper()

            if app_id in device_state["appliances"] and new_state in ["ON", "OFF"]:
                app = device_state["appliances"][app_id]
                app["state"] = new_state
                now_str = time.strftime("%H:%M:%S")

                if new_state == "OFF":
                    app["power_w"] = 0.0
                    app["current_a"] = 0.0
                    msg = f"Appliance '{app['name']}' isolated (Turned OFF) via remote supervisory control."
                else:
                    default_powers = {"ac": 1250.0, "fridge": 185.0, "geyser": 2000.0, "tv": 120.0, "lighting": 110.0}
                    app["power_w"] = default_powers.get(app_id, 100.0)
                    app["current_a"] = round(app["power_w"] / (230.0 * 0.96), 2)
                    msg = f"Appliance '{app['name']}' energized (Turned ON) via remote supervisory control."

                # Instantly recalculate total active power and current so client sees immediate effect
                active_w = sum(a["power_w"] for a in device_state["appliances"].values()) + (15.0 if device_state["relay_state"] == "ON" else 0.0)
                v = device_state["telemetry"].get("voltage", 230.0)
                device_state["telemetry"]["active_power"] = round(active_w, 1)
                device_state["telemetry"]["current"] = round(active_w / (v * 0.96), 2)

                if new_state == "OFF" and (app_id in ["geyser", "ac"] or active_w < 1200.0):
                    device_state["financial"]["surge_active"] = False
                    device_state["financial"]["surge_delta_w"] = 0

                device_state["anomalies"].append({
                    "type": "APPLIANCE_ACTUATION",
                    "severity": "INFO",
                    "msg": msg,
                    "time": now_str
                })

                self._send_json(200, {
                    "status": "SUCCESS",
                    "appliance_id": app_id,
                    "state": new_state,
                    "active_power": round(active_w, 1),
                    "message": msg
                })
            else:
                self._send_json(400, {"error": "Invalid appliance_id or state (must be ON or OFF)"})
            return

        # 2b. Cut High Load (Quick Isolation of heavy loads to save money & avoid bill spike)
        elif path == "/api/v1/appliance/cut-high-load":
            now_str = time.strftime("%H:%M:%S")
            cut_list = []
            
            # Turn OFF high wattage loads: geyser and ac
            for high_id in ["geyser", "ac"]:
                if high_id in device_state["appliances"]:
                    h_app = device_state["appliances"][high_id]
                    if h_app["state"] == "ON" or h_app["power_w"] > 0:
                        h_app["state"] = "OFF"
                        h_app["power_w"] = 0.0
                        h_app["current_a"] = 0.0
                        cut_list.append(h_app["name"])

            # Instantly recalculate telemetry active power
            active_w = sum(a["power_w"] for a in device_state["appliances"].values()) + (15.0 if device_state["relay_state"] == "ON" else 0.0)
            v = device_state["telemetry"].get("voltage", 230.0)
            device_state["telemetry"]["active_power"] = round(active_w, 1)
            device_state["telemetry"]["current"] = round(active_w / (v * 0.96), 2)
            device_state["financial"]["surge_active"] = False
            device_state["financial"]["surge_delta_w"] = 0
            device_state["financial"]["last_power_w"] = active_w

            isolated_names = ", ".join(cut_list) if cut_list else "Water Geyser & AC"
            msg = f"Auto Load Shedding: Isolated {isolated_names}. Power reduced to {active_w:.1f}W. High bill surge prevented."
            device_state["anomalies"].append({
                "type": "LOAD_SHEDDING",
                "severity": "INFO",
                "msg": msg,
                "time": now_str
            })

            self._send_json(200, {
                "status": "SUCCESS",
                "cut_appliances": cut_list,
                "active_power": round(active_w, 1),
                "message": msg
            })
            return

        # 3. Configure Monthly Budget Limit
        elif path == "/api/v1/budget/set":
            budget_limit = float(body.get("budget_limit", 1500.0))
            if budget_limit > 100.0:
                device_state["financial"]["budget_limit"] = budget_limit
                now_str = time.strftime("%H:%M:%S")
                device_state["anomalies"].append({
                    "type": "BUDGET_CONFIG",
                    "severity": "INFO",
                    "msg": f"Monthly electricity budget updated to ₹{budget_limit:.2f}",
                    "time": now_str
                })
                self._send_json(200, {
                    "status": "SUCCESS",
                    "budget_limit": budget_limit,
                    "message": f"Monthly budget set to ₹{budget_limit:.2f}"
                })
            else:
                self._send_json(400, {"error": "Budget limit must be greater than ₹100"})
            return

        # 4. Control Main Appliance Relay (ON / OFF)
        elif path == "/api/v1/appliance/relay":
            new_state = body.get("state", "").upper()
            if new_state in ["ON", "OFF"]:
                device_state["relay_state"] = new_state
                now_str = time.strftime("%H:%M:%S")
                device_state["anomalies"].append({
                    "type": "RELAY_COMMAND",
                    "severity": "INFO",
                    "msg": f"Main Service Relay turned {new_state} via Remote Control.",
                    "time": now_str
                })
                if new_state == "OFF":
                    device_state["telemetry"]["current"] = 0.0
                    device_state["telemetry"]["active_power"] = 0.0
                    for a in device_state["appliances"].values():
                        a["power_w"] = 0.0
                        a["current_a"] = 0.0

                self._send_json(200, {
                    "status": "SUCCESS",
                    "relay_state": device_state["relay_state"],
                    "timestamp": now_str
                })
            else:
                self._send_json(400, {"error": "Invalid state. Must be 'ON' or 'OFF'"})
            return

        # 5. Smart Onboarding / Wi-Fi Captive Portal Provisioning
        elif path == "/api/v1/device/provision":
            ssid = body.get("ssid", "Home_WiFi_2.4G")
            now_str = time.strftime("%H:%M:%S")
            ip_addr = f"192.168.1.{random.randint(101, 199)}"
            device_state["network"] = {
                "ssid": ssid,
                "ip": ip_addr,
                "rssi": random.randint(-62, -45),
                "mode": "STA",
                "status": "CONNECTED",
                "provisioned_at": now_str
            }
            device_state["anomalies"].append({
                "type": "WIFI_PROVISIONED",
                "severity": "INFO",
                "msg": f"Smart Meter connected to '{ssid}' (IP: {ip_addr}) via Captive Portal.",
                "time": now_str
            })
            self._send_json(200, {
                "status": "SUCCESS",
                "message": f"Successfully connected to '{ssid}'",
                "network": device_state["network"]
            })
            return

        self._send_json(404, {"error": "Endpoint not found"})

    def log_message(self, format, *args):
        if "/api/v1/telemetry/live" in str(args[0]):
            return
        super().log_message(format, *args)

def run():
    HTTPServer.allow_reuse_address = True
    server_address = ("0.0.0.0", PORT)
    httpd = HTTPServer(server_address, SmartMeterHandler)
    print("=" * 65)
    print(f"⚡ Smart Energy Meter REST API & Dashboard Server running!")
    print(f"👉 Local Dashboard: http://127.0.0.1:{PORT}")
    print(f"👉 Telemetry API:  http://127.0.0.1:{PORT}/api/v1/telemetry")
    print(f"👉 Appliances API: http://127.0.0.1:{PORT}/api/v1/appliances")
    print(f"👉 Relay API:      http://127.0.0.1:{PORT}/api/v1/appliance/relay")
    print("=" * 65)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server gracefully...")
        httpd.server_close()

if __name__ == "__main__":
    run()
