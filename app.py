"""
Atom1 / SS1 Investor Demo Simulator - Streamlit Web App
Converted from the tkinter investor demo version.

Run locally:
    pip install streamlit pandas plotly
    streamlit run app_streamlit_atom1_ss1.py

For Streamlit Cloud:
    - Rename this file to app.py
    - Add requirements.txt with:
        streamlit
        pandas
        plotly
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List
import math

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

# -------------------------
# Page config
# -------------------------
st.set_page_config(
    page_title="Atom1 / SS1 Investor Demo",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

# -------------------------
# Model constants
# -------------------------
MOTOR_STEPS: List[int] = [0, 640, 960, 1280, 1600, 1750]
DRIVE_MODES: List[str] = ["A", "B", "C", "D", "E", "F"]  # high current -> low current
DEFAULT_MODE = "E"
BOOST_MODE = "X"
MAX_MOTOR_RPM = 2000.0

CURRENT_MAP: Dict[str, Dict[int, float]] = {
    "A": {0: 0.0, 640: 6.94, 960: 6.94, 1280: 6.94, 1600: 6.94, 1750: 6.94},
    "B": {0: 0.0, 640: 6.94, 960: 6.94, 1280: 6.00, 1600: 5.00, 1750: 5.00},
    "C": {0: 0.0, 640: 6.94, 960: 6.00, 1280: 5.00, 1600: 4.00, 1750: 4.00},
    "D": {0: 0.0, 640: 6.94, 960: 5.00, 1280: 4.00, 1600: 3.00, 1750: 3.00},
    "E": {0: 0.0, 640: 6.94, 960: 4.00, 1280: 3.00, 1600: 2.00, 1750: 2.00},
    "F": {0: 0.0, 640: 4.00, 960: 3.00, 1280: 2.00, 1600: 1.50, 1750: 1.00},
    "X": {0: 0.0, 640: 14.00, 960: 14.00, 1280: 14.00, 1600: 14.00, 1750: 14.00},
}

WORM_EFFICIENCY = {0: 0.0, 640: 0.68, 960: 0.70, 1280: 0.75, 1600: 0.78, 1750: 0.80}
KT_NM_PER_A = 0.196
WORM_REDUCTION = 32.0
CHAINRING_TEETH = 20.0
REAR_SPROCKET_TEETH = 28.0
WHEEL_DIAMETER_M = 0.508  # 20 inch
WHEEL_CIRCUMFERENCE_M = math.pi * WHEEL_DIAMETER_M
CADENCE_RPM = 50.0
RIDER_TORQUE_NM = 6.0

REQUIRED_TORQUE_BY_SLOPE_85KG: Dict[float, float] = {
    0: 6.00,
    1: 7.12,
    2: 9.24,
    3: 11.35,
    4: 13.47,
    5: 15.59,
    6: 17.71,
    7: 19.83,
    8: 21.94,
    9: 24.06,
    10: 26.18,
    11: 28.30,
    12: 30.42,
    13: 32.53,
    14: 34.65,
    15: 36.77,
}

# -------------------------
# Utility and model functions
# -------------------------
def clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def interp(x: float, points: Dict[float, float]) -> float:
    xs = sorted(points.keys())
    if x <= xs[0]:
        return points[xs[0]]
    if x >= xs[-1]:
        return points[xs[-1]]
    for i in range(len(xs) - 1):
        x0, x1 = xs[i], xs[i + 1]
        if x0 <= x <= x1:
            t = (x - x0) / (x1 - x0)
            return points[x0] + t * (points[x1] - points[x0])
    return points[xs[-1]]


def required_torque_85kg(grade_percent: float) -> float:
    return interp(grade_percent, REQUIRED_TORQUE_BY_SLOPE_85KG)


def ring_rpm(motor_rpm: float) -> float:
    return motor_rpm / WORM_REDUCTION


def chainring_rpm(cadence_rpm: float, motor_rpm: float) -> float:
    return 3.0 * cadence_rpm + 2.0 * ring_rpm(motor_rpm)


def wheel_rpm(cadence_rpm: float, motor_rpm: float) -> float:
    return chainring_rpm(cadence_rpm, motor_rpm) * (CHAINRING_TEETH / REAR_SPROCKET_TEETH)


def speed_kmh(wheel_rpm_value: float) -> float:
    return wheel_rpm_value * WHEEL_CIRCUMFERENCE_M * 60.0 / 1000.0


def motor_torque_at_ring(mode: str, motor_rpm: int) -> float:
    current = CURRENT_MAP[mode][motor_rpm]
    return KT_NM_PER_A * current * WORM_REDUCTION * WORM_EFFICIENCY[motor_rpm]


def motor_torque_at_wheel(mode: str, motor_rpm: int, cadence_rpm: float = CADENCE_RPM) -> float:
    if motor_rpm == 0:
        return 0.0
    wrpm = wheel_rpm(cadence_rpm, motor_rpm)
    rrpm = ring_rpm(motor_rpm)
    if wrpm <= 0:
        return 0.0
    return motor_torque_at_ring(mode, motor_rpm) * rrpm / wrpm


def current_text(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return f"{int(round(value))} A"
    return f"{value:.2f} A".replace(".00", "")


def step_mode_up(mode: str) -> str:
    if mode == BOOST_MODE:
        return BOOST_MODE
    idx = DRIVE_MODES.index(mode)
    return DRIVE_MODES[max(0, idx - 1)]


def step_mode_down(mode: str) -> str:
    if mode == BOOST_MODE:
        return DEFAULT_MODE
    idx = DRIVE_MODES.index(mode)
    return DRIVE_MODES[min(len(DRIVE_MODES) - 1, idx + 1)]


@dataclass
class SimState:
    motor_index: int = 0
    mode: str = DEFAULT_MODE
    boost_ticks: int = 0
    surplus_seconds: float = 0.0
    speed_limit_kmh: float = 25.0
    speed_limit_enabled: bool = False

    @property
    def target_motor_rpm(self) -> int:
        rpm = MOTOR_STEPS[self.motor_index]
        if self.speed_limit_enabled and rpm > 0:
            projected_speed = speed_kmh(wheel_rpm(CADENCE_RPM, rpm))
            if projected_speed >= self.speed_limit_kmh:
                rpm = max(0, rpm - 300)
                rpm = min(MOTOR_STEPS, key=lambda s: abs(s - rpm))
        return rpm


def compute_result(state: SimState, grade: float, speed_limit: float) -> Dict[str, float | str]:
    state.speed_limit_kmh = speed_limit
    target_rpm = state.target_motor_rpm
    mode = state.mode

    if target_rpm == 0:
        req = required_torque_85kg(grade)
        return {
            "mode": mode,
            "target_rpm": 0,
            "actual_rpm": 0.0,
            "current": 0.0,
            "ring": 0.0,
            "chainring": 0.0,
            "wheel": 0.0,
            "speed": 0.0,
            "ring_torque": 0.0,
            "motor_torque": 0.0,
            "available": 0.0,
            "required": req,
            "margin": -req,
            "decision": "Waiting for UP button",
        }

    current = CURRENT_MAP[mode][target_rpm]
    motor_tw = motor_torque_at_wheel(mode, target_rpm, CADENCE_RPM)
    ring_torque_val = motor_torque_at_ring(mode, target_rpm)
    available = motor_tw + RIDER_TORQUE_NM
    required = required_torque_85kg(grade)
    margin = available - required

    if required > 0 and available < required:
        ratio = clamp(available / required, 0.35, 1.0)
        actual_rpm = target_rpm * ratio
        decision = "Torque shortage · actual RPM drops · mode-up recommended"
    elif required > 0 and available > required * 1.05:
        surplus = clamp((available / required - 1.05) / 1.20, 0.0, 1.0)
        normal_overspeed_cap = min(MAX_MOTOR_RPM, target_rpm * 1.20)
        actual_rpm = target_rpm + (normal_overspeed_cap - target_rpm) * surplus
        actual_rpm = min(MAX_MOTOR_RPM, max(float(target_rpm), actual_rpm))
        if actual_rpm >= target_rpm * 1.10 and mode != "F":
            decision = "Torque surplus · actual RPM rises moderately · mode-down recommended"
        elif actual_rpm >= target_rpm * 1.10 and mode == "F":
            decision = "Low-load surplus · F mode limits current and moderates RPM rise"
        else:
            decision = "Target RPM maintained with small surplus"
    else:
        actual_rpm = float(target_rpm)
        decision = "Target RPM maintained"

    return {
        "mode": mode,
        "target_rpm": target_rpm,
        "actual_rpm": actual_rpm,
        "current": current,
        "ring": ring_rpm(actual_rpm),
        "chainring": chainring_rpm(CADENCE_RPM, actual_rpm),
        "wheel": wheel_rpm(CADENCE_RPM, actual_rpm),
        "speed": speed_kmh(wheel_rpm(CADENCE_RPM, actual_rpm)),
        "ring_torque": ring_torque_val,
        "motor_torque": motor_tw,
        "available": available,
        "required": required,
        "margin": margin,
        "decision": decision,
    }


def auto_logic(state: SimState, result: Dict[str, float | str], dt: float = 0.5) -> str | None:
    mode = state.mode
    target = float(result["target_rpm"])
    actual = float(result["actual_rpm"])

    if state.boost_ticks > 0:
        state.boost_ticks -= 1
        if state.boost_ticks == 0:
            state.mode = DEFAULT_MODE
            return "BOOST FINISHED · returned to default E mode"
        return None

    if target <= 0 or mode == BOOST_MODE:
        return None

    if actual <= target * 0.90:
        new_mode = step_mode_up(mode)
        state.surplus_seconds = 0.0
        if new_mode != mode:
            state.mode = new_mode
            return f"AUTO MODE-UP · RPM drop ≥10% · {mode} → {new_mode} · more current supplied"
    elif actual >= target * 1.10:
        state.surplus_seconds += dt
        if state.surplus_seconds >= 3.0:
            new_mode = step_mode_down(mode)
            state.surplus_seconds = 0.0
            if new_mode != mode:
                state.mode = new_mode
                return f"AUTO MODE-DOWN · surplus ≥10% for 3s · {mode} → {new_mode} · energy saving"
    else:
        state.surplus_seconds = 0.0
    return None


# -------------------------
# Streamlit state
# -------------------------
def init_state() -> None:
    if "sim" not in st.session_state:
        st.session_state.sim = SimState()
    if "status" not in st.session_state:
        st.session_state.status = "READY · Default mode E · Press UP to start the SS1 RPM-domain drive demo"
    if "auto_control" not in st.session_state:
        st.session_state.auto_control = False


init_state()
sim: SimState = st.session_state.sim

# -------------------------
# CSS
# -------------------------
st.markdown(
    """
<style>
    .stApp { background: #0B1020; color: #E5E7EB; }
    [data-testid="stSidebar"] { background: #0F172A; }
    .hero-card {
        background: linear-gradient(135deg, #111827 0%, #172554 55%, #0B1020 100%);
        border: 1px solid #243244;
        border-radius: 18px;
        padding: 22px 24px;
        margin-bottom: 16px;
    }
    .small-caption { color: #9CA3AF; font-size: 0.92rem; }
    .blue-text { color: #38BDF8; font-weight: 700; }
    .status-box {
        background: #020617;
        border: 1px solid #1E3A8A;
        border-radius: 12px;
        padding: 10px 14px;
        color: #BFDBFE;
        font-weight: 700;
    }
    div[data-testid="stMetric"] {
        background: #111827;
        border: 1px solid #243244;
        border-radius: 16px;
        padding: 14px 16px;
    }
    div[data-testid="stMetricValue"] { color: #FFFFFF; }
    div[data-testid="stMetricLabel"] { color: #9CA3AF; }
    .table-note {
        color: #93C5FD;
        font-size: 0.88rem;
        margin-top: -8px;
    }
</style>
""",
    unsafe_allow_html=True,
)

# -------------------------
# Header
# -------------------------
st.markdown(
    """
<div class="hero-card">
    <div class="blue-text">ATOM1 · SS1 INVESTOR DEMO</div>
    <h1 style="margin: 4px 0 8px 0; color: white;">RPM-domain drivetrain control for compact urban e-bikes</h1>
    <div class="small-caption">20T / 28T · 50 cadence · 85kg load model · F640=4A · actual RPM cap 2000</div>
</div>
""",
    unsafe_allow_html=True,
)

# -------------------------
# Sidebar controls
# -------------------------
with st.sidebar:
    st.header("Demo Controls")

    grade = st.slider("Slope / grade (%)", 0.0, 15.0, 5.0, 0.1)
    speed_limit = st.slider("Speed limit (km/h)", 8.0, 25.0, sim.speed_limit_kmh, 0.5)
    sim.speed_limit_enabled = st.checkbox("Use speed limit logic", value=sim.speed_limit_enabled)
    st.session_state.auto_control = st.checkbox(
        "Auto mode switching",
        value=st.session_state.auto_control,
        help="Streamlit is not a real-time GUI. Press Recalculate/Auto step or interact with controls to advance logic.",
    )

    st.divider()

    c1, c2 = st.columns(2)
    with c1:
        if st.button("▲ UP RPM", use_container_width=True):
            sim.motor_index = min(len(MOTOR_STEPS) - 1, sim.motor_index + 1)
            st.session_state.status = "UP · target motor RPM step increased"
            st.rerun()
    with c2:
        if st.button("▼ DOWN RPM", use_container_width=True):
            sim.motor_index = max(0, sim.motor_index - 1)
            st.session_state.status = "DOWN · target motor RPM step decreased"
            st.rerun()

    c3, c4 = st.columns(2)
    with c3:
        if st.button("Mode + Current", use_container_width=True):
            sim.mode = step_mode_up(sim.mode)
            st.session_state.status = "MANUAL · current stage increased"
            st.rerun()
    with c4:
        if st.button("Mode - Current", use_container_width=True):
            sim.mode = step_mode_down(sim.mode)
            st.session_state.status = "MANUAL · current stage decreased"
            st.rerun()

    if st.button("⚡ X Boost 14A", use_container_width=True):
        if sim.target_motor_rpm == 0:
            sim.motor_index = 1
        sim.mode = BOOST_MODE
        sim.boost_ticks = 20
        st.session_state.status = "X BOOST · 14A output for about 10 simulation ticks"
        st.rerun()

    if st.button("⟲ Reset", use_container_width=True):
        st.session_state.sim = SimState(speed_limit_kmh=speed_limit)
        st.session_state.status = "RESET · motor RPM 0 · default mode E"
        st.rerun()

    st.divider()
    if st.button("Recalculate / Auto step", use_container_width=True):
        preliminary = compute_result(sim, grade, speed_limit)
        message = auto_logic(sim, preliminary)
        if message:
            st.session_state.status = message
        else:
            st.session_state.status = "RECALCULATED · current simulation state updated"
        st.rerun()

# -------------------------
# Compute
# -------------------------
result = compute_result(sim, grade, speed_limit)
if st.session_state.auto_control:
    message = auto_logic(sim, result)
    if message:
        st.session_state.status = message
        result = compute_result(sim, grade, speed_limit)

# -------------------------
# KPI cards
# -------------------------
k1, k2, k3, k4 = st.columns(4)
k1.metric("Speed", f"{float(result['speed']):.1f} km/h")
k2.metric("Drive Mode", str(result["mode"]), current_text(float(result["current"])))
k3.metric("Torque Margin", f"{float(result['margin']):+.1f} Nm")
k4.metric("Motor RPM", f"{float(result['target_rpm']):.0f} / {float(result['actual_rpm']):.0f}", "target / actual · max 2000")

st.markdown(f"<div class='status-box'>{st.session_state.status}</div>", unsafe_allow_html=True)

# -------------------------
# Main dashboard
# -------------------------
left, right = st.columns([1.35, 1.0], gap="large")

with left:
    st.subheader("Torque & control response")
    torque_df = pd.DataFrame(
        {
            "Item": ["Required torque", "Available torque", "Motor wheel torque", "Rider torque"],
            "Torque (Nm)": [
                float(result["required"]),
                float(result["available"]),
                float(result["motor_torque"]),
                RIDER_TORQUE_NM,
            ],
        }
    )
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=torque_df["Torque (Nm)"],
            y=torque_df["Item"],
            orientation="h",
            text=[f"{v:.1f} Nm" for v in torque_df["Torque (Nm)"]],
            textposition="auto",
        )
    )
    fig.update_layout(
        height=330,
        margin=dict(l=10, r=20, t=20, b=20),
        paper_bgcolor="#111827",
        plot_bgcolor="#111827",
        font=dict(color="#E5E7EB"),
        xaxis=dict(gridcolor="#243244", zerolinecolor="#334155"),
        yaxis=dict(gridcolor="#111827"),
        showlegend=False,
    )
    st.plotly_chart(fig, use_container_width=True)

    st.subheader("Motor RPM response")
    rpm_fig = go.Figure()
    rpm_fig.add_trace(
        go.Indicator(
            mode="gauge+number+delta",
            value=float(result["actual_rpm"]),
            delta={"reference": float(result["target_rpm"]), "valueformat": ".0f"},
            title={"text": "Actual RPM vs Target RPM"},
            gauge={
                "axis": {"range": [0, MAX_MOTOR_RPM]},
                "bar": {"thickness": 0.30},
                "threshold": {
                    "line": {"width": 4},
                    "thickness": 0.75,
                    "value": float(result["target_rpm"]),
                },
            },
        )
    )
    rpm_fig.update_layout(
        height=300,
        margin=dict(l=10, r=20, t=20, b=20),
        paper_bgcolor="#111827",
        font=dict(color="#E5E7EB"),
    )
    st.plotly_chart(rpm_fig, use_container_width=True)

with right:
    st.subheader("Live drivetrain telemetry")
    telemetry = pd.DataFrame(
        [
            ["Target motor RPM", f"{float(result['target_rpm']):.0f} rpm"],
            ["Actual motor RPM", f"{float(result['actual_rpm']):.0f} rpm"],
            ["Mapped current", current_text(float(result["current"]))],
            ["Cadence / carrier", f"{CADENCE_RPM:.0f} rpm"],
            ["Ring gear RPM", f"{float(result['ring']):.1f} rpm"],
            ["Chainring / sun RPM", f"{float(result['chainring']):.1f} rpm"],
            ["Wheel RPM", f"{float(result['wheel']):.1f} rpm"],
            ["Speed", f"{float(result['speed']):.1f} km/h"],
            ["Ring gear torque", f"{float(result['ring_torque']):.1f} Nm"],
            ["Motor wheel torque", f"{float(result['motor_torque']):.1f} Nm"],
            ["Rider wheel torque", f"{RIDER_TORQUE_NM:.1f} Nm"],
            ["Available torque", f"{float(result['available']):.1f} Nm"],
            ["Required torque", f"{float(result['required']):.2f} Nm"],
            ["Torque margin", f"{float(result['margin']):+.2f} Nm"],
            ["Controller decision", str(result["decision"])],
        ],
        columns=["Parameter", "Value"],
    )
    st.dataframe(telemetry, use_container_width=True, hide_index=True, height=560)

# -------------------------
# Current map table
# -------------------------
st.subheader("Current map table")
current_df = pd.DataFrame(
    {
        mode: [current_text(CURRENT_MAP[mode][rpm]) for rpm in MOTOR_STEPS[1:]]
        for mode in ["A", "B", "C", "D", "E", "F", "X"]
    },
    index=[str(rpm) for rpm in MOTOR_STEPS[1:]],
)
current_df.index.name = "RPM"

active_rpm = sim.target_motor_rpm
active_mode = sim.mode


def highlight_active_cell(data: pd.DataFrame) -> pd.DataFrame:
    styles = pd.DataFrame("", index=data.index, columns=data.columns)
    if active_rpm > 0 and str(active_rpm) in styles.index and active_mode in styles.columns:
        styles.loc[str(active_rpm), active_mode] = "background-color: #E0F2FE; color: #0B57D0; font-weight: 800;"
        styles.loc[str(active_rpm), :] = styles.loc[str(active_rpm), :].mask(
            styles.loc[str(active_rpm), :] == "",
            "background-color: #172554; color: #93C5FD; font-weight: 700;",
        )
        styles.loc[:, active_mode] = styles.loc[:, active_mode].mask(
            styles.loc[:, active_mode] == "",
            "background-color: #0F172A; color: #60A5FA; font-weight: 700;",
        )
    return styles

styled_df = current_df.style.apply(highlight_active_cell, axis=None)
st.dataframe(styled_df, use_container_width=True)
st.markdown("<div class='table-note'>Active cell = selected RPM × selected mode. F mode 640 RPM is fixed at 4A.</div>", unsafe_allow_html=True)

# -------------------------
# Technical explanation
# -------------------------
with st.expander("Technical relation used in this demo"):
    st.markdown(
        f"""
- Ring gear RPM = motor RPM / {WORM_REDUCTION:.0f}
- Chainring / sun RPM = 3 × cadence + 2 × ring gear RPM
- Wheel RPM = chainring RPM × {CHAINRING_TEETH:.0f}T / {REAR_SPROCKET_TEETH:.0f}T
- Speed = wheel RPM × wheel circumference × 60 / 1000
- Motor ring torque = Kt × current × worm reduction × worm efficiency
- Motor wheel torque = ring torque × ring RPM / wheel RPM
- Available wheel torque = motor wheel torque + rider torque
- Flat-road required torque baseline is 6 Nm.
"""
    )

st.caption("Atom1 / SS1 Streamlit Investor Demo · Converted from the original tkinter GUI version.")
