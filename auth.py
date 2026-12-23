import re
from pathlib import Path
from secrets import token_hex

import click
from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from pymysql.err import IntegrityError, ProgrammingError
from werkzeug.security import check_password_hash, generate_password_hash

from db import execute, fetch_one, get_db


auth = Blueprint("auth", __name__)
USERNAME_PATTERN = re.compile(r"[a-z0-9._-]{3,32}")
UNKNOWN_USER_HASH = generate_password_hash(token_hex(32))


@auth.before_app_request
def require_login():
    if request.endpoint in {None, "static"}:
        return

    # Session lưu ID sau khi đăng nhập. Flask tra lại tài khoản để dùng trong yêu cầu hiện tại.
    user_id = session.get("user_id")
    g.user = None
    if user_id is not None:
        g.user = fetch_one("SELECT id, username FROM users WHERE id = %s", (user_id,))
        if g.user is None:
            session.clear()

    if g.user is None and request.endpoint != "auth.login":
        return redirect(url_for("auth.login"))


@auth.after_app_request
def prevent_private_caching(response):
    if request.endpoint is not None and request.endpoint != "static":
        response.cache_control.no_store = True
    return response


@auth.route("/login", methods=["GET", "POST"])
def login():
    if g.user is not None:
        return redirect(url_for("dashboard"))

    username = ""
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        if USERNAME_PATTERN.fullmatch(username) and 1 <= len(password) <= 128:
            try:
                user = fetch_one(
                    "SELECT id, password_hash FROM users WHERE username = %s", (username,)
                )
            except ProgrammingError as error:
                if error.args[0] != 1146:
                    raise
                flash("Hãy tạo tài khoản lễ tân bằng lệnh create-admin trước khi đăng nhập.", "error")
                return render_template("login.html", username=username), 503

            # Dùng mã băm mẫu cho tên chưa tồn tại để giảm chênh lệch thời gian phản hồi.
            password_hash = user["password_hash"] if user else UNKNOWN_USER_HASH
            if check_password_hash(password_hash, password) and user:
                session.clear()
                session["user_id"] = user["id"]
                session.permanent = True
                return redirect(url_for("dashboard"))

        flash("Tên đăng nhập hoặc mật khẩu không đúng.", "error")

    return render_template("login.html", username=username[:32])


@auth.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


@click.argument("username")
def create_admin(username):
    """Create a front-desk account and prompt for its password."""
    username = username.strip().lower()
    if not USERNAME_PATTERN.fullmatch(username):
        raise click.ClickException("Use 3-32 letters, digits, periods, underscores or hyphens for the username.")

    password = click.prompt("Password", hide_input=True, confirmation_prompt=True)
    if not 12 <= len(password) <= 128:
        raise click.ClickException("The password must be 12-128 characters long.")

    # Có thể chạy trên volume đã được tạo trước khi có tính năng đăng nhập.
    execute(Path(__file__).with_name("auth.sql").read_text(encoding="utf-8"))
    try:
        # MySQL lưu kết quả băm. Khi đăng nhập, Werkzeug kiểm tra mật khẩu dựa trên giá trị này.
        execute(
            "INSERT INTO users (username, password_hash) VALUES (%s, %s)",
            (username, generate_password_hash(password)),
        )
    except IntegrityError as error:
        if error.args[0] != 1062:
            raise
        raise click.ClickException("This username already exists.") from None
    get_db().commit()
    click.echo(f"Created front-desk account: {username}")
