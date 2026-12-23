import os

import pymysql
from flask import g


def get_db():
    # Flask g giữ một kết nối trong suốt yêu cầu để các lệnh dùng chung giao dịch.
    if "db" not in g:
        g.db = pymysql.connect(
            host="127.0.0.1",
            port=int(os.environ.get("MYSQL_PORT", 3307)),
            user=os.environ["MYSQL_USER"],
            password=os.environ["MYSQL_PASSWORD"],
            database=os.environ["MYSQL_DATABASE"],
            charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor,
            connect_timeout=5,
            # Mỗi lần đọc thấy dữ liệu mà giao dịch khác đã commit trước câu lệnh đó.
            init_command="SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED",
        )
    return g.db


def close_db(_error=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def fetch_all(sql, params=()):
    with get_db().cursor() as cursor:
        # Truyền giá trị qua params để PyMySQL xử lý dữ liệu đầu vào của câu SQL.
        cursor.execute(sql, params)
        return cursor.fetchall()


def fetch_one(sql, params=()):
    with get_db().cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchone()


def execute(sql, params=()):
    with get_db().cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.lastrowid
