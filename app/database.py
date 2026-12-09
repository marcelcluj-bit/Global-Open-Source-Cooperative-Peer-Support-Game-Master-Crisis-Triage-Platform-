import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "aegis_platform.db"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            role TEXT NOT NULL DEFAULT 'MEMBER', -- MEMBER, MENTOR, GAMEMASTER
            karma_points INTEGER NOT NULL DEFAULT 0,
            cumulative_risk_score REAL NOT NULL DEFAULT 0.0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS quests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            category TEXT NOT NULL,
            risk_level TEXT NOT NULL DEFAULT 'LOW', -- LOW, MODERATE, HIGH, CRITICAL
            risk_score REAL NOT NULL DEFAULT 0.0,
            status TEXT NOT NULL DEFAULT 'OPEN', -- OPEN, RESOLVED, ESCALATED_GM
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS quest_replies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            quest_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            is_helpful BOOLEAN NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (quest_id) REFERENCES quests(id),
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS gm_private_rooms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            quest_id INTEGER,
            member_id INTEGER NOT NULL,
            gm_id INTEGER NOT NULL,
            trigger_reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'ACTIVE', -- ACTIVE, CLOSED, EMERGENCY_REFERRED
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (quest_id) REFERENCES quests(id),
            FOREIGN KEY (member_id) REFERENCES users(id),
            FOREIGN KEY (gm_id) REFERENCES users(id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS gm_room_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_id INTEGER NOT NULL,
            sender_id INTEGER NOT NULL,
            message TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (room_id) REFERENCES gm_private_rooms(id),
            FOREIGN KEY (sender_id) REFERENCES users(id)
        )
    """)

    # Seed default Game Master and initial demonstration data if empty
    cursor.execute("SELECT COUNT(*) FROM users")
    if cursor.fetchone()[0] == 0:
        cursor.execute(
            "INSERT INTO users (username, role, karma_points) VALUES (?, ?, ?)",
            ("Dr_Elena_GM", "GAMEMASTER", 500),
        )
        cursor.execute(
            "INSERT INTO users (username, role, karma_points) VALUES (?, ?, ?)",
            ("Alex_Explorer", "MEMBER", 25),
        )
        cursor.execute(
            """
            INSERT INTO quests (user_id, title, content, category, risk_level, risk_score, status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                2,
                "Overwhelmed by constant workplace injustice and isolation",
                "I feel like every effort I make is ignored and anger keeps building up every evening. Looking for constructive ways to channel this frustration.",
                "Stress & Burnout",
                "LOW",
                1.5,
                "OPEN",
            ),
        )
        cursor.execute(
            """
            INSERT INTO quest_replies (quest_id, user_id, content, is_helpful)
            VALUES (?, ?, ?, ?)
            """,
            (
                1,
                1,
                "Welcome to the forum. Writing it down here instead of carrying it alone is a solid first step. Let's break down what you can control this week.",
                1,
            ),
        )

    conn.commit()
    conn.close()
