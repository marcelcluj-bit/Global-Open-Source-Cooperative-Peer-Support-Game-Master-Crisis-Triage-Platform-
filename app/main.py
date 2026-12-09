from pathlib import Path
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.database import get_connection, init_db
from app.triage_engine import evaluate_post_and_history

app = FastAPI(
    title="AEGIS: All-for-One Cooperative Peer-Support & GM Triage Platform",
    version="1.0.0",
)

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@app.on_event("startup")
def startup_event() -> None:
    init_db()


def get_or_create_user(conn, username: str, role: str = "MEMBER"):
    clean_name = username.strip() or "Anonymous_Traveler"
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE username = ?", (clean_name,))
    user = cursor.fetchone()
    if not user:
        cursor.execute(
            "INSERT INTO users (username, role) VALUES (?, ?)", (clean_name, role)
        )
        conn.commit()
        cursor.execute("SELECT * FROM users WHERE username = ?", (clean_name,))
        user = cursor.fetchone()
    return user


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT q.*, u.username, u.role
        FROM quests q
        JOIN users u ON q.user_id = u.id
        ORDER BY q.created_at DESC
    """)
    quests = [dict(row) for row in cursor.fetchall()]

    for quest in quests:
        cursor.execute(
            """
            SELECT r.*, u.username, u.role
            FROM quest_replies r
            JOIN users u ON r.user_id = u.id
            WHERE r.quest_id = ?
            ORDER BY r.created_at ASC
            """,
            (quest["id"],),
        )
        quest["replies"] = [dict(r) for r in cursor.fetchall()]

    cursor.execute("""
        SELECT gr.*, m.username AS member_name, gm.username AS gm_name
        FROM gm_private_rooms gr
        JOIN users m ON gr.member_id = m.id
        JOIN users gm ON gr.gm_id = gm.id
        ORDER BY gr.created_at DESC
    """)
    rooms = [dict(r) for r in cursor.fetchall()]

    for room in rooms:
        cursor.execute(
            """
            SELECT msg.*, u.username, u.role
            FROM gm_room_messages msg
            JOIN users u ON msg.sender_id = u.id
            WHERE msg.room_id = ?
            ORDER BY msg.created_at ASC
            """,
            (room["id"],),
        )
        room["messages"] = [dict(m) for m in cursor.fetchall()]

    cursor.execute(
        "SELECT username, role, karma_points FROM users ORDER BY karma_points DESC LIMIT 10"
    )
    leaderboard = [dict(u) for u in cursor.fetchall()]

    conn.close()
    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "quests": quests,
            "rooms": rooms,
            "leaderboard": leaderboard,
        },
    )


@app.post("/quests/create")
def create_quest(
    username: str = Form(...),
    title: str = Form(...),
    category: str = Form(...),
    content: str = Form(...),
):
    conn = get_connection()
    user = get_or_create_user(conn, username, "MEMBER")
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM quests WHERE user_id = ?", (user["id"],))
    post_count = cursor.fetchone()[0]

    assessment = evaluate_post_and_history(
        text=f"{title} {content}",
        prior_cumulative_score=user["cumulative_risk_score"],
        recent_post_count=post_count,
    )

    status = "ESCALATED_GM" if assessment.escalate_to_gm else "OPEN"

    cursor.execute(
        """
        INSERT INTO quests (user_id, title, content, category, risk_level, risk_score, status)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user["id"],
            title.strip(),
            content.strip(),
            category.strip(),
            assessment.risk_level,
            assessment.longitudinal_score,
            status,
        ),
    )
    quest_id = cursor.lastrowid

    cursor.execute(
        "UPDATE users SET cumulative_risk_score = ? WHERE id = ?",
        (assessment.longitudinal_score, user["id"]),
    )

    # Automatic Game Master Private Room creation on HIGH or CRITICAL risk
    if assessment.escalate_to_gm:
        cursor.execute(
            "SELECT id FROM users WHERE role = 'GAMEMASTER' ORDER BY id ASC LIMIT 1"
        )
        gm = cursor.fetchone()
        if gm:
            reason = f"Automated Longitudinal Triage [{assessment.risk_level}]: {', '.join(assessment.flags) or 'Cumulative pattern threshold exceeded'}"
            cursor.execute(
                """
                INSERT INTO gm_private_rooms (quest_id, member_id, gm_id, trigger_reason, status)
                VALUES (?, ?, ?, ?, 'ACTIVE')
                """,
                (quest_id, user["id"], gm["id"], reason),
            )
            room_id = cursor.lastrowid
            cursor.execute(
                """
                INSERT INTO gm_room_messages (room_id, sender_id, message)
                VALUES (?, ?, ?)
                """,
                (
                    room_id,
                    gm["id"],
                    "Hello. I am a verified Game Master specialist on AEGIS. Your recent post showed heavy emotional strain. This private room is a confidential space where we can talk safely and connect you with real human support. If you are in immediate danger, please contact your local emergency hotline right away.",
                ),
            )

    conn.commit()
    conn.close()
    return RedirectResponse(url="/", status_code=303)


@app.post("/quests/{quest_id}/reply")
def reply_quest(
    quest_id: int,
    username: str = Form(...),
    role: str = Form("MEMBER"),
    content: str = Form(...),
):
    conn = get_connection()
    user = get_or_create_user(conn, username, role)
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM quests WHERE id = ?", (quest_id,))
    if not cursor.fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail="Quest not found")

    cursor.execute(
        """
        INSERT INTO quest_replies (quest_id, user_id, content)
        VALUES (?, ?, ?)
        """,
        (quest_id, user["id"], content.strip()),
    )

    # Reward constructive peer contribution with cooperative Karma points
    cursor.execute(
        "UPDATE users SET karma_points = karma_points + 10 WHERE id = ?",
        (user["id"],),
    )

    conn.commit()
    conn.close()
    return RedirectResponse(url="/", status_code=303)


@app.post("/gm-rooms/summon")
def summon_gm_room(
    username: str = Form(...),
    quest_id: int = Form(0),
    reason: str = Form("Direct user request for private specialist guidance"),
):
    conn = get_connection()
    user = get_or_create_user(conn, username, "MEMBER")
    cursor = conn.cursor()

    cursor.execute(
        "SELECT id FROM users WHERE role = 'GAMEMASTER' ORDER BY id ASC LIMIT 1"
    )
    gm = cursor.fetchone()
    if not gm:
        conn.close()
        raise HTTPException(status_code=500, detail="No Game Master available")

    q_id = quest_id if quest_id > 0 else None
    cursor.execute(
        """
        INSERT INTO gm_private_rooms (quest_id, member_id, gm_id, trigger_reason, status)
        VALUES (?, ?, ?, ?, 'ACTIVE')
        """,
        (q_id, user["id"], gm["id"], reason.strip()),
    )
    room_id = cursor.lastrowid
    cursor.execute(
        """
        INSERT INTO gm_room_messages (room_id, sender_id, message)
        VALUES (?, ?, ?)
        """,
        (
            room_id,
            gm["id"],
            "Private Game Master session opened. Share whatever is weighing on you—we will work through practical next steps together.",
        ),
    )

    conn.commit()
    conn.close()
    return RedirectResponse(url="/", status_code=303)


@app.post("/gm-rooms/{room_id}/message")
def post_gm_message(
    room_id: int,
    username: str = Form(...),
    role: str = Form("MEMBER"),
    message: str = Form(...),
):
    conn = get_connection()
    user = get_or_create_user(conn, username, role)
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM gm_private_rooms WHERE id = ?", (room_id,))
    if not cursor.fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail="Private room not found")

    cursor.execute(
        """
        INSERT INTO gm_room_messages (room_id, sender_id, message)
        VALUES (?, ?, ?)
        """,
        (room_id, user["id"], message.strip()),
    )

    conn.commit()
    conn.close()
    return RedirectResponse(url="/", status_code=303)
