from flask import Flask, jsonify, render_template
from supabase_client import supabase

app = Flask(__name__)

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/health/supabase")
def health_supabase():
    """Endpoint sederhana untuk memverifikasi konfigurasi klien Supabase."""
    return jsonify({
        "status": "ok",
        "supabase_url": str(supabase.supabase_url),
    })

if __name__ == "__main__":
    app.run(debug=True)