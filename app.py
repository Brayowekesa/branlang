from flask import Flask, render_template, request, jsonify
import io, contextlib, os
import requests
from dotenv import load_dotenv

# Load .env
load_dotenv()

# Use centralized runner from branlang.py
from branlang import run
from common import BranError, describe
import stdlib
import sandbox

app = Flask(__name__, template_folder='templates')

# ---- safe mode -----------------------------------------------------------
# In safe mode /run executes programs in a separate worker process (sandbox.py) with no
# read_file/write_file/file imports, and with time, memory and output limits.
# `python app.py` on 127.0.0.1 (the default) runs in full mode, as before. Safe mode is on
# whenever the server is bound to another address, and whenever this app is served some
# other way (flask run, gunicorn, ...), because then the address is unknown.
# BRANLANG_SAFE_MODE=1 / 0 forces it on / off.
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def env_flag(name):
    """True / False for an on/off environment variable, or None when it is not set."""
    value = os.getenv(name, "").strip().lower()
    if not value:
        return None
    return value in ("1", "true", "yes", "on")


def is_local_host(host):
    return host in LOCAL_HOSTS or host.startswith("127.")


def env_number(name, default):
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


app.config.update(
    SAFE_MODE=env_flag("BRANLANG_SAFE_MODE") is not False,  # served by an unknown server: safe
    SAFE_TIME_LIMIT=env_number("BRANLANG_TIME_LIMIT", sandbox.DEFAULT_TIME_LIMIT),
    SAFE_OUTPUT_LIMIT=int(env_number("BRANLANG_OUTPUT_LIMIT", sandbox.DEFAULT_OUTPUT_LIMIT)),
    SAFE_MEMORY_LIMIT_MB=int(env_number("BRANLANG_MEMORY_LIMIT_MB", sandbox.DEFAULT_MEMORY_LIMIT_MB)),
    SAFE_MAX_CODE=100_000,  # characters of source code accepted in safe mode
)


@app.route('/')
def index():
    return render_template('index.html')

@app.route('/run', methods=['POST'])
def run_code():
    data = request.get_json() or {}
    source = data.get('code', '')
    stdin_text = data.get('stdin', None)  # None => interactive mode, "" => batch zero-lines
    if app.config['SAFE_MODE']:
        return run_code_safely(source, stdin_text)

    buf = io.StringIO()
    # Plots made with plot.show() are captured as SVG text instead of being saved to files.
    with stdlib.capture_figures() as plots:
        try:
            with contextlib.redirect_stdout(buf):
                # pass stdin_text exactly as provided; branlang.run interprets None vs ""
                run(source, stdin_text=stdin_text)
            return jsonify({"ok": True, "output": buf.getvalue(), "plots": plots})
        except Exception as e:
            message = describe(e) if isinstance(e, BranError) else str(e)
            # Plots shown before the error are still returned.
            return jsonify({"ok": False, "error": message, "output": buf.getvalue(), "plots": plots}), 400

def run_code_safely(source, stdin_text):
    """/run in safe mode: the program runs in a resource-limited worker process."""
    if not isinstance(source, str) or not (stdin_text is None or isinstance(stdin_text, str)):
        return jsonify({"ok": False, "output": "", "plots": [],
                        "error": "BranLang Error: The code and the input must be text."}), 400
    if len(source) > app.config['SAFE_MAX_CODE']:
        return jsonify({"ok": False, "output": "", "plots": [],
                        "error": "BranLang Error: The program is too long for the web playground "
                                 f"(safe mode accepts up to {app.config['SAFE_MAX_CODE']:,} characters)."}), 400
    # No keyboard on a server: a program that asks for input gets "No more input available."
    result = sandbox.run_in_subprocess(
        source, stdin_text="" if stdin_text is None else stdin_text,
        time_limit=app.config['SAFE_TIME_LIMIT'], output_limit=app.config['SAFE_OUTPUT_LIMIT'],
        memory_limit_mb=app.config['SAFE_MEMORY_LIMIT_MB'])
    return jsonify(result), (200 if result["ok"] else 400)


@app.route('/reference')
def reference():
    # Cheat sheet for the IDE's Quick Reference drawer.
    from stdlib.reference import REFERENCE
    return jsonify(REFERENCE)

# ---- Examples menu -------------------------------------------------------
# Each examples/<id>.bl starts with two comment lines: the title, then a one-line description.
EXAMPLES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'examples')
EXAMPLE_ORDER = ("engineering", "rc_circuit", "ac_impedance", "projectile", "damped_spring",
                 "lab_data", "genz_mode")  # menu order; any other examples follow alphabetically


def example_ids():
    found = sorted(f[:-3] for f in os.listdir(EXAMPLES_DIR) if f.endswith('.bl'))
    return [i for i in EXAMPLE_ORDER if i in found] + [i for i in found if i not in EXAMPLE_ORDER]


def example_path(example_id):
    """The file for an example id, or None. Only ids listed from examples/ are accepted,
    so a request can never read a file outside that folder."""
    return os.path.join(EXAMPLES_DIR, example_id + '.bl') if example_id in example_ids() else None


def example_info(example_id):
    comments = []
    with open(example_path(example_id), encoding='utf-8') as f:
        for line in f:
            if not line.startswith('//') or len(comments) == 2:
                break
            comments.append(line[2:].strip())
    title = comments[0] if comments else example_id.replace('_', ' ').capitalize()
    description = comments[1] if len(comments) > 1 else ''
    return {"id": example_id, "title": title, "description": description}


@app.route('/examples')
def examples():
    return jsonify([example_info(i) for i in example_ids()])


@app.route('/examples/<example_id>')
def example(example_id):
    path = example_path(example_id)
    if path is None:
        return jsonify({"error": f"No example called '{example_id}'."}), 404
    with open(path, encoding='utf-8') as f:
        return jsonify({**example_info(example_id), "code": f.read()})


@app.route('/complete', methods=['POST'])
def complete():
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        return jsonify({"error": "Missing Google API Key"}), 500

    data = request.get_json() or {}
    user_code = data.get('code', '')

    # Prepare the prompt for BranLang
    prompt_text = f"""
    You are an expert coder in a language called BranLang.
    BranLang syntax uses 'mem' for variables, 'fn' for functions, 'show' for output.
    Complete the following code snippet. Do not explain, just provide the code completion.
    
    Code:
    {user_code}
    """

    model_name = os.getenv("GEMINI_MODEL", "gemini-1.5-flash-latest")
    # The key goes in a header, never in the URL, so it cannot show up in error messages or logs.
    gemini_url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
    payload = {
        "contents": [{
            "parts": [{"text": prompt_text}]
        }]
    }

    try:
        response = requests.post(gemini_url, json=payload, timeout=30,
                                 headers={'Content-Type': 'application/json', 'x-goog-api-key': api_key})
        if response.status_code == 200:
            result = response.json()
            # Extract text from Gemini response structure
            completion = result.get('candidates', [{}])[0].get('content', {}).get('parts', [{}])[0].get('text', '// AI returned no text')
            return jsonify({"completion": completion})
        else:
            # Only the status code: the service's response body is not passed on to users.
            return jsonify({"error": f"AI Error: the completion service answered with status {response.status_code}."}), 500
    except Exception:
        # Fixed text: a network error's own message can include request details.
        return jsonify({"error": "AI Error: could not reach the completion service."}), 500

if __name__ == '__main__':
    host = os.getenv("BRANLANG_HOST", "127.0.0.1")
    port = int(os.getenv("BRANLANG_PORT", "5000"))
    forced = env_flag("BRANLANG_SAFE_MODE")
    app.config['SAFE_MODE'] = forced if forced is not None else not is_local_host(host)
    # The Flask debugger lets anyone who can reach it run Python code, so it is used only
    # when FLASK_DEBUG=1 asks for it, and only on localhost.
    debug = bool(env_flag("FLASK_DEBUG"))
    if debug and not is_local_host(host):
        print("FLASK_DEBUG is ignored: the debugger is only allowed on localhost.")
        debug = False
    mode = "safe mode" if app.config['SAFE_MODE'] else "full mode: programs can use your files"
    print(f"BranLang web IDE on http://{host}:{port} ({mode})")
    app.run(host=host, port=port, debug=debug)