"""
GhurboDesh - Group Project Main Server (Flask + SQLite)
Runs all 4 team members' features from a single application.
"""
from flask import Flask, jsonify
from database import close_db, init_db
from features.nafiul_routes import nafiul_bp

# Teammates will uncomment/add their blueprints here when they push their features:
# from features.sadman_routes import sadman_bp

app = Flask(__name__)
PORT = 1382

app.teardown_appcontext(close_db)

# Register Feature Blueprints
app.register_blueprint(nafiul_bp)
# app.register_blueprint(sadman_bp)


@app.route("/")
def home():
    return jsonify({
        "app": "GhurboDesh Integrated Platform",
        "status": "running",
        "modules": ["payment_and_reviews"],
    })


if __name__ == "__main__":
    init_db()
    app.run(debug=True, port=PORT)