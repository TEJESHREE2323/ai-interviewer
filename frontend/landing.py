"""Landing page for Thought Frameworks Interviewer.

Renders a premium SaaS-style marketing page inside Streamlit. Navigation to the
existing interview application is done through the ``?go=dashboard`` query
parameter, which the app router converts into a step change.
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

CSS_PATH = Path(__file__).with_name("landing.css")


def _load_css() -> str:
    try:
        return CSS_PATH.read_text(encoding="utf-8")
    except OSError:
        return ""


# Small inline SVG icons (Lucide-style). Kept as strings for reuse.
def _icon(name: str) -> str:
    icons = {
        "check": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>',
        "video": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="23 7 16 12 23 17 23 7"/><rect x="1" y="5" width="15" height="14" rx="2"/></svg>',
        "message": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>',
        "chart": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg>',
        "file": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>',
        "brain": '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9.5 2A2.5 2.5 0 0 1 12 4.5v15a2.5 2.5 0 0 1-4.5 0"/><path d="M14.5 2A2.5 2.5 0 0 0 12 4.5v15a2.5 2.5 0 0 0 4.5 0"/><path d="M12 4.5A2.5 2.5 0 0 1 9.5 2"/><path d="M12 4.5A2.5 2.5 0 0 0 14.5 2"/></svg>',
        "target": '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/></svg>',
        "zap": '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>',
        "user": '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>',
    }
    return icons.get(name, "")


LANDING_HTML = """
<div class="landing-wrap">
  <header class="lp-header">
    <div class="lp-header-inner">
      <a class="lp-brand" href="#top">
        <span class="lp-brand-icon">TF</span>
        <span>Thought Frameworks Interviewer</span>
      </a>
      <nav class="lp-nav">
        <a href="#top">Home</a>
        <a href="#how-it-works">How It Works</a>
        <a href="#features">Features</a>
        <a href="#benefits">Benefits</a>
        <a href="?go=login">Login</a>
        <a href="?go=signup">Sign Up</a>
      </nav>
      <details class="lp-mobile-menu">
        <summary>Menu</summary>
        <div class="lp-mobile-links">
          <a href="#top">Home</a>
          <a href="#how-it-works">How It Works</a>
          <a href="#features">Features</a>
          <a href="#benefits">Benefits</a>
          <a href="?go=login">Login</a>
          <a href="?go=signup">Sign Up</a>
          <a href="?go=demo">Try Demo</a>
          <a href="?go=dashboard">Go to Dashboard</a>
        </div>
      </details>
      <a class="lp-header-cta" href="?go=dashboard">Go to Dashboard</a>
    </div>
  </header>

  <section class="lp-hero" id="top">
    <div>
      <span class="lp-eyebrow">AI-POWERED INTERVIEW PREPARATION</span>
      <h1>Your Next Interview.<br><span class="accent">Your Best Performance.</span></h1>
      <p>Prepare smarter, practice confidently, and discover what you're missing. Experience personalized AI-powered interviews and receive actionable feedback to help you become job-ready.</p>
      <div class="lp-hero-actions">
        <a class="lp-btn-primary" href="?go=dashboard">Start Your Interview &rarr;</a>
        <a class="lp-btn-secondary" href="?go=demo">Try Demo</a>
        <a class="lp-btn-secondary" href="#how-it-works">Explore How It Works</a>
      </div>
      <div class="lp-hero-points">
        <span class="lp-hero-point">""" + _icon("brain") + """ Personalized AI Interviews</span>
        <span class="lp-hero-point">""" + _icon("video") + """ Video &amp; Text Modes</span>
        <span class="lp-hero-point">""" + _icon("chart") + """ Detailed Performance Insights</span>
      </div>
    </div>
    <div class="lp-hero-visual">
      <div class="lp-scorecard">
        <div class="lp-score-row">
          <div class="lp-circle"><span>78</span></div>
          <div class="lp-score-meta">
            <h3>Overall Performance</h3>
            <p>Good &middot; 8 questions answered</p>
          </div>
        </div>
        <div class="lp-feedback-list">
          <div class="lp-feedback-item">Q3 &mdash; Strong use of SQL examples; tighten the conclusion.</div>
          <div class="lp-feedback-item">Q5 &mdash; Good structure; add a concrete metric.</div>
          <div class="lp-feedback-item">Q7 &mdash; Clear communication; deepen domain depth.</div>
        </div>
        <div class="lp-skill-bars">
          <div class="lp-skill-bar"><span>Role knowledge</span><div class="track"><div class="fill" style="width:82%"></div></div></div>
          <div class="lp-skill-bar"><span>Communication</span><div class="track"><div class="fill" style="width:74%"></div></div></div>
          <div class="lp-skill-bar"><span>Problem solving</span><div class="track"><div class="fill" style="width:68%"></div></div></div>
        </div>
        <div class="lp-rec">
          <strong>Recommended next project</strong>
          Build a SQL analytics dashboard with real datasets.
        </div>
      </div>
    </div>
  </section>

  <div class="lp-trust">
    <div class="lp-trust-inner">
      <div class="lp-trust-item">""" + _icon("brain") + """ AI-Powered Interview Practice</div>
      <div class="lp-trust-item">""" + _icon("target") + """ Personalized Questioning</div>
      <div class="lp-trust-item">""" + _icon("chart") + """ Answer-by-Answer Feedback</div>
      <div class="lp-trust-item">""" + _icon("zap") + """ Actionable Skill Recommendations</div>
    </div>
  </div>

  <section class="lp-section" id="how-it-works">
    <div class="lp-section-eyebrow">HOW IT WORKS</div>
    <h2>From Preparation to Performance</h2>
    <p class="lp-section-sub">Everything you need to practice, understand your gaps, and improve your interview readiness in one place.</p>
    <div class="lp-steps">
      <div class="lp-step">
        <div class="lp-step-num">Step 1</div>
        <h3>Enter Your Details</h3>
        <p>Start by entering your name and the job role you are preparing for. Your interview experience begins with your career goal.</p>
        <div class="lp-step-visual">Name and target role fields</div>
      </div>
      <div class="lp-step">
        <div class="lp-step-num">Step 2</div>
        <h3>Upload Your R&eacute;sum&eacute;</h3>
        <p>Upload your r&eacute;sum&eacute; in PDF format. AI analyzes your background, experience, and existing skills to understand your profile.</p>
        <div class="lp-step-visual">PDF upload card with analysis indicator</div>
      </div>
      <div class="lp-step">
        <div class="lp-step-num">Step 3</div>
        <h3>Choose Your Interview Mode</h3>
        <p>Choose the experience that suits you. Practice through a video interview or have a conversation with the AI using text.</p>
        <div class="lp-step-visual">Video Interview &middot; Text Interview</div>
      </div>
      <div class="lp-step">
        <div class="lp-step-num">Step 4</div>
        <h3>Take Your Interview</h3>
        <p>Answer personalized interview questions in a focused 5&ndash;10 minute session designed around your selected job role and r&eacute;sum&eacute;.</p>
        <div class="lp-step-visual">Question, timer, conversation area</div>
      </div>
      <div class="lp-step">
        <div class="lp-step-num">Step 5</div>
        <h3>Get Your Performance Report</h3>
        <p>Receive an overall score, detailed feedback for every answer, missing skill identification, and a personalized project recommendation.</p>
        <div class="lp-step-visual">Professional scorecard preview</div>
      </div>
    </div>
  </section>

  <section class="lp-section" id="features">
    <div class="lp-section-eyebrow">FEATURES</div>
    <h2>More Than Just Interview Practice</h2>
    <p class="lp-section-sub">An intelligent interview preparation experience that helps you understand not just how you perform, but how you can improve.</p>
    <div class="lp-features">
      <div class="lp-feature large">
        <div class="lp-feature-icon">""" + _icon("file") + """</div>
        <h3>R&eacute;sum&eacute;-Based AI Analysis</h3>
        <p>AI analyzes your uploaded r&eacute;sum&eacute; to understand your qualifications, technical skills, experience, and professional background.</p>
      </div>
      <div class="lp-feature">
        <div class="lp-feature-icon">""" + _icon("target") + """</div>
        <h3>Personalized Interview Questions</h3>
        <p>Experience interview questions tailored to your selected job role and r&eacute;sum&eacute; rather than relying on generic questions.</p>
      </div>
      <div class="lp-feature">
        <div class="lp-feature-icon">""" + _icon("video") + """</div>
        <h3>Video Interview Mode</h3>
        <p>Practice answering questions through a video-based interview experience that helps you become more comfortable with interview situations.</p>
      </div>
      <div class="lp-feature">
        <div class="lp-feature-icon">""" + _icon("message") + """</div>
        <h3>Text Interview Mode</h3>
        <p>Prefer typing? Practice through a conversational text interface and focus on structuring clear, relevant answers.</p>
      </div>
      <div class="lp-feature">
        <div class="lp-feature-icon">""" + _icon("chart") + """</div>
        <h3>Detailed Answer Evaluation</h3>
        <p>Understand how you performed with individual feedback for every answer, including strengths and areas that need improvement.</p>
      </div>
      <div class="lp-feature">
        <div class="lp-feature-icon">""" + _icon("zap") + """</div>
        <h3>Personalized Skill Development</h3>
        <p>Discover skills missing from your r&eacute;sum&eacute; and receive one recommended project to help you build relevant experience.</p>
      </div>
    </div>
  </section>

  <div class="lp-scorecard-section" id="scorecard">
    <div class="lp-scorecard-inner">
      <div>
        <div class="lp-section-eyebrow">PERFORMANCE REPORT</div>
        <h2>Know Exactly Where You Stand</h2>
        <p class="lp-section-sub">Your interview does not end with an answer. It ends with insights that help you become better.</p>
      </div>
      <div class="lp-scorecard-panel">
        <div class="lp-panel-block">
          <h4>Overall Performance</h4>
          <div class="lp-score-row">
            <div class="lp-circle"><span>78</span></div>
            <div class="lp-score-meta">
              <h3>Good</h3>
              <p>78 / 100 &middot; 8 questions answered</p>
            </div>
          </div>
        </div>
        <div class="lp-panel-block">
          <h4>Answer-by-Answer Feedback</h4>
          <ul class="lp-panel-list">
            <li>Q2 &mdash; Clear structure; add a concrete example.</li>
            <li>Q4 &mdash; Strong domain knowledge; tighten the conclusion.</li>
            <li>Q6 &mdash; Good communication; deepen technical depth.</li>
          </ul>
        </div>
        <div class="lp-panel-block">
          <h4>Strengths</h4>
          <ul class="lp-panel-list">
            <li>Clear communication and structured answers.</li>
            <li>Good understanding of core concepts.</li>
          </ul>
        </div>
        <div class="lp-panel-block">
          <h4>Areas to Improve</h4>
          <ul class="lp-panel-list">
            <li>Add measurable outcomes to examples.</li>
            <li>Practice deeper follow-up questions.</li>
          </ul>
        </div>
        <div class="lp-panel-block">
          <h4>Missing Skills</h4>
          <div class="lp-missing">
            <span>System Design</span><span>Cloud Deployment</span><span>Testing</span>
          </div>
        </div>
        <div class="lp-panel-block">
          <h4>Recommended Next Project</h4>
          <div class="lp-rec-project">
            <strong>Build a SQL analytics dashboard</strong>
            <p>Strengthens data skills and adds a measurable project to your r&eacute;sum&eacute;.</p>
          </div>
        </div>
      </div>
    </div>
  </div>

  <section class="lp-section" id="benefits">
    <div class="lp-why">
      <div class="lp-why-visual">
        <h3>Practice With Purpose.</h3>
        <p>Get structured feedback, discover skill gaps, and leave with a clear next step for your career.</p>
      </div>
      <div>
        <div class="lp-section-eyebrow">WHY CHOOSE THOUGHT FRAMEWORKS INTERVIEWER</div>
        <h2>Practice With Purpose. Improve With Clarity.</h2>
        <p class="lp-section-sub">A focused interview experience that turns practice into progress.</p>
        <div class="lp-benefits">
          <div class="lp-benefit">
            <div class="lp-benefit-num">01</div>
            <div>
              <h4>Prepare With Confidence</h4>
              <p>Practice in a structured environment before attending real interviews.</p>
            </div>
          </div>
          <div class="lp-benefit">
            <div class="lp-benefit-num">02</div>
            <div>
              <h4>Understand Your Weaknesses</h4>
              <p>Get individual feedback instead of simply receiving a final score.</p>
            </div>
          </div>
          <div class="lp-benefit">
            <div class="lp-benefit-num">03</div>
            <div>
              <h4>Discover Your Skill Gaps</h4>
              <p>Identify relevant skills that may be missing from your current r&eacute;sum&eacute;.</p>
            </div>
          </div>
          <div class="lp-benefit">
            <div class="lp-benefit-num">04</div>
            <div>
              <h4>Build Toward Your Career Goals</h4>
              <p>Receive a project recommendation that gives you a practical next step.</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  </section>

  <div class="lp-final" id="start">
    <h2>Your Next Opportunity Starts With Preparation.</h2>
    <p>Take the first step toward becoming interview-ready. Practice with AI, discover your strengths, and build the skills that matter.</p>
    <a class="lp-btn-primary" href="?go=dashboard">Start Your Interview &rarr;</a>
    <a class="lp-btn-secondary" href="?go=demo">Try Demo</a>
    <small>Choose your role. Upload your r&eacute;sum&eacute;. Start practicing.</small>
  </div>

  <footer class="lp-footer">
    <div class="lp-footer-inner">
      <div class="lp-footer-brand">
        <div class="lp-brand">
          <span class="lp-brand-icon">TF</span>
          <span>Thought Frameworks Interviewer</span>
        </div>
        <p>An AI-powered interview preparation platform designed to help candidates practice, learn, and improve.</p>
      </div>
      <div class="lp-footer-links">
        <a href="#top">Home</a>
        <a href="#how-it-works">How It Works</a>
        <a href="#features">Features</a>
        <a href="?go=dashboard">Go to Dashboard</a>
      </div>
    </div>
    <div class="lp-footer-bottom">&copy; 2026 Thought Frameworks Interviewer. All rights reserved.</div>
  </footer>
</div>
"""


def render_landing() -> None:
    """Render the landing page. Handles the dashboard navigation query param."""
    go = st.query_params.get("go")
    if go in {"dashboard", "login", "signup", "demo"}:
        st.query_params.clear()
        if go == "demo":
            st.session_state.demo_mode = True
            st.session_state.auth_user = None
            st.session_state.step = "welcome"
        elif go == "dashboard":
            if st.session_state.get("auth_user") or st.session_state.get("demo_mode"):
                st.session_state.step = "welcome"
            else:
                st.session_state.step = "login"
        else:
            st.session_state.step = go
        st.rerun()

    st.markdown(f"<style>{_load_css()}</style>", unsafe_allow_html=True)
    st.markdown(LANDING_HTML, unsafe_allow_html=True)
