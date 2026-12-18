"""Streamlit front end for Thought Frameworks Interviewer.

Run the FastAPI backend first, then:
    streamlit run frontend/streamlit_app.py
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import streamlit as st

from landing import render_landing

st.set_page_config(page_title="Thought Frameworks Interviewer", page_icon="🎤", layout="wide")

# Streamlit Cloud keeps secrets in st.secrets. Copy them to environment
# variables so the backend can read them too.
def _load_secrets() -> None:
    from collections.abc import Mapping

    flat: dict[str, str] = {}

    def walk(mapping: Mapping) -> None:
        for key, value in mapping.items():
            name = str(key).strip()
            if isinstance(value, Mapping):
                walk(value)
            elif isinstance(value, bool):
                flat[name] = "true" if value else "false"
            elif isinstance(value, (str, int, float)):
                flat[name] = str(value).strip()

    try:
        walk(st.secrets)
    except Exception:
        return
    # Accept lowercase or mixed-case secret names.
    for key, value in list(flat.items()):
        flat.setdefault(key.upper(), value)
    for key, value in flat.items():
        if value:
            os.environ[key] = value


_load_secrets()


def _port_open(host: str, port: int) -> bool:
    import socket

    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


@st.cache_resource(show_spinner=False)
def _start_local_backend() -> str:
    """Start the FastAPI backend inside this process when no backend is running."""
    if _port_open("127.0.0.1", 8000):
        return "already-running"
    import sys
    import threading

    root = str(Path(__file__).resolve().parent.parent)
    if root not in sys.path:
        sys.path.insert(0, root)
    try:
        import uvicorn
        from app.main import app as backend_app

        config = uvicorn.Config(
            backend_app, host="127.0.0.1", port=8000, log_level="warning"
        )
        server = uvicorn.Server(config)
        threading.Thread(target=server.run, daemon=True).start()
        for _ in range(50):
            if _port_open("127.0.0.1", 8000):
                return "started"
            time.sleep(0.1)
        return "failed"
    except Exception as exc:
        return f"failed: {exc}"


_configured_api = (os.getenv("API_BASE_URL") or os.getenv("API_ROOT") or "").strip()
_is_external = bool(_configured_api) and "127.0.0.1" not in _configured_api and "localhost" not in _configured_api
if not _is_external:
    _start_local_backend()

API_ROOT = os.getenv("API_ROOT", "http://127.0.0.1:8000")
API_BASE = os.getenv("API_BASE_URL", f"{API_ROOT}/api/v1")
REQUEST_TIMEOUT = 120.0
MAX_FILE_MB = int(os.getenv("MAX_RESUME_SIZE_MB", "3"))

SAMPLE_ROLES = [
    "Python Developer",
    "Data Analyst",
    "Business Analyst",
    "UX Designer",
    "Java Developer",
    "Frontend Developer",
    "Machine Learning Engineer",
    "Product Manager",
]

ROLE_FILE = Path(__file__).with_name("custom_roles.json")

DEFAULTS = {
    "step": "landing",
    "session_id": None,
    "candidate_name": "",
    "target_role": "",
    "profile": None,
    "screening": {},
    "questions": [],
    "chat": [],
    "current_question": None,
    "mode": None,
    "report": None,
    "total_questions": 0,
    "answered_questions": 0,
    "video_available": False,
    "video_connection": None,
    "error": None,
    "notice": None,
    "hr_email_status": None,
    "hr_email": "",
}
for key, value in DEFAULTS.items():
    st.session_state.setdefault(key, value)
st.session_state.setdefault("auth_user", None)
st.session_state.setdefault("demo_mode", False)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def api_call(method: str, path: str, **kwargs):
    try:
        response = httpx.request(method, f"{API_BASE}{path}", timeout=REQUEST_TIMEOUT, **kwargs)
    except httpx.HTTPError:
        return None, (
            "Cannot reach the backend. Start it with: "
            "uvicorn app.main:app --reload --port 8000"
        )
    if response.status_code == 204:
        return {}, None
    try:
        data = response.json()
    except ValueError:
        return None, "The backend returned an unexpected response."
    if response.status_code >= 400:
        error = data.get("error") if isinstance(data, dict) else None
        message = (error or {}).get("message") or "The request failed. Please retry."
        return None, message
    return data, None


def _read_saved_roles() -> list[str]:
    try:
        raw = json.loads(ROLE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    return [str(item).strip() for item in raw if str(item).strip()]


def role_options() -> list[str]:
    """Common roles, then roles the user typed in an earlier visit."""
    options = list(SAMPLE_ROLES)
    seen = {role.lower() for role in options}
    for role in _read_saved_roles():
        if role.lower() not in seen:
            options.append(role)
            seen.add(role.lower())
    return options


def remember_role(role: str) -> None:
    """Save a typed role so it appears in the Target role list next time."""
    role = " ".join(role.split())
    if not role:
        return
    if any(role.lower() == common.lower() for common in SAMPLE_ROLES):
        return
    saved = _read_saved_roles()
    if any(role.lower() == item.lower() for item in saved):
        return
    saved.append(role)
    try:
        ROLE_FILE.write_text(json.dumps(saved, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def go(step: str) -> None:
    st.session_state.step = step
    st.rerun()


def rajesh_typing(delay: float = 1.5) -> None:
    """Show a short 'Rajesh is typing...' indicator before a message appears."""
    placeholder = st.empty()
    placeholder.markdown("**Rajesh is typing...**")
    time.sleep(delay)
    placeholder.empty()


def reset_all() -> None:
    for key, value in DEFAULTS.items():
        st.session_state[key] = value
    st.rerun()


def error_box(message: str | None) -> None:
    if message:
        st.error(message)


def progress_label(question: dict | None, answered: int, total: int) -> str:
    if total <= 0:
        return "Preparing the interview"
    position = (question or {}).get("sequence_number") or (answered + 1)
    return f"Question {min(position, total)} of {total}"


def fetch_session() -> dict | None:
    if not st.session_state.session_id:
        return None
    data, error = api_call("GET", f"/interviews/{st.session_state.session_id}")
    if error:
        st.session_state.error = error
        return None
    return data


def score_band(score: float) -> str:
    if score <= 20:
        return "Needs significant improvement"
    if score <= 40:
        return "Beginner performance"
    if score <= 60:
        return "Developing"
    if score <= 80:
        return "Good"
    return "Strong"


def format_ist(value) -> str:
    """Show a saved date and time in Indian Standard Time."""
    if not value:
        return ""
    raw = str(value).strip()
    if not raw:
        return ""
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return raw[:10]
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    ist = parsed.astimezone(timezone(timedelta(hours=5, minutes=30)))
    hour = ist.strftime("%I:%M %p").lstrip("0")
    return f"{ist.day} {ist.strftime('%b %Y')}, {hour} IST"


def is_valid_email(value: str) -> bool:
    """Return True when the text looks like an email address."""
    value = (value or "").strip()
    if not value or any(ch.isspace() for ch in value) or value.count("@") != 1:
        return False
    local, domain = value.split("@", 1)
    return bool(local and "." in domain and not domain.startswith(".") and not domain.endswith("."))


def send_report_to_hr(report: dict, to_email: str) -> None:
    """Send the report to the email address the user typed."""
    with st.spinner("Sending the report by email..."):
        data, error = api_call(
            "POST",
            f"/interviews/{st.session_state.session_id}/email-report",
            json={"hr_email": to_email},
        )
    if error or not data or not data.get("sent"):
        st.session_state.hr_email_status = {
            "sent": False,
            "to": "",
            "message": error or "The email could not be sent.",
        }
        return
    st.session_state.hr_email_status = {
        "sent": True,
        "to": data.get("to", ""),
        "message": data.get("message", "Report sent."),
    }


def render_header() -> None:
    st.markdown(
        """
        <style>
        .block-container {padding-top: 4.5rem; max-width: 1080px;}
        .hero-title {font-size: 2.6rem; font-weight: 700; margin-bottom: 0.2rem;}
        .hero-sub {color: #6b7280; font-size: 1.05rem; margin-bottom: 1.4rem;}
        .chip {display:inline-block; padding: 0.15rem 0.6rem; margin: 0.1rem 0.25rem 0.1rem 0;
               border-radius: 999px; background: #eef2ff; color: #3730a3; font-size: 0.8rem;}
        .card-note {color:#6b7280; font-size:0.85rem;}
        .video-stage {background: linear-gradient(135deg,#0f172a,#1e3a8a); border-radius: 14px;
               height: 220px; display:flex; align-items:center; justify-content:center;
               color:#c7d2fe; font-size:1rem; flex-direction:column; gap:0.4rem;}
        .st-key-start_video_interview button {
               background-color: #0B1F3A !important; background-image: none !important;
               border: 1px solid #0B1F3A !important; color: #ffffff; font-weight: 600;}
        .st-key-start_video_interview button:hover {
               background-color: #102B4E !important; background-image: none !important;
               border-color: #102B4E !important; color: #ffffff;}
        .st-key-start_video_interview button p {color: #ffffff;}
        /* Make all dashboard buttons use the same blue as the landing page */
        .stButton > button, .stFormSubmitButton > button, .stDownloadButton > button {
               background-color: #0B1F3A !important; border: 1px solid #0B1F3A !important;
               color: #ffffff !important; font-weight: 600 !important;}
        .stButton > button:hover, .stFormSubmitButton > button:hover, .stDownloadButton > button:hover {
               background-color: #102B4E !important; border-color: #102B4E !important; color: #ffffff !important;}
        .stButton > button p, .stFormSubmitButton > button p, .stDownloadButton > button p {
               color: #ffffff !important;}
        .stButton > button:disabled, .stFormSubmitButton > button:disabled, .stDownloadButton > button:disabled {
               background-color: #9ca3af !important; border-color: #9ca3af !important;
               color: #ffffff !important; opacity: 0.6; cursor: not-allowed;}
        .stButton > button:disabled p, .stFormSubmitButton > button:disabled p, .stDownloadButton > button:disabled p {
               color: #ffffff !important;}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_sidebar() -> None:
    with st.sidebar:
        st.markdown("### Thought Frameworks Interviewer")
        st.caption("Resume-aware mock interviews with a Groq-powered interviewer.")
        if st.session_state.session_id:
            st.divider()
            st.write(f"**Candidate:** {st.session_state.candidate_name}")
            st.write(f"**Role:** {st.session_state.target_role}")
            if st.session_state.total_questions:
                st.write(
                    f"**Progress:** {st.session_state.answered_questions}"
                    f" / {st.session_state.total_questions} answered"
                )
            st.caption(f"Session: `{st.session_state.session_id}`")
        if st.session_state.step == "interview":
            st.divider()
            if st.button(
                "Finish and see my feedback",
                type="primary",
                use_container_width=True,
                key="sidebar_finish",
            ):
                finish_interview()
        st.divider()
        if st.button("Start over", use_container_width=True):
            reset_all()
        if st.button("Log out", use_container_width=True):
            st.session_state.auth_user = None
            st.session_state.demo_mode = False
            reset_all()
        st.caption("Practice feedback only. This is not a hiring decision.")


def render_step_indicator(step: str) -> None:
    steps = ["details", "upload", "summary", "screening", "mode", "interview", "results"]
    if step not in steps:
        return
    index = steps.index(step)
    percent = ((index + 1) / len(steps)) * 100
    st.markdown(
        f'<div style="margin:0 0 1rem 0;">'
        f'<div style="font-size:1rem;font-weight:600;color:#0B1F3A;line-height:1.6;'
        f'margin-bottom:0.35rem;overflow:visible;white-space:normal;">'
        f'Step {index + 1} of {len(steps)}</div>'
        f'<div style="height:8px;background:#e5e7eb;border-radius:999px;overflow:hidden;">'
        f'<div style="height:100%;width:{percent:.1f}%;background:#0B1F3A;"></div>'
        f'</div></div>',
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Screens
# ---------------------------------------------------------------------------
def login_screen() -> None:
    left, center, right = st.columns([1, 2, 1])
    with center:
        st.markdown('<div class="hero-title">Log in to your account</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="hero-sub">Use your email and password to continue.</div>',
            unsafe_allow_html=True,
        )
        with st.container(border=True):
            with st.form("login_form"):
                email = st.text_input("Email", placeholder="you@example.com")
                password = st.text_input("Password", type="password")
                submitted = st.form_submit_button("Log in", type="primary", use_container_width=True)
    if submitted:
        if not email.strip() or not password:
            st.error("Please enter your email and password.")
            return
        data, error = api_call(
            "POST", "/auth/login", json={"email": email.strip(), "password": password}
        )
        if error:
            st.error(error)
            return
        st.session_state.auth_user = data.get("email") or email.strip().lower()
        st.session_state.demo_mode = False
        go("welcome")

    st.divider()
    left, right = st.columns(2)
    with left:
        if st.button("Try Demo", use_container_width=True):
            st.session_state.demo_mode = True
            st.session_state.auth_user = None
            go("welcome")
    with right:
        if st.button("Create an account", use_container_width=True):
            go("signup")


def signup_screen() -> None:
    left, center, right = st.columns([1, 2, 1])
    with center:
        st.markdown('<div class="hero-title">Create your account</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="hero-sub">Sign up to save your progress and start practising.</div>',
            unsafe_allow_html=True,
        )
        with st.container(border=True):
            with st.form("signup_form"):
                name = st.text_input("Full name", placeholder="Your name")
                email = st.text_input("Email", placeholder="you@example.com")
                password = st.text_input("Password", type="password")
                confirm = st.text_input("Confirm password", type="password")
                submitted = st.form_submit_button("Create account", type="primary", use_container_width=True)
    if submitted:
        if not name.strip() or not email.strip() or not password:
            st.error("Please fill in all fields.")
            return
        if password != confirm:
            st.error("The passwords do not match.")
            return
        data, error = api_call(
            "POST",
            "/auth/signup",
            json={"name": name.strip(), "email": email.strip(), "password": password},
        )
        if error:
            st.error(error)
            return
        st.session_state.auth_user = data.get("email") or email.strip().lower()
        st.session_state.demo_mode = False
        go("welcome")

    st.divider()
    left, right = st.columns(2)
    with left:
        if st.button("Try Demo", use_container_width=True):
            st.session_state.demo_mode = True
            st.session_state.auth_user = None
            go("welcome")
    with right:
        if st.button("I already have an account", use_container_width=True):
            go("login")


def welcome_screen() -> None:
    st.markdown('<div class="hero-title">Thought Frameworks Interviewer</div>', unsafe_allow_html=True)
    st.markdown(
 '<div class="hero-sub">Practise a real interview for your target role, using your own resume.</div>',
        unsafe_allow_html=True,
    )
    left, right = st.columns([3, 2])
    with left:
        st.write(
            "Upload a PDF resume, choose a role, and answer questions one at a time. "
            "You get a structured report with a score, category scores, strengths, "
            "and clear next steps."
        )
        bullets = [
            "Questions built from your resume and the role you choose.",
            "Text interview, plus a video call with a live interviewer when video is set up.",
            "A rubric-based report at the end, not just a single number.",
        ]
        for item in bullets:
            st.markdown(f"- {item}")
        if st.button("Start Interview", type="primary", use_container_width=False):
            go("details")
    with right:
        st.info(
            "This tool gives AI-generated practice feedback. It is not a hiring decision, "
            "and AI evaluation can be imperfect. Your resume text is sent to the Groq API "
            "for processing."
        )

    healthy = False
    try:
        response = httpx.get(f"{API_ROOT}/health", timeout=5.0)
        healthy = response.status_code == 200
    except httpx.HTTPError:
        healthy = False
    if not healthy:
        st.warning(
            "The backend is not reachable. Start it with "
            "`uvicorn app.main:app --port 8000`, then reload this page."
        )


def details_screen() -> None:
    render_step_indicator("details")
    st.header("Your details")
    st.caption("We use this only for the practice interview and report.")

    with st.form("candidate_details"):
        name = st.text_input("Full name", value=st.session_state.candidate_name, max_chars=120)
        role_choice = st.selectbox(
            "Target role",
            role_options(),
            index=None,
            placeholder="Choose a role or type a new one below",
        )
        role_custom = st.text_input(
            "Or type another role",
            max_chars=160,
            help="A role you type here is added to the Target role list next time.",
        )
        submitted = st.form_submit_button("Continue", type="primary")

    if submitted:
        candidate_name = " ".join(name.split())
        target_role = " ".join((role_custom or role_choice or "").split())
        if not candidate_name:
            st.error("Please enter your name.")
            return
        if not target_role:
            st.error("Please choose or type a target role.")
            return
        data, error = api_call(
            "POST",
            "/interviews",
            json={"candidate_name": candidate_name, "target_role": target_role},
        )
        if error:
            st.error(error)
            return
        st.session_state.session_id = data["session_id"]
        st.session_state.candidate_name = data["candidate_name"]
        st.session_state.target_role = data["target_role"]
        remember_role(data["target_role"])
        go("upload")


def upload_screen() -> None:
    render_step_indicator("upload")
    st.header("Upload your resume")
    st.caption(
        f"PDF only, up to {MAX_FILE_MB} MB. Text-based PDFs work best; scanned images are not supported yet."
    )
    uploaded = st.file_uploader("Resume (PDF)", type=["pdf"], accept_multiple_files=False)

    if uploaded is not None:
        size_mb = len(uploaded.getvalue()) / (1024 * 1024)
        st.write(f"**{uploaded.name}** — {size_mb:.2f} MB")
        processing = st.checkbox("I agree to send my resume text to the Groq API for processing.", value=True)
        if st.button("Process resume", type="primary", disabled=not processing):
            with st.spinner("Reading your resume and building your profile..."):
                data, error = api_call(
                    "POST",
                    f"/interviews/{st.session_state.session_id}/resume",
                    files={"file": (uploaded.name, uploaded.getvalue(), "application/pdf")},
                )
            if error:
                st.error(error)
                st.info("You can upload a different file, or continue with a role-based interview later.")
                return
            st.session_state.profile = data["profile"]
            st.session_state.error = None
            go("summary")

    st.divider()
    if st.button("Back"):
        go("details")


def summary_screen() -> None:
    render_step_indicator("summary")
    st.header("Resume summary")
    st.caption("Check what we found. Questions will only use these details.")
    profile = st.session_state.profile or {}
    if not any(profile.get(key) for key in ("summary", "skills", "projects", "education", "experience")):
        st.warning(
            "We could not find much structured detail in this resume. "
            "The interview will use role-based questions."
        )
    if profile.get("summary"):
        st.write(profile["summary"])

    columns = st.columns(2)
    sections = [
        ("Skills", "skills"),
        ("Tools and technologies", "tools"),
        ("Projects", "projects"),
        ("Education", "education"),
        ("Experience and internships", "experience"),
        ("Certifications", "certifications"),
    ]
    for index, (title, key) in enumerate(sections):
        with columns[index % 2]:
            st.subheader(title)
            items = profile.get(key) or []
            if items:
                for item in items[:8]:
                    st.markdown(f"- {item}")
            else:
                st.caption("Not found in the resume.")
            st.write("")

    st.info("AI extraction can miss details. This summary is not editable in this version.")
    left, right = st.columns([1, 1])
    with left:
        if st.button("Continue to candidate screening", type="primary"):
            go("screening")
    with right:
        if st.button("Upload a different resume"):
            st.session_state.profile = None
            go("upload")


YES_NO_OPTIONS = ["Yes", "No"]


def _screening_text(saved: dict, key: str) -> str:
    return str(saved.get(key, "") or "")


def _screening_index(saved: dict, key: str, options: list[str]):
    value = saved.get(key)
    return options.index(value) if value in options else None


def screening_screen() -> None:
    render_step_indicator("screening")
    st.header("Candidate Screening")
    st.caption("Please answer all questions before you continue to the interview.")
    saved = st.session_state.screening or {}
    women_options = ["Yes", "No", "Not applicable"]

    with st.form("candidate_screening_form"):
        st.subheader("Experience and technical background")
        col1, col2 = st.columns(2)
        total_experience = col1.text_input(
            "Total Years of Experience",
            value=_screening_text(saved, "total_experience"),
            placeholder="For example: 5 years",
        )
        relevant_experience = col2.text_input(
            "Relevant Experience",
            value=_screening_text(saved, "relevant_experience"),
            placeholder="For example: 3 years",
        )
        col1, col2 = st.columns(2)
        technical_stacks = col1.text_area(
            "Technical Stacks",
            value=_screening_text(saved, "technical_stacks"),
            placeholder="List the tools and technologies you have used",
            height=90,
        )
        domain_experience = col2.text_area(
            "Domain Experience",
            value=_screening_text(saved, "domain_experience"),
            placeholder="List the industries or domains you have worked in",
            height=90,
        )
        hands_on_experience = st.text_area(
            "Hands-on Experience",
            value=_screening_text(saved, "hands_on_experience"),
            placeholder="Describe the work you have done yourself",
            height=90,
        )

        st.subheader("Leadership and stakeholder experience")
        col1, col2 = st.columns(2)
        team_management = col1.selectbox(
            "Team Management Experience",
            YES_NO_OPTIONS,
            index=_screening_index(saved, "team_management", YES_NO_OPTIONS),
            placeholder="Select Yes or No",
        )
        team_size = col2.text_input(
            "Team Size Managed",
            value=_screening_text(saved, "team_size"),
            placeholder="Type the team size, or Not applicable",
        )
        col1, col2 = st.columns(2)
        stakeholder_management = col1.selectbox(
            "Stakeholder Management Experience",
            YES_NO_OPTIONS,
            index=_screening_index(saved, "stakeholder_management", YES_NO_OPTIONS),
            placeholder="Select Yes or No",
        )
        multiple_geographies = col2.selectbox(
            "Multiple Geographical Business Exposure",
            YES_NO_OPTIONS,
            index=_screening_index(saved, "multiple_geographies", YES_NO_OPTIONS),
            placeholder="Select Yes or No",
        )
        geographies = st.text_input(
            "Geographies / Regions Handled",
            value=_screening_text(saved, "geographies"),
            placeholder="Type the regions, or Not applicable",
        )
        col1, col2 = st.columns(2)
        cross_functional = col1.text_input(
            "Cross-functional Team Management",
            value=_screening_text(saved, "cross_functional"),
            placeholder="Type Yes/No or details",
        )
        client_management = col2.text_input(
            "Client Interaction & Management Experience",
            value=_screening_text(saved, "client_management"),
            placeholder="Type Yes/No or details",
        )

        st.subheader("Compensation and availability")
        col1, col2 = st.columns(2)
        current_ctc = col1.text_input(
            "Current CTC",
            value=_screening_text(saved, "current_ctc"),
            placeholder="For example: 8 LPA",
        )
        expected_ctc = col2.text_input(
            "Expected CTC (ECTC)",
            value=_screening_text(saved, "expected_ctc"),
            placeholder="For example: 12 LPA",
        )
        col1, col2 = st.columns(2)
        notice_period = col1.text_input(
            "Notice Period (NP)",
            value=_screening_text(saved, "notice_period"),
            placeholder="For example: 60 days",
        )
        last_working_date = col2.text_input(
            "Last Working Date (LWD)",
            value=_screening_text(saved, "last_working_date"),
            placeholder="DD-MM-YYYY or Not applicable",
        )
        col1, col2 = st.columns(2)
        current_location = col1.text_input(
            "Current Location",
            value=_screening_text(saved, "current_location"),
            placeholder="City, State",
        )
        preferred_location = col2.text_input(
            "Preferred Work Location",
            value=_screening_text(saved, "preferred_location"),
            placeholder="City, State",
        )
        joining_availability = st.selectbox(
            "Joining Availability",
            ["Immediate", "Serving Notice Period", "Other"],
            index=_screening_index(
                saved,
                "joining_availability",
                ["Immediate", "Serving Notice Period", "Other"],
            ),
            placeholder="Select availability",
        )
        col1, col2 = st.columns(2)
        offer_in_hand = col1.selectbox(
            "Offer in Hand",
            YES_NO_OPTIONS,
            index=_screening_index(saved, "offer_in_hand", YES_NO_OPTIONS),
            placeholder="Select Yes or No",
        )
        offer_under_discussion = col2.selectbox(
            "Offer Under Discussion",
            YES_NO_OPTIONS,
            index=_screening_index(saved, "offer_under_discussion", YES_NO_OPTIONS),
            placeholder="Select Yes or No",
        )
        offer_details = st.text_input(
            "Offer Details",
            value=_screening_text(saved, "offer_details"),
            placeholder="Offered CTC / Expected Joining Date, or Not applicable",
        )
        reason_exploring = st.text_area(
            "Reason for Exploring Other Opportunities",
            value=_screening_text(saved, "reason_exploring"),
            placeholder=("If you hold an offer, why are you still looking for a change? "
                         "Write Not applicable if you do not hold an offer."),
            height=90,
        )

        st.subheader("Profile assessment")
        communication_skills = st.text_area(
            "Communication Skills",
            value=_screening_text(saved, "communication_skills"),
            placeholder="Describe your communication skills",
            height=80,
        )
        overall_assessment = st.text_area(
            "Overall Profile Assessment",
            value=_screening_text(saved, "overall_assessment"),
            placeholder="Give your overall profile assessment",
            height=80,
        )
        interest_level = st.text_input(
            "Candidate's Interest Level",
            value=_screening_text(saved, "interest_level"),
            placeholder="For example: High, Medium, or Low",
        )
        family_details = st.text_area(
            "Additional Relevant Family Details Information",
            value=_screening_text(saved, "family_details"),
            placeholder="Type details, or Not applicable",
            height=80,
        )
        col1, col2 = st.columns(2)
        travel_flexibility = col1.selectbox(
            "Travel Flexibility to Office",
            YES_NO_OPTIONS,
            index=_screening_index(saved, "travel_flexibility", YES_NO_OPTIONS),
            placeholder="Select Yes or No",
        )
        shift_flexibility = col2.text_input(
            "Work Location / Shift Flexibility",
            value=_screening_text(saved, "shift_flexibility"),
            placeholder="For example: Open to relocation or night shift",
        )

        st.subheader("If Women Hire")
        st.caption("Answer these questions if they apply to you. Choose 'Not applicable' if they do not.")
        is_married = st.selectbox(
            "Is she married?",
            women_options,
            index=_screening_index(saved, "is_married", women_options),
            placeholder="Select an option",
        )
        has_children = st.selectbox(
            "Does she have children?",
            women_options,
            index=_screening_index(saved, "has_children", women_options),
            placeholder="Select an option",
        )
        children_caretaker = st.text_input(
            "If yes, who takes care of them?",
            value=_screening_text(saved, "children_caretaker"),
            placeholder="Type details, or Not applicable",
        )

        submitted = st.form_submit_button("Continue to interview mode", type="primary")

    if submitted:
        answers = {
            "total_experience": total_experience.strip(),
            "relevant_experience": relevant_experience.strip(),
            "technical_stacks": technical_stacks.strip(),
            "domain_experience": domain_experience.strip(),
            "hands_on_experience": hands_on_experience.strip(),
            "team_management": team_management or "",
            "team_size": team_size.strip(),
            "stakeholder_management": stakeholder_management or "",
            "multiple_geographies": multiple_geographies or "",
            "geographies": geographies.strip(),
            "cross_functional": cross_functional.strip(),
            "client_management": client_management.strip(),
            "current_ctc": current_ctc.strip(),
            "expected_ctc": expected_ctc.strip(),
            "notice_period": notice_period.strip(),
            "last_working_date": last_working_date.strip(),
            "current_location": current_location.strip(),
            "preferred_location": preferred_location.strip(),
            "joining_availability": joining_availability or "",
            "offer_in_hand": offer_in_hand or "",
            "offer_under_discussion": offer_under_discussion or "",
            "offer_details": offer_details.strip(),
            "reason_exploring": reason_exploring.strip(),
            "communication_skills": communication_skills.strip(),
            "overall_assessment": overall_assessment.strip(),
            "interest_level": interest_level.strip(),
            "family_details": family_details.strip(),
            "travel_flexibility": travel_flexibility or "",
            "shift_flexibility": shift_flexibility.strip(),
            "is_married": is_married or "",
            "has_children": has_children or "",
            "children_caretaker": children_caretaker.strip(),
        }
        required_labels = {
            "total_experience": "Total Years of Experience",
            "relevant_experience": "Relevant Experience",
            "technical_stacks": "Technical Stacks",
            "domain_experience": "Domain Experience",
            "hands_on_experience": "Hands-on Experience",
            "team_management": "Team Management Experience",
            "team_size": "Team Size Managed",
            "stakeholder_management": "Stakeholder Management Experience",
            "multiple_geographies": "Multiple Geographical Business Exposure",
            "geographies": "Geographies / Regions Handled",
            "cross_functional": "Cross-functional Team Management",
            "client_management": "Client Interaction & Management Experience",
            "current_ctc": "Current CTC",
            "expected_ctc": "Expected CTC (ECTC)",
            "notice_period": "Notice Period (NP)",
            "last_working_date": "Last Working Date (LWD)",
            "current_location": "Current Location",
            "preferred_location": "Preferred Work Location",
            "joining_availability": "Joining Availability",
            "offer_in_hand": "Offer in Hand",
            "offer_under_discussion": "Offer Under Discussion",
            "offer_details": "Offer Details",
            "reason_exploring": "Reason for Exploring Other Opportunities",
            "communication_skills": "Communication Skills",
            "overall_assessment": "Overall Profile Assessment",
            "interest_level": "Candidate's Interest Level",
            "family_details": "Additional Relevant Family Details Information",
            "travel_flexibility": "Travel Flexibility to Office",
            "shift_flexibility": "Work Location / Shift Flexibility",
            "is_married": "Is she married?",
            "has_children": "Does she have children?",
            "children_caretaker": "If yes, who takes care of them?",
        }
        missing = [label for key, label in required_labels.items() if not answers[key]]
        if missing:
            st.error("Please answer every question before you continue.")
            st.warning("Still needed: " + ", ".join(missing))
            return
        st.session_state.screening = answers
        go("mode")

    st.divider()
    if st.button("Back to resume summary"):
        go("summary")


def mode_screen() -> None:
    render_step_indicator("mode")
    st.header("Choose your interview mode")
    st.caption(
        "You can add an HR email now. It is optional. After the interview, you can "
        "also send the report from the report page."
    )
    hr_email_input = st.text_input(
        "HR email (optional)",
        value=st.session_state.get("hr_email", ""),
        placeholder="hr@company.com",
        help=(
            "We will email the report, score, feedback, date and time to this address "
            "when the interview ends. You can also send it later from the report page."
        ),
        key="mode_hr_email_input",
    )
    st.session_state.hr_email = (hr_email_input or "").strip()
    if st.session_state.hr_email and not is_valid_email(st.session_state.hr_email):
        st.warning("Type a valid HR email address, or leave the box empty.")
    session = fetch_session()
    video_available = bool(session.get("video_available")) if session else False
    st.session_state.video_available = video_available

    text_col, video_col = st.columns(2)
    with text_col:
        with st.container(border=True):
            st.markdown(
                '<div style="color:#0B1F3A;margin-bottom:6px;">'
                '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg></div>',
                unsafe_allow_html=True,
            )
            st.subheader("Text Interview")
            st.write("Chat with Rajesh, your interviewer. Type your answers.")
            st.caption("Best for a quick, focused practice session. Works without video.")
            if st.button("Start text interview", type="primary", use_container_width=True):
                start_interview("text")

    with video_col:
        with st.container(border=True):
            st.markdown(
                '<div style="color:#0B1F3A;margin-bottom:6px;">'
                '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="23 7 16 12 23 17 23 7"/><rect x="1" y="5" width="15" height="14" rx="2"/></svg></div>',
                unsafe_allow_html=True,
            )
            st.subheader("Video Interview")
            if video_available:
                st.write("Talk with Rajesh, your video interviewer. You do not need to type.")
                st.caption(
                    "The call opens on this page. Your microphone and camera are only requested "
                    "after you start the call."
                )
                if st.button(
                    "Start video interview",
                    type="primary",
                    use_container_width=True,
                    key="start_video_interview",
                ):
                    start_interview("video")
            else:
                st.write("Video interviews are temporarily unavailable.")
                st.caption("The video service is not set up. Please use text mode.")

    st.divider()
    if st.button("Back to candidate screening"):
        go("screening")


def start_interview(mode: str) -> None:
    hr_email = (st.session_state.get("hr_email") or "").strip()
    if hr_email and not is_valid_email(hr_email):
        st.error("The HR email address is not valid. Fix it, or leave the box empty.")
        return
    st.session_state.hr_email_status = None
    st.session_state.video_connection = None
    with st.spinner("Preparing your questions with Groq..."):
        plan_data, plan_error = api_call("POST", f"/interviews/{st.session_state.session_id}/plan")
        if plan_error:
            st.error(plan_error)
            st.info("Your resume is safe. You can retry the question generation.")
            return
        st.session_state.questions = plan_data["questions"]
        st.session_state.total_questions = len(plan_data["questions"])

        start_data, start_error = api_call(
            "POST",
            f"/interviews/{st.session_state.session_id}/start",
            json={"mode": mode},
        )
        if start_error:
            st.error(start_error)
            return

    st.session_state.mode = start_data["mode"]
    st.session_state.current_question = start_data.get("current_question")
    st.session_state.answered_questions = start_data.get("answered_questions", 0)
    st.session_state.chat = []
    if st.session_state.current_question:
        rajesh_typing()
        st.session_state.chat.append(
            {"role": "assistant", "content": st.session_state.current_question["question"]}
        )
    if st.session_state.mode == "video":
        with st.spinner("Opening the video room..."):
            connection, connection_error = open_video_room()
        if connection_error:
            st.error(connection_error)
            st.info("The questions are ready. Please use text mode instead.")
            return
    go("interview")


VIDEO_ROOM_CSS = """
<style>
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"],
[data-testid="stToolbar"], [data-testid="stDecoration"],
[data-testid="stStatusWidget"], [data-testid="stHeader"],
#MainMenu, footer {display: none !important;}
[data-testid="stAppViewContainer"], [data-testid="stMain"] {padding-top: 0 !important;}
.block-container {padding: 0.3rem 0.4rem 0.1rem 0.4rem !important; max-width: 100% !important;}
.video-frame-wrap {position: relative; overflow: hidden; height: 640px; min-height: 380px;
       border-radius: 10px; background: #0f172a;}
.video-frame {width: 100%; height: 720px; border: none; margin-top: -64px; display: block;}
</style>
"""


def open_video_room() -> tuple[dict | None, str | None]:
    """Return the video room connection, asking the backend for one if needed."""
    connection = st.session_state.get("video_connection")
    if connection:
        return connection, None
    data, error = api_call("POST", f"/interviews/{st.session_state.session_id}/video-session")
    if error or not data or not data.get("available"):
        message = (data or {}).get("message") or error or "Video is unavailable. Use text mode."
        return None, message
    st.session_state.video_connection = data.get("connection")
    return st.session_state.video_connection, None


def save_answer(question: dict, answer: str, skipped: bool) -> None:
    """Send one answer to the backend and move to the next question."""
    if not skipped and not answer.strip():
        st.error("Please type an answer, or choose Skip.")
        return
    st.session_state.chat.append(
        {"role": "user", "content": "_(skipped)_" if skipped else answer.strip()}
    )
    with st.spinner("Saving your answer..."):
        data, error = api_call(
            "POST",
            f"/interviews/{st.session_state.session_id}/answers",
            json={"question_id": question["id"], "answer_text": answer, "skip": skipped},
        )
    if error:
        st.error(error)
        return

    st.session_state.answered_questions = data["answered_questions"]
    st.session_state.total_questions = data["total_questions"]
    next_question = data.get("next_question")
    if data["next_action"] == "interview_complete" or next_question is None:
        st.session_state.current_question = None
        finish_interview()
        return
    rajesh_typing()
    if data["next_action"] == "follow_up":
        st.session_state.chat.append(
            {"role": "assistant", "content": f"_{next_question['question']}_"}
        )
    else:
        st.session_state.chat.append({"role": "assistant", "content": next_question["question"]})
    st.session_state.current_question = next_question
    st.rerun()


def finish_video_interview() -> None:
    """Read what you said in the call, then build the report from your words."""
    with st.spinner("Reading your spoken answers..."):
        data, error = api_call(
            "POST", f"/interviews/{st.session_state.session_id}/video-transcript"
        )
    if error:
        # The interview may already be finished. That is fine: build the report
        # from the answers that were saved before.
        if "not in progress" in (error or "").lower() or "already complete" in (error or "").lower():
            session = fetch_session()
            if session:
                st.session_state.answered_questions = session.get("answered_questions", st.session_state.answered_questions)
                st.session_state.total_questions = session.get("total_questions") or st.session_state.total_questions
            if st.session_state.answered_questions:
                finish_interview()
                return
        st.error(error)
        return
    data = data or {}
    imported = data.get("imported_answers", 0)
    st.session_state.answered_questions = data.get("answered_questions", st.session_state.answered_questions)
    st.session_state.total_questions = data.get("total_questions") or st.session_state.total_questions
    # If no new words were found but answers already exist, still finish.
    if not imported and not st.session_state.answered_questions:
        st.warning(
            "I did not find your spoken words yet. Talk with Rajesh first, then press the "
            "button again. If the call does not work, use text mode instead."
        )
        return
    finish_interview()


def video_room_screen() -> None:
    """One clean page: the video call is here. You talk, you do not type."""
    st.markdown(VIDEO_ROOM_CSS, unsafe_allow_html=True)
    connection, error = open_video_room()
    if error:
        st.error(error)
        if st.button("Back to mode choice"):
            go("mode")
        return

    room_url = (connection or {}).get("room_url")
    if not room_url:
        st.error("The video call could not be opened. Please use text mode instead.")
        if st.button("Back to mode choice"):
            go("mode")
        return

    st.caption(
        "Talk with Rajesh below. When you are done, press "
        "'I finished talking — show my feedback'."
    )
    st.markdown(
        f'<div class="video-frame-wrap">'
        f'<iframe src="{room_url}" class="video-frame" '
        f'allow="camera; microphone; fullscreen; autoplay" '
        f'allowfullscreen title="Video interview with Rajesh"></iframe></div>',
        unsafe_allow_html=True,
    )

    left, right = st.columns([3, 1])
    with left:
        if st.button(
            "I finished talking — show my feedback",
            type="primary",
            use_container_width=True,
        ):
            finish_video_interview()
    with right:
        if st.button("Use text mode instead", use_container_width=True):
            st.session_state.mode = "text"
            st.rerun()


def interview_screen() -> None:
    render_step_indicator("interview")
    question = st.session_state.current_question
    total = st.session_state.total_questions or 1
    answered = st.session_state.answered_questions

    header_left, header_right = st.columns([3, 1])
    with header_left:
        st.header("Interview in progress")
        st.caption(f"Interviewer: Rajesh · {progress_label(question, answered, total)}")
    with header_right:
        st.metric("Progress", f"{answered}/{total}")
    st.progress(min(answered / total, 1.0))

    exit_col, info_col = st.columns([1, 2])
    with exit_col:
        if st.button(
            "Finish and see my feedback",
            type="primary",
            use_container_width=True,
            key="top_finish",
        ):
            finish_interview()
    with info_col:
        st.caption(
            "This button works at any time. Your saved answers are used for the report. "
            "The interview does not end by itself when you leave the video call."
        )

    chat_area = st.container()
    with chat_area:
        for message in st.session_state.chat:
            with st.chat_message(message["role"], avatar="👤" if message["role"] == "assistant" else "🙋"):
                st.markdown(message["content"])

    if question is None:
        st.info("All planned questions are answered.")
        if st.button("Get my feedback", type="primary"):
            finish_interview()
        return

    label = "Your spoken answer (transcript)" if st.session_state.mode == "video" else "Your answer"
    with st.form("answer_form", clear_on_submit=True):
        answer = st.text_area(label, height=140, placeholder="Type your answer here...")
        left, middle, right = st.columns([2, 1, 1])
        sent = left.form_submit_button("Submit answer", type="primary")
        skipped = middle.form_submit_button("Skip question")
        finished = right.form_submit_button("Finish interview")

    if sent or skipped:
        save_answer(question, answer, bool(skipped))

    if finished:
        finish_interview()

    st.divider()
    if st.session_state.mode == "video":
        if st.button("Switch to text mode"):
            st.session_state.mode = "text"
            st.info("You are now in text mode. Your answers are kept.")
            st.rerun()
    if st.button("End interview early"):
        st.caption("Fewer answers can make the evaluation less reliable.")
        finish_interview()


def finish_interview() -> None:
    if not st.session_state.answered_questions:
        go("no_answers")
        return
    with st.spinner("Finishing the interview..."):
        _, complete_error = api_call("POST", f"/interviews/{st.session_state.session_id}/complete")
    if complete_error:
        st.error(complete_error)
        return
    evaluate_interview()


def evaluate_interview() -> None:
    with st.spinner("Evaluating your answers against the rubric..."):
        report, error = api_call("POST", f"/interviews/{st.session_state.session_id}/evaluate")
    if error or not report:
        st.session_state.error = error or "Evaluation failed. Your answers are saved."
        go("evaluation_failed")
        return
    st.session_state.report = report
    st.session_state.hr_email_status = None
    go("results")


def no_answers_screen() -> None:
    st.header("No answer was saved yet")
    st.info(
        "The report needs at least one typed answer. The interviewer speaks in the video, "
        "but your answers are typed here in this tab."
    )
    st.write(
        "You can go back to the questions and type an answer, or start a new interview."
    )
    left, right = st.columns([1, 1])
    with left:
        if st.button("Back to the questions", type="primary"):
            go("interview")
    with right:
        if st.button("Start a new interview"):
            reset_all()


def evaluation_failed_screen() -> None:
    st.header("Evaluation did not finish")
    st.error(st.session_state.error or "The AI service did not respond.")
    st.info("All your answers are saved. You can retry the evaluation without repeating the interview.")
    if st.button("Retry evaluation", type="primary"):
        evaluate_interview()
    if st.button("Back to interview"):
        go("interview")
    if st.button("Start a new interview"):
        reset_all()


def results_screen() -> None:
    render_step_indicator("results")
    report = st.session_state.report
    if not report:
        data, error = api_call("GET", f"/interviews/{st.session_state.session_id}/report")
        if error or not data:
            st.error(error or "No report is available yet.")
            if st.button("Back to interview"):
                go("interview")
            return
        report = data
        st.session_state.report = data

    st.header("Your interview report")
    st.write(
        f"**{report['candidate_name']}** — {report['target_role']} · "
        f"{report['interview_mode'].title()} interview · "
        f"{format_ist(report.get('completed_at') or report.get('interview_date'))}"
    )
    if report.get("partial"):
        st.warning("This report is based on a partial interview. Some questions were not answered.")

    score = float(report["overall_score"])
    left, right = st.columns([1, 2])
    with left:
        st.metric("Overall score", f"{score:.0f} / 100")
        st.caption(score_band(score))
        st.progress(min(max(score / 100, 0.0), 1.0))
    with right:
        st.write(report.get("overall_feedback", ""))

    st.subheader("Category scores")
    labels = {
        "role_knowledge": "Role-specific knowledge",
        "answer_relevance": "Answer relevance and accuracy",
        "problem_solving": "Problem-solving and reasoning",
        "communication": "Communication and structure",
        "resume_understanding": "Resume and project understanding",
    }
    for key, label in labels.items():
        value = float(report["category_scores"].get(key, 0))
        cols = st.columns([2, 5, 1])
        cols[0].write(label)
        cols[1].progress(min(max(value / 100, 0.0), 1.0), text="")
        cols[2].write(f"{value:.0f}")

    st.subheader("Strengths")
    for point in report.get("strengths", []):
        st.markdown(f"- {point}")
    st.subheader("Areas for improvement")
    for point in report.get("improvements", []):
        st.markdown(f"- {point}")

    st.subheader("Question-wise feedback")
    for item in report.get("question_feedback", []):
        status = "answered" if item.get("answered") else "not answered"
        with st.expander(
            f"{item['question_id']} — {item['score']:.0f}/{item['max_score']:.0f} points ({status})"
        ):
            st.write(item.get("feedback", "No feedback."))
            if item.get("suggested_points"):
                st.caption("A strong answer would include:")
                for point in item["suggested_points"]:
                    st.markdown(f"- {point}")

    if report.get("suggested_topics"):
        st.subheader("Topics to practise")
        st.markdown(
            " ".join(f'<span class="chip">{topic}</span>' for topic in report["suggested_topics"]),
            unsafe_allow_html=True,
        )

    st.divider()
    st.caption(report.get("disclaimer", ""))

    st.subheader("Send the report by email")
    st.caption(
        "Choose one of the two options. The report, score, feedback, date and time are "
        "sent by email."
    )
    st.markdown("**Option 1: Send directly to HR**")
    st.caption("The report goes to the HR email saved for this app.")
    if st.button("Send report to HR", type="primary", key="send_report_to_hr_button"):
        send_report_to_hr(report, "")

    st.markdown("**Option 2: Type an email address**")
    st.caption("The report goes to the email address you type below.")
    report_email = st.text_input(
        "HR or other email address",
        value=st.session_state.get("hr_email", ""),
        placeholder="hr@company.com",
        key="report_hr_email_input",
    )
    if st.button("Send to this email", key="send_report_typed_button"):
        email_to_send = (report_email or "").strip()
        if not is_valid_email(email_to_send):
            st.session_state.hr_email_status = None
            st.error("Type a valid email address, or use Option 1 to send to HR.")
        else:
            send_report_to_hr(report, email_to_send)
    status = st.session_state.get("hr_email_status") or {}
    if status.get("sent"):
        st.success(
            f"Report and feedback sent to {status.get('to', '')} "
            "with the interview date and time."
        )
    elif status:
        st.warning(f"Could not send the report: {status.get('message', '')}")

    left, right = st.columns([1, 1])
    with left:
        if st.button("Retake interview", type="primary"):
            reset_all()
    with right:
        st.download_button(
            "Download report (JSON)",
            data=json.dumps(report, indent=2),
            file_name=f"interview_report_{report['session_id']}.json",
            mime="application/json",
        )


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------
IN_VIDEO_ROOM = st.session_state.step == "interview" and st.session_state.mode == "video"
STEP = st.session_state.step
AUTH_REQUIRED = {
    "welcome", "details", "upload", "summary", "screening", "mode", "interview",
    "no_answers", "evaluation_failed", "results",
}
if STEP in AUTH_REQUIRED and not (
    st.session_state.get("auth_user") or st.session_state.get("demo_mode")
):
    st.session_state.step = "login"
    st.rerun()
if STEP != "landing":
    render_header()
    if not IN_VIDEO_ROOM:
        render_sidebar()
        error_box(st.session_state.error)

if STEP == "landing":
    render_landing()
elif STEP == "login":
    login_screen()
elif STEP == "signup":
    signup_screen()
elif STEP == "welcome":
    welcome_screen()
elif STEP == "details":
    details_screen()
elif STEP == "upload":
    upload_screen()
elif STEP == "summary":
    summary_screen()
elif STEP == "screening":
    screening_screen()
elif STEP == "mode":
    mode_screen()
elif STEP == "interview" and st.session_state.mode == "video":
    video_room_screen()
elif STEP == "interview":
    interview_screen()
elif STEP == "no_answers":
    no_answers_screen()
elif STEP == "evaluation_failed":
    evaluation_failed_screen()
elif STEP == "results":
    results_screen()
else:
    reset_all()
