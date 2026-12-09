from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import certifi
import pymysql
import streamlit as st
from pymysql.cursors import DictCursor

BASE_DIR = Path(__file__).resolve().parent
SCHEMA_PATH = BASE_DIR / "schema.sql"
SEED_PATH = BASE_DIR / "seed.sql"

PHONE_PATTERN = re.compile(r"^[0-9+\-()\s]{7,20}$")
DB_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_]+$")


class DBConfigError(Exception):
    """Raised when .streamlit/secrets.toml is missing or incomplete."""


def _load_db_config() -> dict[str, Any]:
    """Load TiDB Cloud connection settings from .streamlit/secrets.toml."""
    try:
        secrets = st.secrets
        if "tidb" not in secrets:
            raise DBConfigError(
                "`.streamlit/secrets.toml` 파일에 `[tidb]` 섹션이 없습니다. "
                "`secrets.toml.example` 파일을 참고해 접속 정보를 입력해 주세요."
            )
        cfg = dict(secrets["tidb"])
    except DBConfigError:
        raise
    except Exception as exc:
        raise DBConfigError(
            "`.streamlit/secrets.toml` 파일을 읽을 수 없습니다. "
            "`secrets.toml.example`을 `.streamlit/secrets.toml`로 복사한 뒤 TiDB Cloud 접속 정보를 입력해 주세요."
        ) from exc

    required_fields = {
        "host": "호스트(host)",
        "user": "사용자(user)",
        "password": "비밀번호(password)",
        "database": "데이터베이스명(database)",
    }
    missing = [
        label
        for key, label in required_fields.items()
        if not str(cfg.get(key, "")).strip()
    ]
    if missing:
        raise DBConfigError(
            f"`.streamlit/secrets.toml`의 `[tidb]` 설정에서 다음 항목이 비어 있습니다: {', '.join(missing)}"
        )

    raw_port = str(cfg.get("port", "")).strip()
    if raw_port:
        try:
            port = int(raw_port)
        except ValueError as exc:
            raise DBConfigError(
                f"포트(port) 값이 올바른 숫자가 아닙니다: {raw_port}"
            ) from exc
    else:
        port = 4000

    raw_ssl_ca = str(cfg.get("ssl_ca", "")).strip()
    if raw_ssl_ca:
        ssl_ca_path = Path(raw_ssl_ca).expanduser()
        if not ssl_ca_path.is_file():
            raise DBConfigError(
                f"`.streamlit/secrets.toml`에 지정한 `ssl_ca` 인증서 파일을 찾을 수 없습니다: {ssl_ca_path}"
            )
        ssl_ca = str(ssl_ca_path)
    else:
        ssl_ca = certifi.where()

    return {
        "host": str(cfg["host"]).strip(),
        "port": port,
        "user": str(cfg["user"]).strip(),
        "password": str(cfg["password"]),
        "database": str(cfg["database"]).strip(),
        "ssl_ca": ssl_ca,
    }


def get_connection(use_database: bool = True) -> pymysql.connections.Connection:
    """Create a SSL-enabled PyMySQL connection to TiDB Cloud."""
    cfg = _load_db_config()
    connect_kwargs: dict[str, Any] = {
        "host": cfg["host"],
        "port": cfg["port"],
        "user": cfg["user"],
        "password": cfg["password"],
        "charset": "utf8mb4",
        "cursorclass": DictCursor,
        "autocommit": False,
        "connect_timeout": 10,
        "read_timeout": 20,
        "write_timeout": 20,
        "ssl_ca": cfg["ssl_ca"],
        "ssl_verify_cert": True,
        "ssl_verify_identity": True,
    }
    if use_database:
        connect_kwargs["database"] = cfg["database"]

    return pymysql.connect(**connect_kwargs)


def _split_sql_statements(sql_text: str) -> list[str]:
    """Split a SQL script into individual statements while respecting quotes and comments."""
    statements: list[str] = []
    buffer: list[str] = []
    in_single_quote = False
    in_double_quote = False
    in_line_comment = False
    i = 0
    length = len(sql_text)

    while i < length:
        ch = sql_text[i]
        nxt = sql_text[i + 1] if i + 1 < length else ""

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
                buffer.append(ch)
            i += 1
            continue

        if not in_single_quote and not in_double_quote:
            if ch == "-" and nxt == "-":
                in_line_comment = True
                i += 2
                continue
            if ch == "#":
                in_line_comment = True
                i += 1
                continue

        if ch == "'" and not in_double_quote:
            if in_single_quote and nxt == "'":
                buffer.append("''")
                i += 2
                continue
            if i > 0 and sql_text[i - 1] == "\\" and in_single_quote:
                buffer.append(ch)
                i += 1
                continue
            in_single_quote = not in_single_quote
            buffer.append(ch)
            i += 1
            continue

        if ch == '"' and not in_single_quote:
            if i > 0 and sql_text[i - 1] == "\\" and in_double_quote:
                buffer.append(ch)
                i += 1
                continue
            in_double_quote = not in_double_quote
            buffer.append(ch)
            i += 1
            continue

        if ch == ";" and not in_single_quote and not in_double_quote:
            stmt = "".join(buffer).strip()
            if stmt:
                statements.append(stmt)
            buffer.clear()
            i += 1
            continue

        buffer.append(ch)
        i += 1

    trailing = "".join(buffer).strip()
    if trailing:
        statements.append(trailing)
    return statements


def _execute_sql_file(conn: pymysql.connections.Connection, path: Path) -> None:
    """Execute DDL/DML statements from a SQL file inside the active database."""
    sql_text = path.read_text(encoding="utf-8")
    statements = _split_sql_statements(sql_text)
    with conn.cursor() as cur:
        for stmt in statements:
            upper = stmt.lstrip().upper()
            # Keep execution bound to the database configured in secrets.toml
            if upper.startswith("CREATE DATABASE") or upper.startswith("USE "):
                continue
            cur.execute(stmt)
    conn.commit()


def ensure_database_initialized() -> bool:
    """Create tables from schema.sql and load seed.sql if tables are missing.

    Returns True if schema/seed initialization ran during this call, False if already ready.
    """
    cfg = _load_db_config()
    db_name = cfg["database"]

    try:
        conn = get_connection(use_database=True)
    except pymysql.err.OperationalError as exc:
        # 1049: Unknown database -> try creating it first
        if exc.args and exc.args[0] == 1049:
            if not DB_NAME_PATTERN.match(db_name):
                raise DBConfigError(
                    f"데이터베이스 이름(`{db_name}`)을 생성할 수 없습니다. 영문, 숫자, 밑줄(_)만 사용하거나 미리 생성해 주세요."
                ) from exc
            admin_conn = get_connection(use_database=False)
            try:
                with admin_conn.cursor() as cur:
                    cur.execute(
                        f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                        "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                    )
                admin_conn.commit()
            finally:
                admin_conn.close()
            conn = get_connection(use_database=True)
        else:
            raise

    initialized_now = False
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = DATABASE()
                  AND table_name IN ('categories', 'restaurants', 'reviews')
                """
            )
            existing_tables = {
                row["table_name"].lower()
                if "table_name" in row
                else row["TABLE_NAME"].lower()
                for row in cur.fetchall()
            }

        if len(existing_tables) < 3:
            _execute_sql_file(conn, SCHEMA_PATH)
            initialized_now = True

        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM categories")
            cat_count = int(cur.fetchone()["cnt"])

        if cat_count == 0:
            _execute_sql_file(conn, SEED_PATH)
            initialized_now = True
    finally:
        conn.close()

    return initialized_now


def get_categories() -> list[dict[str, Any]]:
    """Fetch all categories ordered by ID."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, description, created_at
                FROM categories
                ORDER BY id ASC
                """
            )
            return list(cur.fetchall())
    finally:
        conn.close()


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_restaurants(
    keyword: str = "",
    category_id: int | None = None,
    sort_by: str = "latest",
) -> list[dict[str, Any]]:
    """Search and filter restaurants with category info and review summary using JOIN."""
    order_clause_map = {
        "latest": "r.id DESC",
        "rating": "avg_rating DESC, review_count DESC, r.id DESC",
        "reviews": "review_count DESC, avg_rating DESC, r.id DESC",
        "name": "r.name ASC",
    }
    order_clause = order_clause_map.get(sort_by, "r.id DESC")

    conditions: list[str] = []
    params: list[Any] = []

    cleaned_keyword = keyword.strip()
    if cleaned_keyword:
        like_value = f"%{_escape_like(cleaned_keyword)}%"
        conditions.append(
            "(r.name LIKE %s OR r.address LIKE %s OR COALESCE(r.signature_menu, '') LIKE %s "
            "OR COALESCE(r.description, '') LIKE %s)"
        )
        params.extend([like_value, like_value, like_value, like_value])

    if category_id is not None:
        conditions.append("r.category_id = %s")
        params.append(category_id)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    query = f"""
        SELECT
            r.id,
            r.category_id,
            c.name AS category_name,
            r.name,
            r.address,
            r.phone,
            r.signature_menu,
            r.opening_hours,
            r.description,
            r.created_at,
            r.updated_at,
            COUNT(rv.id) AS review_count,
            ROUND(AVG(rv.rating), 1) AS avg_rating
        FROM restaurants r
        INNER JOIN categories c ON r.category_id = c.id
        LEFT JOIN reviews rv ON rv.restaurant_id = r.id
        {where_sql}
        GROUP BY
            r.id, r.category_id, c.name, r.name, r.address, r.phone,
            r.signature_menu, r.opening_hours, r.description, r.created_at, r.updated_at
        ORDER BY {order_clause}
    """

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(query, params)
            return list(cur.fetchall())
    finally:
        conn.close()


def get_restaurant_detail_with_reviews(
    restaurant_id: int,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Fetch a single restaurant (with category JOIN) and its connected reviews (with JOIN)."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    r.id,
                    r.category_id,
                    c.name AS category_name,
                    c.description AS category_description,
                    r.name,
                    r.address,
                    r.phone,
                    r.signature_menu,
                    r.opening_hours,
                    r.description,
                    r.created_at,
                    r.updated_at
                FROM restaurants r
                INNER JOIN categories c ON r.category_id = c.id
                WHERE r.id = %s
                """,
                (restaurant_id,),
            )
            restaurant = cur.fetchone()
            if restaurant is None:
                return None, []

            cur.execute(
                """
                SELECT
                    rv.id,
                    rv.restaurant_id,
                    r.name AS restaurant_name,
                    c.name AS category_name,
                    rv.author_name,
                    rv.rating,
                    rv.content,
                    rv.visited_at,
                    rv.created_at
                FROM reviews rv
                INNER JOIN restaurants r ON rv.restaurant_id = r.id
                INNER JOIN categories c ON r.category_id = c.id
                WHERE r.id = %s
                ORDER BY rv.visited_at DESC, rv.created_at DESC, rv.id DESC
                """,
                (restaurant_id,),
            )
            reviews = list(cur.fetchall())
            return restaurant, reviews
    finally:
        conn.close()


def validate_restaurant_data(
    category_id: int | None,
    name: str,
    address: str,
    phone: str,
    signature_menu: str,
    opening_hours: str,
    description: str,
) -> list[str]:
    """Validate restaurant form inputs and return a list of Korean error messages."""
    errors: list[str] = []

    if category_id is None:
        errors.append("카테고리를 선택해 주세요.")

    clean_name = name.strip()
    if not clean_name:
        errors.append("상호명은 필수 입력 항목입니다.")
    elif len(clean_name) > 100:
        errors.append("상호명은 100자 이내로 입력해 주세요.")

    clean_address = address.strip()
    if not clean_address:
        errors.append("주소는 필수 입력 항목입니다.")
    elif len(clean_address) < 5:
        errors.append("주소를 너무 짧게 입력했습니다. 도로명 또는 지번 주소를 정확히 입력해 주세요.")
    elif len(clean_address) > 255:
        errors.append("주소는 255자 이내로 입력해 주세요.")

    clean_phone = phone.strip()
    if clean_phone:
        digits_only = re.sub(r"\D", "", clean_phone)
        if not PHONE_PATTERN.match(clean_phone) or len(digits_only) < 8:
            errors.append(
                "전화번호 형식이 올바르지 않습니다. (예: 064-742-1024, 숫자와 하이픈만 8자리 이상 입력)"
            )
        elif len(clean_phone) > 20:
            errors.append("전화번호는 20자 이내로 입력해 주세요.")

    clean_menu = signature_menu.strip()
    if len(clean_menu) > 100:
        errors.append("대표 메뉴는 100자 이내로 입력해 주세요.")

    clean_hours = opening_hours.strip()
    if len(clean_hours) > 100:
        errors.append("영업 시간은 100자 이내로 입력해 주세요.")

    if len(description.strip()) > 2000:
        errors.append("상세 소개는 2000자 이내로 입력해 주세요.")

    return errors


def create_restaurant(
    category_id: int,
    name: str,
    address: str,
    phone: str = "",
    signature_menu: str = "",
    opening_hours: str = "",
    description: str = "",
) -> int:
    """Insert a new restaurant and return its generated ID."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO restaurants (
                    category_id, name, address, phone,
                    signature_menu, opening_hours, description
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    category_id,
                    name.strip(),
                    address.strip(),
                    phone.strip() or None,
                    signature_menu.strip() or None,
                    opening_hours.strip() or None,
                    description.strip() or None,
                ),
            )
            new_id = int(cur.lastrowid)
        conn.commit()
        return new_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_restaurant(
    restaurant_id: int,
    category_id: int,
    name: str,
    address: str,
    phone: str = "",
    signature_menu: str = "",
    opening_hours: str = "",
    description: str = "",
) -> int:
    """Update an existing restaurant and return affected row count."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            affected = cur.execute(
                """
                UPDATE restaurants
                SET
                    category_id = %s,
                    name = %s,
                    address = %s,
                    phone = %s,
                    signature_menu = %s,
                    opening_hours = %s,
                    description = %s
                WHERE id = %s
                """,
                (
                    category_id,
                    name.strip(),
                    address.strip(),
                    phone.strip() or None,
                    signature_menu.strip() or None,
                    opening_hours.strip() or None,
                    description.strip() or None,
                    restaurant_id,
                ),
            )
        conn.commit()
        return int(affected)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def delete_restaurant(restaurant_id: int) -> int:
    """Delete a restaurant (connected reviews cascade automatically)."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            affected = cur.execute(
                "DELETE FROM restaurants WHERE id = %s",
                (restaurant_id,),
            )
        conn.commit()
        return int(affected)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
