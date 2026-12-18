"""Streamlit front end for Thought Frameworks Interviewer.

Run the FastAPI backend first, then:
    streamlit run frontend/streamlit_app.py
"""
from __future__ import annotations

import json
import os
import time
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
    steps = ["details", "upload", "summary", "mode", "interview", "results"]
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
        if st.button("Continue to interview mode", type="primary"):
            go("mode")
    with right:
        if st.button("Upload a different resume"):
            st.session_state.profile = None
            go("upload")


def mode_screen() -> None:
    render_step_indicator("mode")
    st.header("Choose your interview mode")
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
    if st.button("Back to resume summary"):
        go("summary")


def start_interview(mode: str) -> None:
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
        f"{report['interview_mode'].title()} interview · {str(report.get('interview_date') or '')[:10]}"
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
    "welcome", "details", "upload", "summary", "mode", "interview",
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
