# Groq Coding Agent — Streamlit

A polished Streamlit interface for the notebook's single-task Groq coding agent.

## Run locally

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
streamlit run app.py
```

Enter your Groq API key in the sidebar. For local secrets, create `.streamlit/secrets.toml`:

```toml
GROQ_API_KEY = "your_groq_api_key"
```

## Deploy on Streamlit Community Cloud

1. Push `app.py`, `requirements.txt`, and this README to a GitHub repository.
2. Create an app at https://ai-coding-agent-8sctp6lrpn4qdcukhstjdj.streamlit.app/ and select the repository and `app.py`.
3. In the app's **Advanced settings → Secrets**, add:

```toml
GROQ_API_KEY = "your_groq_api_key"
```

4. Deploy.

## Important safety note

This demo executes AI-generated Python on the host server. A subprocess timeout and removal of API-key environment variables are not a security sandbox. Do not expose it to untrusted users without container/OS-level isolation, resource limits, network restrictions, and authentication.
