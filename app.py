import os

from cs50 import SQL
from flask import Flask, flash, redirect, render_template, request, session
from flask_session import Session
from werkzeug.security import check_password_hash, generate_password_hash

from helpers import apology, login_required, lookup, usd

# Configure application
app = Flask(__name__)

# Custom filter
app.jinja_env.filters["usd"] = usd

# Configure session to use filesystem (instead of signed cookies)
app.config["SESSION_PERMANENT"] = False
app.config["SESSION_TYPE"] = "filesystem"
Session(app)

# Configure CS50 Library to use SQLite database
db = SQL("sqlite:///finance.db")


@app.after_request
def after_request(response):
    """Ensure responses aren't cached"""
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Expires"] = 0
    response.headers["Pragma"] = "no-cache"
    return response


@app.route("/")
@login_required
def index():
    """Show portfolio of stocks"""

    id = session["user_id"]
    rows = db.execute("SELECT * FROM portfolio WHERE id = ? AND action = 'BUY'", id)
    for row in rows:
        symbol = row["stock"]      # This is now a clean string like "AAPL"
        data = lookup(symbol)      # Get the latest data from the API
        if data:
            current_price = data["price"]  # This is a float (number)

            # 3. Update the existing row instead of Inserting a new one
            db.execute(
                "UPDATE portfolio SET c_price = ? WHERE id = ? AND stock = ? AND action = 'BUY' ", current_price, id, symbol)

    cash = db.execute("SELECT cash FROM users WHERE id = ?", id)[0]["cash"]
    total_shares = db.execute("SELECT SUM(shares) FROM portfolio WHERE id = ? AND action = 'BUY'", id)[
        0]["SUM(shares)"]
    result = db.execute("SELECT SUM(shares * c_price) AS total FROM portfolio WHERE id = ?", id)
    c_value = result[0]["total"] or 0

    return render_template("index.html", transactions=rows, cash=int(cash), total_shares=total_shares, c_value=int(c_value))


@app.route("/buy", methods=["GET", "POST"])
@login_required
def buy():
    """Buy shares of stock"""
    if request.method == "POST":
        symbol = request.form.get("symbol")
        shares_str = request.form.get("shares")

        # 1. Basic Validation
        if not symbol or not shares_str:
            return apology("Missing fields", 400)

        try:
            shares = int(shares_str)
            if shares < 1:
                return apology("Invalid No. of shares", 400)
        except ValueError:
            return apology("Shares must be a whole number", 400)

        # 2. Lookup Stock
        quote = lookup(symbol)
        if not quote:
            return apology("Invalid symbol", 400)

        price = quote["price"]
        price = float(price)
        total_cost = price * shares

        # 3. Get User ID and Cash
        user_id = session["user_id"]
        rowss = db.execute("SELECT cash FROM users WHERE id = ?", user_id)
        cash = rowss[0]["cash"]

        # 4. Check Funds
        if cash < total_cost:
            return apology("Not enough money", 400)

        # 5. Update Database

        # Record the transaction (History)
        db.execute("INSERT INTO transactions (user_id, stock, shares, price, action) VALUES (?, ?, ?, ?, ?)",
                   user_id, symbol.upper(), shares, price, "BUY")

        rows = db.execute("SELECT stock FROM portfolio WHERE id = ?", user_id)
        if not rows:
            # If they don't own it, INSERT a new row
            db.execute("INSERT INTO portfolio (id, stock, shares, price, c_price, action) VALUES (?, ?, ?, ?, ?, ?)",
                       user_id, symbol.upper(), shares, price, price, "BUY")
        else:
            # If they DO own it, let SQL do the addition: shares = shares + ?
            db.execute("UPDATE portfolio SET shares = shares + ? WHERE id = ? AND stock = ?",
                       shares, user_id, symbol.upper())

        # Update User's Cash balance
        db.execute("UPDATE users SET cash = cash - ? WHERE id = ?", total_cost, user_id)
        flash("Bought!")
        return redirect("/")
    else:
        # If GET, just show the buy form
        return render_template("buy.html")


@app.route("/history")
@login_required
def history():
    """Show history of transactions"""
    if request.method == "GET":
        rows = db.execute("SELECT * FROM transactions WHERE user_id = ?", session["user_id"])

        return render_template("history.html", transactions=rows)


@app.route("/login", methods=["GET", "POST"])
def login():
    """Log user in"""

    # Forget any user_id
    session.clear()

    # User reached route via POST (as by submitting a form via POST)
    if request.method == "POST":
        # Ensure username was submitted
        if not request.form.get("username"):
            return apology("must provide username", 403)

        # Ensure password was submitted
        elif not request.form.get("password"):
            return apology("must provide password", 403)

        # Query database for username
        rows = db.execute(
            "SELECT * FROM users WHERE username = ?", request.form.get("username")
        )

        # Ensure username exists and password is correct
        if len(rows) != 1 or not check_password_hash(
            rows[0]["hash"], request.form.get("password")
        ):
            return apology("invalid username and/or password", 403)

        # Remember which user has logged in
        session["user_id"] = rows[0]["id"]

        # Redirect user to home page
        return redirect("/")

    # User reached route via GET (as by clicking a link or via redirect)
    else:
        return render_template("login.html")


@app.route("/logout")
def logout():
    """Log user out"""

    # Forget any user_id
    session.clear()

    # Redirect user to login form
    return redirect("/")


@app.route("/quote", methods=["GET", "POST"])
@login_required
def quote():
    """Get stock quote."""
    if request.method == "POST":
        stock = lookup(request.form.get("symbol"))

        if not stock:
            return apology("Stock is invalid", 400)

        return render_template("quoted.html", stock=stock)

    else:
        return render_template("quote.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    """Register user"""
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")
        confirmation = request.form.get("confirmation")

        if not username or not password or not confirmation:
            return apology("Provide username and password", 400)

        if password != confirmation:
            return apology("Passwords does not match", 400)

        rows = db.execute("SELECT * FROM users WHERE username= ?", username)
        if len(rows) != 0:
            return apology("Username already exists", 400)

        hash = generate_password_hash(password)
        id = db.execute("INSERT INTO users (username, hash) VALUES(?, ?)", username, hash)
        session["user_id"] = id
        return redirect("/")
    else:
        return render_template("register.html")


@app.route("/sell", methods=["GET", "POST"])
@login_required
def sell():
    """Sell shares of stock"""
    if request.method == "POST":
        symbol = request.form.get("symbol")
        try:
            shares = int(request.form.get("shares"))
        except (ValueError, TypeError):
            return apology("Invalid number of shares", 400)

        # check symbol and shares
        if not symbol.upper():
            return apology("Invalid stock", 400)

        if shares <= 0:
            return apology("Please select shares", 400)

        stock = lookup(symbol.upper())

        if not stock:
            return apology("Invalid stock", 400)

        c_price = stock["price"]
        rows = db.execute(
            "SELECT SUM(shares) AS total FROM transactions WHERE user_id = ? AND stock = ?", session["user_id"], symbol)
        current_shares = rows[0]["total"] or 0

        if not current_shares or shares > current_shares:
            return apology("Not enough shares", 400)

        db.execute("UPDATE users SET cash = cash + ? WHERE id = ?",
                   c_price*shares, session["user_id"])
        db.execute("INSERT INTO transactions (user_id, stock, price, shares, action) VALUES(?, ?, ?, ?, ?)",
                   session["user_id"], symbol.upper(), c_price, shares, "SELL")
        db.execute("UPDATE portfolio SET shares = shares - ?  WHERE id = ? AND stock = ?",
                   shares, session["user_id"], symbol.upper())

        flash(f"Sold {shares} shares of {stock["name"]}")
        return redirect("/")
    else:
        stocks = db.execute("SELECT stock FROM portfolio WHERE id = ? AND shares > 0", session["user_id"])
        return render_template("sell.html", stocks=stocks)


@app.route("/passwd", methods=["GET", "POST"])
@login_required
def passwd():
    if request.method == "POST":
        c_password = request.form.get("c_password")
        n_password = request.form.get("n_password")
        confirm = request.form.get("confirmation")

        if not c_password or not n_password or not confirm:
            return apology("Provide password", 400)

        if n_password != confirm:
            return apology("New password doesn't match", 400)

        rows = db.execute("SELECT * FROM users WHERE id = ?", session["user_id"])
        if len(rows) != 1 or not check_password_hash(rows[0]["hash"], c_password):
            return apology("Wrong password", 400)

        if c_password == n_password:
            return apology("Same as old password")

        hash = generate_password_hash(n_password)

        db.execute("UPDATE users SET hash = ? WHERE id = ?", hash, session["user_id"])

        flash("Password changed succesfully!")

        return redirect("/")
    else:
        return render_template("passwd.html")
