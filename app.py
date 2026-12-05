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

app = Flask(__name__, template_folder='templates')


@app.route('/')
def index():
    return render_template('index.html')

@app.route('/run', methods=['POST'])
def run_code():
    data = request.get_json() or {}
    source = data.get('code', '')
    stdin_text = data.get('stdin', None)  # None => interactive mode, "" => batch zero-lines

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
    gemini_url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
    payload = {
        "contents": [{
            "parts": [{"text": prompt_text}]
        }]
    }

    try:
        response = requests.post(gemini_url, json=payload, headers={'Content-Type': 'application/json'})
        if response.status_code == 200:
            result = response.json()
            # Extract text from Gemini response structure
            completion = result.get('candidates', [{}])[0].get('content', {}).get('parts', [{}])[0].get('text', '// AI returned no text')
            return jsonify({"completion": completion})
        else:
            return jsonify({"error": f"AI Error: {response.status_code} - {response.text}"}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    app.run(debug=True, port=5000)