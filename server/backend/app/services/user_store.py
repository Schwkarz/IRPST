from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.models.schemas import ConversationDetail, ConversationMessage, ConversationSummary, RouteResponse, UserHistoryItem, UserProfile, UserPublic
from app.services.data_loader import load_profiles


class UserStore:
    def __init__(self) -> None:
        self._db_path = Path(settings.data_dir) / "planner_users.sqlite3"
        self._tokens: dict[str, str] = {}
        self._init_db()
        self._seed_demo_profiles()

    def register(self, username: str, password: str, display_name: str | None = None) -> tuple[str, UserPublic, UserProfile]:
        normalized = username.strip().lower()
        now = self._now()
        user_id = f"U_APP_{secrets.token_hex(6)}"
        salt, password_hash = self._hash_password(password)
        with self._connect() as conn:
            try:
                conn.execute(
                    "insert into users(user_id, username, display_name, salt, password_hash, created_at) values(?,?,?,?,?,?)",
                    (user_id, normalized, display_name or username.strip(), salt, password_hash, now),
                )
                conn.execute(
                    "insert into profiles(user_id, travel_pace, preferred_categories, preference_tags, aversion_tags, preferred_districts, budget_rmb, history_count, updated_at) values(?,?,?,?,?,?,?,?,?)",
                    (user_id, "适中", "[]", "[]", "[]", "[]", None, 0, now),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("用户名已存在") from exc
        token = self._issue_token(user_id)
        return token, self.get_user(user_id), self.get_profile(user_id)

    def login(self, username: str, password: str) -> tuple[str, UserPublic, UserProfile]:
        normalized = username.strip().lower()
        with self._connect() as conn:
            row = conn.execute("select * from users where username = ?", (normalized,)).fetchone()
        if row is None or not self._verify_password(password, row["salt"], row["password_hash"]):
            raise ValueError("用户名或密码错误")
        token = self._issue_token(row["user_id"])
        return token, self.get_user(row["user_id"]), self.get_profile(row["user_id"])

    def user_id_from_authorization(self, authorization: str | None) -> str | None:
        if not authorization:
            return None
        prefix = "Bearer "
        if not authorization.startswith(prefix):
            return None
        return self._tokens.get(authorization[len(prefix) :].strip())

    def get_user(self, user_id: str) -> UserPublic:
        with self._connect() as conn:
            row = conn.execute("select user_id, username, display_name, created_at from users where user_id = ?", (user_id,)).fetchone()
        if row is None:
            raise ValueError("用户不存在")
        return UserPublic(**dict(row))

    def get_profile(self, user_id: str) -> UserProfile:
        with self._connect() as conn:
            row = conn.execute("select * from profiles where user_id = ?", (user_id,)).fetchone()
        if row is None:
            raise ValueError("用户画像不存在")
        data = dict(row)
        for field in ("preferred_categories", "preference_tags", "aversion_tags", "preferred_districts"):
            data[field] = json.loads(data[field] or "[]")
        return UserProfile(**data)

    def list_history(self, user_id: str, limit: int = 20) -> list[UserHistoryItem]:
        with self._connect() as conn:
            rows = conn.execute(
                "select * from histories where user_id = ? order by created_at desc limit ?",
                (user_id, limit),
            ).fetchall()
        items: list[UserHistoryItem] = []
        for row in rows:
            data = dict(row)
            data["route_names"] = json.loads(data["route_names"])
            data["route_poi_ids"] = json.loads(data["route_poi_ids"])
            data["intent"] = json.loads(data["intent"])
            items.append(UserHistoryItem(**data))
        return items

    def create_conversation(self, user_id: str, title: str | None = None) -> ConversationSummary:
        now = self._now()
        conversation_id = f"C_{secrets.token_hex(8)}"
        clean_title = (title or "新的路线窗口").strip()[:36] or "新的路线窗口"
        with self._connect() as conn:
            conn.execute(
                "insert into conversations(conversation_id, user_id, title, last_summary, last_response, created_at, updated_at) values(?,?,?,?,?,?,?)",
                (conversation_id, user_id, clean_title, None, None, now, now),
            )
        return self.get_conversation(user_id, conversation_id)

    def ensure_conversation(self, user_id: str, conversation_id: str | None, title: str | None = None) -> ConversationSummary:
        if conversation_id:
            try:
                return self.get_conversation(user_id, conversation_id)
            except ValueError:
                pass
        return self.create_conversation(user_id, title)

    def list_conversations(self, user_id: str, limit: int = 30) -> list[ConversationSummary]:
        with self._connect() as conn:
            rows = conn.execute(
                "select conversation_id, user_id, title, last_summary, created_at, updated_at from conversations where user_id = ? order by updated_at desc limit ?",
                (user_id, limit),
            ).fetchall()
        return [ConversationSummary(**dict(row)) for row in rows]

    def delete_conversation(self, user_id: str, conversation_id: str) -> None:
        with self._connect() as conn:
            row = conn.execute(
                "select conversation_id from conversations where user_id = ? and conversation_id = ?",
                (user_id, conversation_id),
            ).fetchone()
            if row is None:
                raise ValueError("会话不存在")
            conn.execute("delete from conversation_messages where conversation_id = ?", (conversation_id,))
            conn.execute("delete from histories where user_id = ? and conversation_id = ?", (user_id, conversation_id))
            conn.execute("delete from conversations where user_id = ? and conversation_id = ?", (user_id, conversation_id))

    def get_conversation(self, user_id: str, conversation_id: str) -> ConversationSummary:
        with self._connect() as conn:
            row = conn.execute(
                "select conversation_id, user_id, title, last_summary, created_at, updated_at from conversations where user_id = ? and conversation_id = ?",
                (user_id, conversation_id),
            ).fetchone()
        if row is None:
            raise ValueError("会话不存在")
        return ConversationSummary(**dict(row))

    def get_conversation_detail(self, user_id: str, conversation_id: str) -> ConversationDetail:
        conversation = self.get_conversation(user_id, conversation_id)
        with self._connect() as conn:
            rows = conn.execute(
                "select message_id, conversation_id, role, content, created_at from conversation_messages where conversation_id = ? order by created_at asc",
                (conversation_id,),
            ).fetchall()
            response_row = conn.execute(
                "select last_response from conversations where conversation_id = ? and user_id = ?",
                (conversation_id, user_id),
            ).fetchone()
        messages = [ConversationMessage(**dict(row)) for row in rows]
        last_response = None
        if response_row and response_row["last_response"]:
            last_response = RouteResponse.model_validate(json.loads(response_row["last_response"]))
        return ConversationDetail(conversation=conversation, messages=messages, last_response=last_response)

    def conversation_memory(self, user_id: str, conversation_id: str | None) -> dict[str, Any]:
        if not conversation_id:
            return {}
        try:
            detail = self.get_conversation_detail(user_id, conversation_id)
        except ValueError:
            return {}
        prior_user_messages = [message.content for message in detail.messages if message.role == "user"]
        return {
            "prior_user_messages": prior_user_messages,
            "last_intent": detail.last_response.intent.model_dump() if detail.last_response else None,
            "last_summary": detail.last_response.summary if detail.last_response else None,
            "last_route_count": len(detail.last_response.route) if detail.last_response else None,
            "last_route_places": [
                f"{stop.district or ''}{stop.sub_area or ''}｜{stop.name}" for stop in detail.last_response.route
            ] if detail.last_response else None,
        }

    def record_plan(self, user_id: str, message: str, response: RouteResponse, conversation_id: str | None = None) -> None:
        now = self._now()
        history_id = f"H_{secrets.token_hex(8)}"
        conversation = self.ensure_conversation(user_id, conversation_id, message)
        response.conversation_id = conversation.conversation_id
        route_names = [stop.name for stop in response.route]
        route_poi_ids = [stop.poi_id for stop in response.route]
        profile = self.get_profile(user_id)
        categories = self._merge(profile.preferred_categories, response.intent.categories + [stop.category for stop in response.route])
        preferences = self._merge(profile.preference_tags, response.intent.preferences + [tag for stop in response.route for tag in stop.tags[:3]])
        aversions = self._merge(profile.aversion_tags, response.intent.aversions)
        districts = self._merge(profile.preferred_districts, [stop.district for stop in response.route if stop.district])
        budget = response.intent.budget_rmb if response.intent.budget_rmb is not None else profile.budget_rmb
        with self._connect() as conn:
            conn.execute(
                """
                insert into histories(history_id, user_id, conversation_id, message, summary, route_names, route_poi_ids, intent, total_time_min, total_cost_rmb, created_at)
                values(?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    history_id,
                    user_id,
                    conversation.conversation_id,
                    message,
                    response.summary,
                    json.dumps(route_names, ensure_ascii=False),
                    json.dumps(route_poi_ids, ensure_ascii=False),
                    response.intent.model_dump_json(),
                    response.total_time_min,
                    response.total_cost_rmb,
                    now,
                ),
            )
            conn.execute(
                "insert into conversation_messages(message_id, conversation_id, role, content, created_at) values(?,?,?,?,?)",
                (f"M_{secrets.token_hex(8)}", conversation.conversation_id, "user", message, now),
            )
            conn.execute(
                "insert into conversation_messages(message_id, conversation_id, role, content, created_at) values(?,?,?,?,?)",
                (f"M_{secrets.token_hex(8)}", conversation.conversation_id, "assistant", response.message, now),
            )
            conn.execute(
                """
                update conversations
                set title = case when title = '新的路线窗口' then ? else title end,
                    last_summary = ?, last_response = ?, updated_at = ?
                where conversation_id = ? and user_id = ?
                """,
                (
                    self._title_from_message(message),
                    response.summary,
                    response.model_dump_json(),
                    now,
                    conversation.conversation_id,
                    user_id,
                ),
            )
            conn.execute(
                """
                update profiles
                set travel_pace = ?, preferred_categories = ?, preference_tags = ?, aversion_tags = ?,
                    preferred_districts = ?, budget_rmb = ?, history_count = history_count + 1, updated_at = ?
                where user_id = ?
                """,
                (
                    response.intent.travel_pace or profile.travel_pace,
                    json.dumps(categories[:12], ensure_ascii=False),
                    json.dumps(preferences[:18], ensure_ascii=False),
                    json.dumps(aversions[:12], ensure_ascii=False),
                    json.dumps(districts[:12], ensure_ascii=False),
                    budget,
                    now,
                    user_id,
                ),
            )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                create table if not exists users(
                    user_id text primary key,
                    username text not null unique,
                    display_name text not null,
                    salt text not null,
                    password_hash text not null,
                    created_at text not null
                )
                """
            )
            conn.execute(
                """
                create table if not exists conversations(
                    conversation_id text primary key,
                    user_id text not null,
                    title text not null,
                    last_summary text,
                    last_response text,
                    created_at text not null,
                    updated_at text not null,
                    foreign key(user_id) references users(user_id)
                )
                """
            )
            conn.execute(
                """
                create table if not exists conversation_messages(
                    message_id text primary key,
                    conversation_id text not null,
                    role text not null,
                    content text not null,
                    created_at text not null,
                    foreign key(conversation_id) references conversations(conversation_id)
                )
                """
            )
            conn.execute(
                """
                create table if not exists profiles(
                    user_id text primary key,
                    travel_pace text not null,
                    preferred_categories text not null,
                    preference_tags text not null,
                    aversion_tags text not null,
                    preferred_districts text not null,
                    budget_rmb integer,
                    history_count integer not null default 0,
                    updated_at text,
                    foreign key(user_id) references users(user_id)
                )
                """
            )
            conn.execute(
                """
                create table if not exists histories(
                    history_id text primary key,
                    user_id text not null,
                    conversation_id text,
                    message text not null,
                    summary text not null,
                    route_names text not null,
                    route_poi_ids text not null,
                    intent text not null,
                    total_time_min integer not null,
                    total_cost_rmb integer not null,
                    created_at text not null,
                    foreign key(user_id) references users(user_id)
                )
                """
            )
            self._ensure_column(conn, "histories", "conversation_id", "text")

    def _seed_demo_profiles(self) -> None:
        now = self._now()
        with self._connect() as conn:
            count = conn.execute("select count(*) from users").fetchone()[0]
            if count:
                return
            for profile in load_profiles()[:8]:
                username = profile.get("username") or profile["user_id"].lower()
                salt, password_hash = self._hash_password("demo123456")
                conn.execute(
                    "insert into users(user_id, username, display_name, salt, password_hash, created_at) values(?,?,?,?,?,?)",
                    (profile["user_id"], username, profile.get("display_name") or username, salt, password_hash, now),
                )
                conn.execute(
                    "insert into profiles(user_id, travel_pace, preferred_categories, preference_tags, aversion_tags, preferred_districts, budget_rmb, history_count, updated_at) values(?,?,?,?,?,?,?,?,?)",
                    (
                        profile["user_id"],
                        profile.get("travel_pace", "适中"),
                        json.dumps(profile.get("preferred_categories", []), ensure_ascii=False),
                        json.dumps(profile.get("preference_tags", []), ensure_ascii=False),
                        json.dumps(profile.get("aversion_tags", []), ensure_ascii=False),
                        json.dumps(profile.get("preferred_districts", []), ensure_ascii=False),
                        profile.get("budget_rmb"),
                        0,
                        now,
                    ),
                )

    def _issue_token(self, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        self._tokens[token] = user_id
        return token

    def _hash_password(self, password: str) -> tuple[str, str]:
        salt = secrets.token_hex(16)
        password_hash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
        return salt, password_hash

    def _verify_password(self, password: str, salt: str, expected_hash: str) -> bool:
        actual_hash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
        return secrets.compare_digest(actual_hash, expected_hash)

    def _merge(self, old: list[str], new: list[str | None]) -> list[str]:
        result: list[str] = []
        for value in [*new, *old]:
            if value and value not in result:
                result.append(value)
        return result

    def _ensure_column(self, conn: sqlite3.Connection, table: str, column: str, column_type: str) -> None:
        columns = {row["name"] for row in conn.execute(f"pragma table_info({table})").fetchall()}
        if column not in columns:
            conn.execute(f"alter table {table} add column {column} {column_type}")

    def _title_from_message(self, message: str) -> str:
        cleaned = " ".join(message.strip().split())
        return cleaned[:24] or "路线窗口"

    def _now(self) -> str:
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


user_store = UserStore()
