
from flask import Flask, request, jsonify, session
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from dotenv import load_dotenv
import os

load_dotenv()

app = Flask(__name__)

app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///broffles.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "None"
app.config["SESSION_COOKIE_SECURE"] = True

if not app.config["SECRET_KEY"]:
    raise RuntimeError("SECRET_KEY is missing from .env")

# FRONTEND CONNECTION
CORS(
    app,
    supports_credentials=True,
    origins=["https://broffles-1.onrender.com"]
)
db = SQLAlchemy(app)


# DATABASE TABLES

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)


class MenuItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    price = db.Column(db.Float, nullable=False)
    details = db.Column(db.Text, default="")
    available = db.Column(db.Boolean, default=True)


class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    customer_name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), default="")
    items = db.Column(db.JSON, nullable=False)
    total = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(30), default="Pending")


# LOGIN PROTECTION

def login_required(*roles):
    def decorator(function):
        @wraps(function)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                return jsonify({"error": "Please login"}), 401

            user = db.session.get(User, session["user_id"])

            if not user or user.role not in roles:
                return jsonify({"error": "Access denied"}), 403

            return function(*args, **kwargs)
        return wrapper
    return decorator


# CREATE INITIAL ADMIN ACCOUNT

with app.app_context():
    db.create_all()

    admin_username = os.environ.get("ADMIN_USERNAME")
    admin_password = os.environ.get("ADMIN_PASSWORD")

    if not admin_username or not admin_password:
        raise RuntimeError(
            "ADMIN_USERNAME or ADMIN_PASSWORD missing from .env"
        )

    existing = User.query.filter_by(
        username=admin_username
    ).first()

    if not existing:
        admin = User(
            username=admin_username,
            password=generate_password_hash(admin_password),
            role="admin"
        )
        db.session.add(admin)
        db.session.commit()


# HOME

@app.route("/")
def home():
    return jsonify({
        "status": "success",
        "message": "BROFFLES Backend is Running!"
    })


# LOGIN

@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json() or {}

    user = User.query.filter_by(
        username=data.get("username", "")
    ).first()

    if not user or not check_password_hash(
        user.password, data.get("password", "")
    ):
        return jsonify({
            "error": "Invalid username or password"
        }), 401

    session.clear()
    session["user_id"] = user.id

    return jsonify({
        "status": "success",
        "role": user.role,
        "message": "Login successful"
    })


# LOGOUT

@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"message": "Logged out"})


# CREATE STAFF ACCOUNT

@app.route("/api/staff", methods=["POST"])
@login_required("admin")
def create_staff():
    data = request.get_json() or {}

    username = data.get("username", "").strip()
    password = data.get("password", "")

    if not username or len(password) < 8:
        return jsonify({
            "error": "Username required and password must be at least 8 characters"
        }), 400

    if User.query.filter_by(username=username).first():
        return jsonify({"error": "Username already exists"}), 409

    staff = User(
        username=username,
        password=generate_password_hash(password),
        role="staff"
    )

    db.session.add(staff)
    db.session.commit()

    return jsonify({"message": "Staff account created"}), 201


# CUSTOMER: VIEW MENU

@app.route("/api/menu", methods=["GET"])
def get_menu():
    menu = MenuItem.query.filter_by(available=True).all()

    return jsonify([{
        "id": item.id,
        "name": item.name,
        "price": item.price,
        "details": item.details
    } for item in menu])


# ADMIN: ADD MENU ITEM

@app.route("/api/menu", methods=["POST"])
@login_required("admin")
def add_menu_item():
    data = request.get_json() or {}

    if not data.get("name") or data.get("price") is None:
        return jsonify({
            "error": "Name and price are required"
        }), 400

    try:
        price = float(data["price"])
        if price < 0:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid price"}), 400

    item = MenuItem(
        name=data["name"],
        price=price,
        details=data.get("details", "")
    )

    db.session.add(item)
    db.session.commit()

    return jsonify({
        "message": "Menu item added",
        "id": item.id
    }), 201


# CUSTOMER: PLACE ORDER

@app.route("/api/orders", methods=["POST"])
def place_order():
    data = request.get_json() or {}

    if (
        not data.get("customer_name")
        or not isinstance(data.get("items"), list)
        or not data["items"]
    ):
        return jsonify({
            "error": "Customer name and order items are required"
        }), 400

    try:
        total = float(data["total"])
        if total < 0:
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "Invalid order total"}), 400

    order = Order(
        customer_name=data["customer_name"],
        phone=data.get("phone", ""),
        items=data["items"],
        total=total
    )

    db.session.add(order)
    db.session.commit()

    return jsonify({
        "message": "Order placed successfully",
        "order_id": order.id
    }), 201


# ADMIN AND STAFF: VIEW ORDERS

@app.route("/api/orders", methods=["GET"])
@login_required("admin", "staff")
def get_orders():
    orders = Order.query.order_by(Order.id.desc()).all()

    return jsonify([{
        "id": order.id,
        "customer_name": order.customer_name,
        "phone": order.phone,
        "items": order.items,
        "total": order.total,
        "status": order.status
    } for order in orders])


# ADMIN AND STAFF: UPDATE ORDER STATUS

@app.route("/api/orders/<int:order_id>/status", methods=["PATCH"])
@login_required("admin", "staff")
def update_order_status(order_id):
    data = request.get_json() or {}

    allowed = [
        "Pending",
        "Preparing",
        "Ready",
        "Completed",
        "Cancelled"
    ]

    if data.get("status") not in allowed:
        return jsonify({"error": "Invalid status"}), 400

    order = db.session.get(Order, order_id)

    if not order:
        return jsonify({"error": "Order not found"}), 404

    order.status = data["status"]
    db.session.commit()

    return jsonify({"message": "Order status updated"})


if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)

