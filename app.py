import json
import os
import re
import subprocess
import sys
from pathlib import Path

import streamlit as st
from groq import Groq

st.set_page_config(
    page_title="Groq Coding Agent",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------- Theme ----------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@500;600;700&display=swap');
:root { --accent:#8b5cf6; --accent2:#22d3ee; }
html, body, [class*="css"] { font-family:'DM Sans',sans-serif; }
.stApp { background: radial-gradient(ellipse at 10% 0%, #182344 0%, #0b1020 42%, #080d18 100%); color:#edf2ff; }
.block-container { max-width: 1240px; padding-top: 2.2rem; padding-bottom: 3rem; }
h1,h2,h3 { font-family:'Space Grotesk',sans-serif !important; }
.hero { padding: 1.8rem 2rem; border:1px solid rgba(148,163,184,.2); border-radius:24px;
background:linear-gradient(125deg,rgba(139,92,246,.20),rgba(34,211,238,.08));
box-shadow:0 18px 60px rgba(0,0,0,.22); margin-bottom:1.2rem; }
.eyebrow { color:#a5b4fc; font-size:.76rem; font-weight:700; letter-spacing:.16em; text-transform:uppercase; }
.hero h1 { font-size:clamp(2rem,4vw,3.2rem); margin:.35rem 0 .45rem; color:#f8fafc; }
.hero p { color:#bac7df; margin:0; font-size:1.02rem; }
.panel { background:rgba(17,26,46,.78); border:1px solid rgba(148,163,184,.17);
border-radius:18px; padding:1.15rem 1.25rem; }
.metric { background:rgba(30,41,69,.72); border:1px solid rgba(148,163,184,.16); padding:1rem; border-radius:15px; }
.metric-label { color:#9eacc8; font-size:.78rem; }
.metric-value { color:#f8fafc; font-family:'Space Grotesk'; font-size:1.5rem; font-weight:700; }
div.stButton > button[kind="primary"] { background:linear-gradient(95deg,#7c3aed,#0891b2); border:0; color:white; border-radius:12px; padding:.7rem 1.2rem; font-weight:700; }
div.stButton > button { border-radius:10px; }
[data-testid="stSidebar"] { background:#0c1426; border-right:1px solid rgba(148,163,184,.15); }
[data-testid="stChatMessage"] { background:rgba(30,41,59,.5); border:1px solid rgba(148,163,184,.12); border-radius:14px; }
.stTextArea textarea, .stTextInput input, .stSelectbox div[data-baseweb="select"] { background:#111b30; color:#edf2ff; border-radius:10px; }
small, .muted { color:#9eacc8; }
hr { border-color:rgba(148,163,184,.16); }
</style>
""", unsafe_allow_html=True)

WORKSPACE = Path("agent_workspace")
WORKSPACE.mkdir(exist_ok=True)
MODEL_OPTIONS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]
SYSTEM_PROMPT = (
    "You are a careful Python coding agent. Create the requested Python file with write_file, "
    "then run it with run_python. If there is an error, fix the file and run it again. "
    "Do not use input(). Once it runs cleanly, explain the result in 2 short sentences."
)

def safe_filename(filename: str) -> str:
    name = Path(str(filename)).name
    if not name.endswith(".py"):
        name += ".py"
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}\.py", name):
        raise ValueError("Use a simple Python filename (letters, numbers, _, -, .).")
    return name

def write_file(filename: str, code: str) -> str:
    name = safe_filename(filename)
    (WORKSPACE / name).write_text(str(code), encoding="utf-8")
    return f"Saved {name}"

def run_python(filename: str) -> str:
    name = safe_filename(filename)
    target = (WORKSPACE / name).resolve()
    if target.parent != WORKSPACE.resolve() or not target.is_file():
        return "Error: file not found in workspace."
    # This removes API credentials from the child process. It is NOT a full security sandbox.
    clean_env = {k: v for k, v in os.environ.items() if "KEY" not in k.upper() and "TOKEN" not in k.upper()}
    try:
        done = subprocess.run(
            [sys.executable, "-I", name],
            cwd=str(WORKSPACE.resolve()),
            env=clean_env,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except subprocess.TimeoutExpired:
        return "Error: program exceeded the 10-second execution limit."
    output = (done.stdout + done.stderr).strip()
    return output[-5000:] if output else ("Program completed with no output." if done.returncode == 0 else f"Process exited with code {done.returncode}.")

TOOLS = [
    {"type":"function","function":{"name":"write_file","description":"Create or overwrite a Python file in the workspace.",
      "parameters":{"type":"object","properties":{"filename":{"type":"string"},"code":{"type":"string"}},"required":["filename","code"]}}},
    {"type":"function","function":{"name":"run_python","description":"Run a Python file in the workspace and return output or errors.",
      "parameters":{"type":"object","properties":{"filename":{"type":"string"}},"required":["filename"]}}},
]

def run_agent(client, model, task, max_steps):
    messages = [{"role":"system","content":SYSTEM_PROMPT},{"role":"user","content":task}]
    events, final_text = [], ""
    for step in range(1, max_steps + 1):
        response = client.chat.completions.create(
            model=model, messages=messages, tools=TOOLS, tool_choice="auto", temperature=0.2
        )
        msg = response.choices[0].message
        if not msg.tool_calls:
            final_text = msg.content or "The agent finished without a text summary."
            events.append({"step":step,"tool":"FINISHED","result":final_text})
            return final_text, events
        messages.append({
            "role":"assistant","content":msg.content or "",
            "tool_calls":[{"id":c.id,"type":"function","function":{"name":c.function.name,"arguments":c.function.arguments}} for c in msg.tool_calls]
        })
        for call in msg.tool_calls:
            name = call.function.name
            try:
                args = json.loads(call.function.arguments or "{}")
                if name not in {"write_file","run_python"}:
                    result = f"Error: tool '{name}' is not permitted."
                elif name == "write_file":
                    result = write_file(**args)
                else:
                    result = run_python(**args)
            except Exception as exc:
                result = f"Error: {exc}"
            events.append({"step":step,"tool":name,"result":str(result)})
            messages.append({"role":"tool","tool_call_id":call.id,"name":name,"content":str(result)})
    return "Stopped: reached the maximum number of agent steps.", events

# ---------- Sidebar ----------
with st.sidebar:
    st.markdown("## ⚡ Agent control")
    st.caption("Configure your Groq-powered coding workspace.")
    api_key = st.text_input("Groq API key", type="password", value=os.getenv("GROQ_API_KEY",""),
                            help="Your key is used for this session only. For deployment, use Streamlit Secrets.")
    model = st.selectbox("AI model", MODEL_OPTIONS, index=0)
    max_steps = st.slider("Maximum agent steps", min_value=2, max_value=12, value=8)
    st.divider()
    st.markdown("**Quick examples**")
    examples = [
        "Create a Python program that calculates the average and highest score from five students.",
        "Write a multiplication table generator for number 7.",
        "Create a simple expense summary using a sample list of expenses.",
    ]
    for i, example in enumerate(examples):
        if st.button(f"Example {i+1}", use_container_width=True):
            st.session_state.task = example
    st.caption("Built with Streamlit + Groq")

# ---------- Header ----------
st.markdown("""
<div class="hero">
  <div class="eyebrow">AI developer workspace · powered by Groq</div>
  <h1>⚡ Groq Coding Agent</h1>
  <p>Describe a Python task. Your agent writes code, runs it, checks the result, and iterates when errors appear.</p>
</div>
""", unsafe_allow_html=True)

c1,c2,c3 = st.columns(3)
with c1: st.markdown('<div class="metric"><div class="metric-label">ENGINE</div><div class="metric-value">Groq LLM</div></div>',unsafe_allow_html=True)
with c2: st.markdown('<div class="metric"><div class="metric-label">AGENT TOOLS</div><div class="metric-value">02</div></div>',unsafe_allow_html=True)
with c3: st.markdown('<div class="metric"><div class="metric-label">EXECUTION LIMIT</div><div class="metric-value">10 sec</div></div>',unsafe_allow_html=True)

st.write("")
left, right = st.columns([1.08,.92], gap="large")
with left:
    st.markdown("### ✍️ Your coding task")
    task = st.text_area("Task description", key="task", height=190,
        placeholder="Example: Create a Python file that stores five students and their marks, then prints the average and top student.")
    run_clicked = st.button("🚀 Run coding agent", type="primary", use_container_width=True)
    st.caption("The agent can create and execute Python files inside its workspace.")
with right:
    st.markdown("### 🔄 Agent workflow")
    st.markdown("""
    <div class="panel">
      <p>🧠 <b>1 · THINK</b><br><span class="muted">Groq plans the next action.</span></p>
      <p>🛠️ <b>2 · ACT</b><br><span class="muted">The agent writes or runs a Python file.</span></p>
      <p>🔍 <b>3 · CHECK</b><br><span class="muted">Output and errors are sent back for review.</span></p>
      <p>♻️ <b>4 · IMPROVE</b><br><span class="muted">It can revise and rerun code until complete.</span></p>
    </div>
    """, unsafe_allow_html=True)

if run_clicked:
    if not api_key.strip():
        st.error("Add your Groq API key in the sidebar or configure GROQ_API_KEY in Streamlit Secrets.")
    elif not task.strip():
        st.warning("Please describe the Python task first.")
    else:
        try:
            client = Groq(api_key=api_key.strip(), max_retries=3)
            with st.status("Agent is working…", expanded=True) as status:
                answer, events = run_agent(client, model, task.strip(), max_steps)
                for event in events:
                    st.write(f"**Step {event['step']} · {event['tool']}**")
                    st.code(event["result"][:1200])
                status.update(label="Agent run completed", state="complete", expanded=False)
            st.session_state.last_answer = answer
            st.session_state.last_events = events
        except Exception as exc:
            st.error(f"Groq request failed: {exc}")

if "last_answer" in st.session_state:
    st.divider()
    st.markdown("### ✅ Agent response")
    st.markdown(st.session_state.last_answer)

st.divider()
st.markdown("### 📁 Generated workspace")
files = sorted(WORKSPACE.glob("*.py"))
if not files:
    st.info("No Python files yet. Run a task to generate your first file.")
else:
    selected = st.selectbox("Choose a generated file", [f.name for f in files])
    content = (WORKSPACE / selected).read_text(encoding="utf-8", errors="replace")
    st.code(content, language="python")
    st.download_button("⬇️ Download Python file", data=content, file_name=selected, mime="text/x-python")

with st.expander("⚠️ Execution and deployment safety"):
    st.warning(
        "This is a learning/demo coding agent. Generated Python is executed on the server. "
        "Removing API keys from the child process and applying a timeout do not create a secure sandbox. "
        "Do not expose this app publicly for untrusted users without adding real container/OS-level isolation, "
        "resource limits, network restrictions, and authentication."
    )

st.markdown("<p class='muted' style='text-align:center;margin-top:2rem'>Groq Coding Agent · Built with Python & Streamlit</p>", unsafe_allow_html=True)
