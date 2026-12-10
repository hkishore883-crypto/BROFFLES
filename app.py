
from flask import Flask, request, jsonify, session
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from dotenv import load_dotenv
from sqlalchemy import inspect, text
from datetime import datetime
import os

load_dotenv()

app = Flask(__name__)

# CONFIGURATION

app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY")

database_url = os.environ.get(
    "DATABASE_URL",
    "sqlite:///broffles.db"
)

if database_url.startswith("postgres://"):
    database_url = database_url.replace(
        "postgres://",
        "postgresql://",
        1
    )

app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "None"
app.config["SESSION_COOKIE_SECURE"] = True

if not app.config["SECRET_KEY"]:
    raise RuntimeError("SECRET_KEY is missing")

CORS(
    app,
    supports_credentials=True,
    origins=[
        "https://broffles-1.onrender.com",
        "http://127.0.0.1:5500",
        "http://localhost:5500"
    ]
)

db = SQLAlchemy(app)


# DATABASE TABLES

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    username = db.Column(
        db.String(80),
        unique=True,
        nullable=False
    )

    password = db.Column(
        db.String(255),
        nullable=False
    )

    role = db.Column(
        db.String(20),
        nullable=False
    )


class MenuItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(
        db.String(150),
        nullable=False
    )

    price = db.Column(
        db.Float,
        nullable=False
    )

    details = db.Column(
        db.Text,
        default=""
    )

    available = db.Column(
        db.Boolean,
        default=True
    )


class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    order_code = db.Column(
        db.String(40),
        nullable=True
    )

    customer_name = db.Column(
        db.String(120),
        nullable=False
    )

    phone = db.Column(
        db.String(20),
        default=""
    )

    address = db.Column(
        db.Text,
        default=""
    )

    items = db.Column(
        db.JSON,
        nullable=False
    )

    total = db.Column(
        db.Float,
        nullable=False
    )

    payment = db.Column(
        db.String(30),
        default="COD"
    )

    status = db.Column(
        db.String(30),
        default="Pending"
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )


# DATABASE MIGRATION

def migrate_orders_table():

    inspector = inspect(db.engine)

    if "order" not in inspector.get_table_names():
        return

    existing_columns = {
        column["name"]
        for column in inspector.get_columns("order")
    }

    if db.engine.dialect.name == "postgresql":
        timestamp_type = "TIMESTAMP"
    else:
        timestamp_type = "DATETIME"

    new_columns = {
        "order_code": "VARCHAR(40)",
        "address": "TEXT",
        "payment": "VARCHAR(30)",
        "created_at": timestamp_type
    }

    with db.engine.begin() as connection:

        for column_name, column_type in new_columns.items():

            if column_name not in existing_columns:

                connection.execute(
                    text(
                        f'ALTER TABLE "order" '
                        f'ADD COLUMN "{column_name}" {column_type}'
                    )
                )


# LOGIN PROTECTION

def login_required(*roles):

    def decorator(function):

        @wraps(function)
        def wrapper(*args, **kwargs):

            if "user_id" not in session:
                return jsonify({
                    "status": "error",
                    "error": "Please login"
                }), 401

            user = db.session.get(
                User,
                session["user_id"]
            )

            if not user or user.role not in roles:
                return jsonify({
                    "status": "error",
                    "error": "Access denied"
                }), 403

            return function(*args, **kwargs)

        return wrapper

    return decorator


# DATABASE INITIALIZATION

with app.app_context():

    db.create_all()

    migrate_orders_table()

    admin_username = os.environ.get("ADMIN_USERNAME")
    admin_password = os.environ.get("ADMIN_PASSWORD")

    if not admin_username or not admin_password:
        raise RuntimeError(
            "Admin environment variables are missing"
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
        user.password,
        data.get("password", "")
    ):

        return jsonify({
            "status": "error",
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

    return jsonify({
        "status": "success",
        "message": "Logged out"
    })


# CREATE STAFF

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

        return jsonify({
            "error": "Username already exists"
        }), 409

    staff = User(
        username=username,
        password=generate_password_hash(password),
        role="staff"
    )

    db.session.add(staff)
    db.session.commit()

    return jsonify({
        "status": "success",
        "message": "Staff account created"
    }), 201


# VIEW MENU

@app.route("/api/menu", methods=["GET"])
def get_menu():

    menu = MenuItem.query.filter_by(
        available=True
    ).all()

    return jsonify([
        {
            "id": item.id,
            "name": item.name,
            "price": item.price,
            "details": item.details
        }
        for item in menu
    ])


# ADD MENU ITEM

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

        return jsonify({
            "error": "Invalid price"
        }), 400

    item = MenuItem(
        name=data["name"],
        price=price,
        details=data.get("details", "")
    )

    db.session.add(item)
    db.session.commit()

    return jsonify({
        "status": "success",
        "message": "Menu item added",
        "id": item.id
    }), 201


# CUSTOMER: PLACE ORDER

@app.route("/api/orders", methods=["POST"])
def place_order():

    data = request.get_json() or {}

    customer_name = data.get("customer_name") or data.get("name") or ""
    customer_name = customer_name.strip()

    items = data.get("items")

    if not customer_name or not items:

        return jsonify({
            "status": "error",
            "error": "Customer name and items are required"
        }), 400

    if not isinstance(items, (list, str)):

        return jsonify({
            "status": "error",
            "error": "Invalid order items"
        }), 400

    try:

        total = float(data.get("total"))

        if total <= 0:
            raise ValueError()

    except (TypeError, ValueError):

        return jsonify({
            "status": "error",
            "error": "Invalid order total"
        }), 400

    try:

        order = Order(
            order_code=data.get("order_code"),
            customer_name=customer_name,
            phone=data.get("phone", ""),
            address=data.get("address", ""),
            items=items,
            total=total,
            payment=data.get("payment", "COD"),
            status="Pending",
            created_at=datetime.utcnow()
        )

        db.session.add(order)

        db.session.flush()

        if not order.order_code:
            order.order_code = f"#BRF-{order.id:04d}"

        db.session.commit()

        return jsonify({
            "status": "success",
            "message": "Order placed successfully",
            "order_id": order.id,
            "order_code": order.order_code
        }), 201

    except Exception:

        db.session.rollback()

        app.logger.exception("Order save failed")

        return jsonify({
            "status": "error",
            "error": "Could not save order"
        }), 500


# ADMIN AND STAFF: VIEW ALL ORDERS

@app.route("/api/orders", methods=["GET"])
@login_required("admin", "staff")
def get_orders():

    orders = Order.query.order_by(
        Order.id.desc()
    ).all()

    return jsonify({
        "status": "success",
        "orders": [
            {
                "id": order.id,
                "order_code": order.order_code or f"#BRF-{order.id:04d}",
                "customer_name": order.customer_name,
                "name": order.customer_name,
                "phone": order.phone,
                "address": order.address or "",
                "items": order.items,
                "total": order.total,
                "payment": order.payment or "COD",
                "status": order.status,
                "time": order.created_at.strftime("%I:%M %p")
                if order.created_at else "",
                "created_at": order.created_at.isoformat()
                if order.created_at else None
            }
            for order in orders
        ]
    })


# ADMIN AND STAFF: UPDATE ORDER STATUS

@app.route("/api/orders/<int:order_id>/status", methods=["PATCH"])
@login_required("admin", "staff")
def update_order_status(order_id):

    data = request.get_json() or {}

    allowed = [
        "Pending",
        "Preparing",
        "Ready",
        "Delivered",
        "Completed",
        "Cancelled"
    ]

    if data.get("status") not in allowed:

        return jsonify({
            "error": "Invalid status"
        }), 400

    order = db.session.get(
        Order,
        order_id
    )

    if not order:

        return jsonify({
            "error": "Order not found"
        }), 404

    order.status = data["status"]

    db.session.commit()

    return jsonify({
        "status": "success",
        "message": "Order status updated"
    })


# RUN SERVER

if __name__ == "__main__":

    app.run(
        debug=False,
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000))
    )
