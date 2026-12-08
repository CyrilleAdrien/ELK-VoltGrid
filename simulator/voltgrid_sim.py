#!/usr/bin/env python3
"""VoltGrid Observability - Real-time charging station & microservice log simulator.

Uses only the Python standard library (Python 3.9+ compatible).
Generates 2 to 5 events/second in mixed format (70% JSON, 30% raw API text)
with production incidents (~10%) and Data Quality anomalies (~8%).
"""

import argparse
import datetime
import json
import os
import random
import signal
import sys
import time
from pathlib import Path
from typing import Dict, List, Tuple

STATIONS: List[Dict[str, str]] = [
    {"station_id": "VG-PAR-01", "city": "Paris", "location": "48.8566,2.3522"},
    {"station_id": "VG-LYO-02", "city": "Lyon", "location": "45.7640,4.8357"},
    {"station_id": "VG-MRS-03", "city": "Marseille", "location": "43.2965,5.3698"},
    {"station_id": "VG-BDX-04", "city": "Bordeaux", "location": "44.8378,-0.5792"},
    {"station_id": "VG-LIL-05", "city": "Lille", "location": "50.6292,3.0573"},
    {"station_id": "VG-NAN-06", "city": "Nantes", "location": "47.2184,-1.5536"},
    {"station_id": "VG-TLS-07", "city": "Toulouse", "location": "43.6047,1.4442"},
    {"station_id": "VG-SXB-08", "city": "Strasbourg", "location": "48.5734,7.7521"},
    {"station_id": "VG-NCE-09", "city": "Nice", "location": "43.7102,7.2620"},
    {"station_id": "VG-RNS-10", "city": "Rennes", "location": "48.1173,-1.6778"},
]

SERVICES: List[str] = [
    "payment",
    "rfid-auth",
    "charging-session",
    "telemetry",
]

SERVICE_BASE_LATENCY_MS: Dict[str, Tuple[float, float]] = {
    "payment": (90.0, 320.0),
    "rfid-auth": (45.0, 180.0),
    "charging-session": (110.0, 400.0),
    "telemetry": (25.0, 120.0),
}

NORMAL_STATUSES: List[str] = ["CHARGING", "AVAILABLE", "FINISHING", "AUTHORIZED"]

NORMAL_MESSAGES: Dict[str, List[str]] = {
    "payment": [
        "Pre-authorization accepted for charging session",
        "Transaction settled successfully via SEPA instant",
        "Invoice generated and dispatched to driver account",
    ],
    "rfid-auth": [
        "RFID badge validated against OCPI roaming hub",
        "Driver token authenticated on connector 1",
        "Local whitelist authentication succeeded",
    ],
    "charging-session": [
        "Active DC fast charging session in progress",
        "Energy meter heartbeat recorded normally",
        "Session ramp-down completed cleanly",
    ],
    "telemetry": [
        "Thermal sensors within nominal operating envelope",
        "Grid voltage and phase balance telemetry nominal",
        "Connector lock telemetry healthy",
    ],
}

INCIDENT_MESSAGES: Dict[str, List[str]] = {
    "payment": [
        "Payment gateway upstream timeout exceeded",
        "PSP authorization service returned 503 Service Unavailable",
    ],
    "rfid-auth": [
        "OCPI roaming hub unresponsive during badge verification",
        "RFID reader controller internal server error",
    ],
    "charging-session": [
        "Power module overcurrent fault triggered emergency stop",
        "OCPP websocket session dropped unexpectedly",
    ],
    "telemetry": [
        "Inverter temperature critical threshold breached - FAULTED",
        "Ground fault circuit interrupter tripped on connector 2",
    ],
}

CORRUPTED_LINES: List[str] = [
    '{"@timestamp": "2026-12-08T10:00:00Z", "station_id": "VG-PAR-01", "power_kw": TRUNCATED_JSON',
    "###CORRUPT_FRAME### 0xDEADBEEF payload_checksum_mismatch",
    "MALFORMED_API_LINE SERVICE=payment ??? STATION=NONE LATENCY=NaN",
    '{"broken_json": [1, 2, 3, "missing_closing_brace"',
]

RUNNING = True


def _handle_signal(signum: int, _frame: object) -> None:
    global RUNNING
    RUNNING = False


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def build_event() -> Tuple[str, str]:
    """Build one log line and return (log_line, category_tag)."""
    station = random.choice(STATIONS)
    service = random.choice(SERVICES)
    ts = utc_now_iso()
    use_json = random.random() < 0.70

    roll = random.random()

    # ~8% Data Quality anomalies
    if roll < 0.08:
        anomaly_type = random.choice(["missing_station_id", "negative_power", "parse_error"])

        if anomaly_type == "parse_error":
            return random.choice(CORRUPTED_LINES), "dq:parse_error"

        low, high = SERVICE_BASE_LATENCY_MS[service]
        latency_ms = round(random.uniform(low, high), 1)
        http_status = 200
        status = random.choice(["CHARGING", "AVAILABLE"])
        station_id = station["station_id"]
        power_kw = random.choice([7.4, 11.0, 22.0, 50.0, 150.0])

        if anomaly_type == "missing_station_id":
            station_id = ""
            message = "Telemetry event received without station identifier"
        else:  # negative_power
            power_kw = -round(random.uniform(5.0, 75.0), 1)
            message = f"Anomalous negative power meter reading ({power_kw} kW)"

        if use_json:
            payload = {
                "@timestamp": ts,
                "station_id": station_id,
                "city": station["city"],
                "service": service,
                "http_status": http_status,
                "latency_ms": latency_ms,
                "power_kw": power_kw,
                "status": status,
                "location": station["location"],
                "message": message,
            }
            return json.dumps(payload), f"dq:{anomaly_type}"

        raw_line = (
            f"[{ts}] SERVICE={service} STATION={station_id} CITY={station['city']} "
            f"HTTP={http_status} LATENCY={latency_ms} POWER={power_kw} STATUS={status}"
        )
        return raw_line, f"dq:{anomaly_type}"

    # ~10% Production incidents (0.08 <= roll < 0.18)
    if roll < 0.18:
        http_status = random.choice([500, 500, 503, 503, 502])
        latency_ms = round(random.uniform(1550.0, 4500.0), 1)
        power_kw = 0.0
        status = "FAULTED"
        message = random.choice(INCIDENT_MESSAGES[service])

        if use_json:
            payload = {
                "@timestamp": ts,
                "station_id": station["station_id"],
                "city": station["city"],
                "service": service,
                "http_status": http_status,
                "latency_ms": latency_ms,
                "power_kw": power_kw,
                "status": status,
                "location": station["location"],
                "message": message,
            }
            return json.dumps(payload), "incident"

        raw_line = (
            f"[{ts}] SERVICE={service} STATION={station['station_id']} CITY={station['city']} "
            f"HTTP={http_status} LATENCY={latency_ms} POWER={power_kw} STATUS={status}"
        )
        return raw_line, "incident"

    # ~82% Normal traffic
    low, high = SERVICE_BASE_LATENCY_MS[service]
    latency_ms = round(random.uniform(low, high), 1)
    http_status = random.choice([200, 200, 200, 200, 201, 204])
    status = random.choice(NORMAL_STATUSES)
    power_kw = 0.0 if status == "AVAILABLE" else random.choice([7.4, 11.0, 22.0, 50.0, 150.0])
    message = random.choice(NORMAL_MESSAGES[service])

    if use_json:
        payload = {
            "@timestamp": ts,
            "station_id": station["station_id"],
            "city": station["city"],
            "service": service,
            "http_status": http_status,
            "latency_ms": latency_ms,
            "power_kw": power_kw,
            "status": status,
            "location": station["location"],
            "message": message,
        }
        return json.dumps(payload), "normal"

    raw_line = (
        f"[{ts}] SERVICE={service} STATION={station['station_id']} CITY={station['city']} "
        f"HTTP={http_status} LATENCY={latency_ms} POWER={power_kw} STATUS={status}"
    )
    return raw_line, "normal"


def main() -> int:
    default_log_path = Path(__file__).resolve().parent.parent / "logs" / "voltgrid.log"

    parser = argparse.ArgumentParser(description="VoltGrid real-time log simulator")
    parser.add_argument(
        "--output",
        type=Path,
        default=default_log_path,
        help=f"Output log file path (default: {default_log_path})",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=0.0,
        help="Optional run duration in seconds (0 = run continuously until interrupted)",
    )
    args = parser.parse_args()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    args.output.parent.mkdir(parents=True, exist_ok=True)

    counts: Dict[str, int] = {
        "normal": 0,
        "incident": 0,
        "dq:missing_station_id": 0,
        "dq:negative_power": 0,
        "dq:parse_error": 0,
    }
    total = 0
    start_time = time.monotonic()

    print(f"[VoltGrid Simulator] Writing logs to {args.output} (2-5 events/sec)...")
    if args.duration > 0:
        print(f"[VoltGrid Simulator] Scheduled duration: {args.duration:.1f}s")

    with open(args.output, "a", encoding="utf-8") as log_file:
        # Ensure world-readable permissions so Logstash container user can tail it
        os.chmod(args.output, 0o644)

        while RUNNING:
            if args.duration > 0 and (time.monotonic() - start_time) >= args.duration:
                break

            line, category = build_event()
            log_file.write(line + "\n")
            log_file.flush()

            counts[category] = counts.get(category, 0) + 1
            total += 1

            # 2 to 5 events per second -> sleep between 0.20s and 0.50s
            sleep_sec = random.uniform(0.20, 0.50)
            if args.duration > 0:
                remaining = args.duration - (time.monotonic() - start_time)
                if remaining <= 0:
                    break
                sleep_sec = min(sleep_sec, remaining)
            time.sleep(sleep_sec)

    elapsed = time.monotonic() - start_time
    print(
        f"[VoltGrid Simulator] Stopped after {elapsed:.1f}s | "
        f"total={total} | normal={counts['normal']} | incident={counts['incident']} | "
        f"dq_missing_station={counts['dq:missing_station_id']} | "
        f"dq_negative_power={counts['dq:negative_power']} | "
        f"dq_parse_error={counts['dq:parse_error']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
