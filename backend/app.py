
# from flask import Flask, request, jsonify
# from flask_cors import CORS
# import requests
# import os

# app = Flask(__name__)
# CORS(app)

# OLLAMA_URL = "http://localhost:11434/api/generate"
# MODEL = "llama3.2:3b"


# @app.route("/health", methods=["GET"])
# def health():
#     return jsonify({
#         "status": "DevPilot backend is running"
#     })


# @app.route("/analyze", methods=["POST"])
# def analyze():
#     data = request.get_json()

#     if not data:
#         return jsonify({"error": "Request body is required"}), 400

#     code = data.get("code", "")
#     mode = data.get("mode", "explain")

#     if not code.strip():
#         return jsonify({"error": "Please provide some code"}), 400

#     prompt = f"""
#     You are DevPilot, a helpful programming assistant.

#     Task: {mode}

#     Explain your answer in simple words.

#     Code:
#     {code}
#     """

#     try:
#         response = requests.post(
#             OLLAMA_URL,
#             json={
#                 "model": MODEL,
#                 "prompt": prompt,
#                 "stream": False
#             },
#             timeout=180
#         )

#         response.raise_for_status()

#         result = response.json()["response"]

#         return jsonify({
#             "result": result
#         })

#     except requests.RequestException as error:
#         return jsonify({
#             "error": f"Could not connect to Ollama: {error}"
#         }), 502


# if __name__ == "__main__":
#     app.run(port=5001, debug=True)


# import os, re, requests
# from flask import Flask, request, jsonify
# from flask_cors import CORS

# app = Flask(__name__)
# CORS(app)

# OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/generate")
# MODEL = os.getenv("MODEL", "llama3.2:3b")
# MOCK = os.getenv("MOCK", "0") == "1"

# PROMPTS = {
#     "explain": "Explain this Python code line by line in very simple English:\n{code}",
#     "debug": "Find the root cause of this problem. Be short.\nCode:\n{code}\nErrors:\n{error}",
#     "fix": "Return ONLY the full corrected Python code. No markdown, no talk.\nCode:\n{code}\nErrors:\n{error}",
#     "tests": "Write pytest unit tests for this code. Return only code.\n{code}",
#     "improve": "Suggest a cleaner, more maintainable version and say why:\n{code}",
# }

# def ask_llm(prompt):
#     if MOCK:
#         return "MOCK ANSWER for: " + prompt[:60]
#     r = requests.post(OLLAMA_URL,
#                       json={"model": MODEL, "prompt": prompt, "stream": False},
#                       timeout=120)
#     r.raise_for_status()
#     return r.json()["response"]

# def strip_fences(text):
#     return re.sub(r"^```\w*\n|\n```$", "", text.strip())

# @app.post("/analyze")
# def analyze():
#     data = request.get_json(silent=True) or {}
#     mode = data.get("mode")
#     code = (data.get("code") or "").strip()
#     if mode not in PROMPTS or not code:
#         return jsonify(error="Need a valid mode and some code"), 400
#     if len(code) > 8000:
#         return jsonify(error="Code too long (max 8000 characters)"), 413
#     prompt = PROMPTS[mode].format(code=code, error=data.get("error", ""))
#     try:
#         result = ask_llm(prompt)
#     except Exception as e:
#         return jsonify(error="AI failed: " + str(e)), 502
#     if mode in ("fix", "tests"):
#         result = strip_fences(result)
#     return jsonify(result=result)

# if __name__ == "__main__":
#     app.run(port=5001, debug=True)


import os, re, time, logging, requests
from flask import Flask, request, jsonify
from flask_cors import CORS
from db import save, recent, add_feedback, stats

app = Flask(__name__)
CORS(app)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/generate")
MODEL = os.getenv("MODEL", "llama3.2:3b")
FALLBACK_MODEL = os.getenv("FALLBACK_MODEL", "llama3.2:1b")
MOCK = os.getenv("MOCK", "0") == "1"
PROMPT_VERSION = "v1"

PROMPTS = {
    "explain": "Explain this Python code line by line in very simple English:\n{code}",
    "debug": "Find the root cause of this problem. Be short.\nCode:\n{code}\nErrors:\n{error}",
    "fix": "Return ONLY the full corrected Python code. No markdown, no talk.\nCode:\n{code}\nErrors:\n{error}",
    "tests": "Write pytest unit tests for this code. Return only code.\n{code}",
    "improve": "Suggest a cleaner, more maintainable version and say why:\n{code}",
}

def call_ollama(model, prompt):
    r = requests.post(OLLAMA_URL,
                      json={"model": model, "prompt": prompt, "stream": False},
                      timeout=120)
    r.raise_for_status()
    j = r.json()
    return j["response"], j.get("prompt_eval_count", 0), j.get("eval_count", 0)

def ask_llm(prompt):
    if MOCK:
        return "MOCK ANSWER for: " + prompt[:60], 0, 0, "mock"
    for model in (MODEL, FALLBACK_MODEL):
        try:
            text, tin, tout = call_ollama(model, prompt)
            return text, tin, tout, model
        except Exception as e:
            logging.warning("model %s failed: %s", model, e)
    raise RuntimeError("all models failed")

def strip_fences(text):
    return re.sub(r"^```\w*\n|\n```$", "", text.strip())

@app.post("/analyze")
def analyze():
    data = request.get_json(silent=True) or {}
    mode = data.get("mode")
    code = (data.get("code") or "").strip()
    if mode not in PROMPTS or not code:
        return jsonify(error="Need a valid mode and some code"), 400
    if len(code) > 8000:
        return jsonify(error="Code too long (max 8000 characters)"), 413
    prompt = PROMPTS[mode].format(code=code, error=data.get("error", ""))
    start = time.time()
    try:
        result, tin, tout, used = ask_llm(prompt)
    except Exception as e:
        return jsonify(error="AI failed: " + str(e)), 502
    ms = int((time.time() - start) * 1000)
    if mode in ("fix", "tests"):
        result = strip_fences(result)
    logging.info("mode=%s model=%s ms=%d tokens_in=%d tokens_out=%d",
                 mode, used, ms, tin, tout)
    rid = save(mode, code, result, {
        "prompt_version": PROMPT_VERSION, "model": used,
        "ms": ms, "tokens_in": tin, "tokens_out": tout})
    return jsonify(result=result, id=rid, ms=ms)

@app.post("/feedback")
def feedback():
    d = request.get_json(silent=True) or {}
    if d.get("vote") not in ("up", "down") or not d.get("id"):
        return jsonify(error="Need id and vote (up or down)"), 400
    return jsonify(ok=add_feedback(d["id"], d["vote"]))

@app.get("/stats")
def get_stats():
    return jsonify(items=stats())

@app.get("/history")
def history():
    return jsonify(items=recent())

if __name__ == "__main__":
    app.run(port=5001, debug=True)