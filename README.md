# Veer Zone Web (FastAPI + HTML)

## Files
`main.py` (API), `zones.py` (zones + bias + shifting), `static/index.html` (UI)

## Local chalana
1. `pip install -r requirements.txt`
2. `.env.example` ko `.env` naam se copy karo aur roz ka naya `UPSTOX_ACCESS_TOKEN` daalo
3. `uvicorn main:app --reload` -> http://localhost:8000

## Live karna (Render.com, free)
- GitHub repo banao (`.env` mat daalna)
- Render: New > Web Service > repo chuno
- Build: `pip install -r requirements.txt`
- Start: `uvicorn main:app --host 0.0.0.0 --port $PORT`
- Environment mein `UPSTOX_ACCESS_TOKEN` set karo (roz update karna padega)

Dhyan: link jisko bhi mile wo aapke token se data dekh sakta hai. Public na rakhna ho to Render mein password/auth lagao.
