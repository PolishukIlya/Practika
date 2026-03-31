from flask import Flask, render_template, request, redirect, session, url_for
from flask_mysqldb import MySQL
import os
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config.from_pyfile("config.py")

UPLOAD_FOLDER = "static/uploads"
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

mysql = MySQL(app)

def is_admin():
    return "role" in session and session["role"] == "admin"


@app.route("/")
def index():
    category = request.args.get("category")
    sort = request.args.get("sort")
    q = request.args.get("q", "")

    cur = mysql.connection.cursor()

    # Отримуємо всі категорії
    cur.execute("SELECT id, name FROM categories")
    categories = [{"id": r[0], "name": r[1]} for r in cur.fetchall()]

    # Формуємо запит для продуктів
    query = "SELECT * FROM products"
    params = []

    filters = []
    if q:
        filters.append("name LIKE %s")
        params.append(f"%{q}%")
    if category:
        filters.append("category_id = %s")
        params.append(int(category))

    if filters:
        query += " WHERE " + " AND ".join(filters)

    # Сортування по ціні
    if sort == "asc":
        query += " ORDER BY price ASC"
    elif sort == "desc":
        query += " ORDER BY price DESC"

    cur.execute(query, params)
    rows = cur.fetchall()
    cur.close()

    products = []
    for r in rows:
        products.append({
            "id": r[0],
            "name": r[1],
            "price": r[2],
            "image": r[3],
            "category_id": r[4] if len(r) > 4 else None
        })

    return render_template("index.html", products=products, categories=categories)

@app.route("/register", methods=["GET", "POST"])
def register():
    error = None
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        cur = mysql.connection.cursor()
        cur.execute("INSERT INTO users (username, password, role) VALUES (%s, %s, 'user')",
                    (username, password))
        mysql.connection.commit()
        cur.close()
        return redirect("/login")
    return render_template("register.html", error=error)

@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        cur = mysql.connection.cursor()
        cur.execute("SELECT * FROM users WHERE username=%s AND password=%s", (username, password))
        user = cur.fetchone()
        cur.close()

        if user:
            session["user"] = user[1]
            session["role"] = user[3]

            if is_admin():
                return redirect("/admin")
            else:
                return redirect("/")
        else:
            error = "Невірний логін або пароль"
    return render_template("login.html", error=error)

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

@app.route("/search")
def search():
    q = request.args.get("q", "")
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM products WHERE name LIKE %s", ("%" + q + "%",))
    rows = cur.fetchall()
    products = []
    for r in rows:
        products.append({
            "id": r[0],
            "name": r[1],
            "price": r[2],
            "image": r[3],
            "category_id": r[4] if len(r) > 4 else None
        })
    cur.close()
    return render_template("index.html", products=products, categories=[])

@app.route("/add_to_cart/<int:id>")
def add_to_cart(id):
    session.setdefault("cart", []).append(id)
    session.modified = True
    return redirect("/")

@app.route("/remove_from_cart/<int:id>")
def remove_from_cart(id):
    if "cart" in session and id in session["cart"]:
        session["cart"].remove(id)
    return redirect("/cart")

@app.route("/clear_cart")
def clear_cart():
    session["cart"] = []
    return redirect("/cart")

@app.route("/cart")
def cart():
    cart_ids = session.get("cart", [])
    if not cart_ids:
        return render_template("cart.html", items=[], total=0)

    cur = mysql.connection.cursor()
    format_strings = ",".join(["%s"] * len(cart_ids))
    cur.execute(f"SELECT * FROM products WHERE id IN ({format_strings})", tuple(cart_ids))
    rows = cur.fetchall()

    items = []
    total = 0
    for r in rows:
        items.append({
            "id": r[0],
            "name": r[1],
            "price": r[2],
            "image": r[3],
            "category_id": r[4] if len(r) > 4 else None
        })
        total += r[2]

    cur.close()
    return render_template("cart.html", items=items, total=total)

@app.route("/checkout")
def checkout():
    if "user" not in session:
        return redirect("/login")

    cart_ids = session.get("cart", [])
    if not cart_ids:
        return "Кошик порожній"

    cur = mysql.connection.cursor()
    cur.execute("SELECT id FROM users WHERE username=%s", (session["user"],))
    user_id = cur.fetchone()[0]

    cur.execute("INSERT INTO orders (user_id, total_price) VALUES (%s, %s)", (user_id, 0))
    order_id = cur.lastrowid

    total = 0
    for pid in cart_ids:
        cur.execute("SELECT price FROM products WHERE id=%s", (pid,))
        price = cur.fetchone()[0]
        total += price
        cur.execute("INSERT INTO order_items (order_id, product_id, quantity) VALUES (%s, %s, 1)", (order_id, pid))

    cur.execute("UPDATE orders SET total_price=%s WHERE id=%s", (total, order_id))
    mysql.connection.commit()
    cur.close()

    session["cart"] = []
    return "Замовлення оформлено!"

@app.route("/admin")
def admin():
    if not is_admin():
        return "Нема доступу"

    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM products")
    rows = cur.fetchall()
    products = []
    for r in rows:
        products.append({
            "id": r[0],
            "name": r[1],
            "price": r[2],
            "image": r[3],
            "category_id": r[4] if len(r) > 4 else None
        })
    cur.close()
    return render_template("admin.html", products=products)

@app.route("/admin/add", methods=["GET", "POST"])
def add_product():
    if not is_admin():
        return "Нема доступу"

    cur = mysql.connection.cursor()
    cur.execute("SELECT id, name FROM categories")
    categories = [{'id': row[0], 'name': row[1]} for row in cur.fetchall()]

    if request.method == "POST":
        file = request.files["image"]
        filename = secure_filename(file.filename)
        file.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))

        cur.execute(
            "INSERT INTO products (name, price, image, category_id) VALUES (%s,%s,%s,%s)",
            (request.form["name"], request.form["price"], filename, request.form["category"])
        )
        mysql.connection.commit()
        return redirect("/admin")

    return render_template("add_product.html", categories=categories)

@app.route("/admin/delete/<int:id>")
def delete_product(id):
    if not is_admin():
        return "Нема доступу"

    cur = mysql.connection.cursor()
    cur.execute("DELETE FROM products WHERE id=%s", (id,))
    mysql.connection.commit()
    cur.close()
    return redirect("/admin")

@app.route("/admin/edit/<int:id>", methods=["GET", "POST"])
def edit_product(id):
    if not is_admin():
        return "Нема доступу"

    cur = mysql.connection.cursor()
    if request.method == "POST":
        file = request.files.get("image")
        if file and file.filename:
            filename = secure_filename(file.filename)
            file.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))
            cur.execute("UPDATE products SET name=%s, price=%s, image=%s WHERE id=%s",
                        (request.form["name"], request.form["price"], filename, id))
        else:
            cur.execute("UPDATE products SET name=%s, price=%s WHERE id=%s",
                        (request.form["name"], request.form["price"], id))
        mysql.connection.commit()
        cur.close()
        return redirect("/admin")

    cur.execute("SELECT * FROM products WHERE id=%s", (id,))
    r = cur.fetchone()
    product = {
        "id": r[0],
        "name": r[1],
        "price": r[2],
        "image": r[3],
        "category_id": r[4] if len(r) > 4 else None
    }
    cur.close()
    return render_template("edit_product.html", product=product)

@app.route("/admin/orders")
def orders():
    if not is_admin():
        return "Нема доступу"

    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT orders.id, users.username, orders.total_price, orders.created_at
        FROM orders JOIN users ON orders.user_id = users.id
    """)
    rows = cur.fetchall()
    orders_list = []
    for r in rows:
        orders_list.append({
            "id": r[0],
            "username": r[1],
            "total_price": r[2],
            "created_at": r[3]
        })
    cur.close()
    return render_template("orders.html", orders=orders_list)

@app.route("/admin/order/<int:id>")
def order_detail(id):
    if not is_admin():
        return "Нема доступу"

    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT products.name, products.price
        FROM order_items
        JOIN products ON order_items.product_id = products.id
        WHERE order_items.order_id=%s
    """, (id,))
    rows = cur.fetchall()
    items = []
    for r in rows:
        items.append({
            "name": r[0],
            "price": r[1]
        })
    cur.close()
    return render_template("orders_detail.html", items=items)

@app.route("/product/<int:id>")
def product_page(id):
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM products WHERE id=%s", (id,))
    r = cur.fetchone()
    if r:
        product = {
            "id": r[0],
            "name": r[1],
            "price": r[2],
            "image": r[3],
            "category_id": r[4] if len(r) > 4 else None
        }
    else:
        product = None
    cur.close()
    return render_template("product.html", product=product)

if __name__ == "__main__":
    app.run(debug=True)