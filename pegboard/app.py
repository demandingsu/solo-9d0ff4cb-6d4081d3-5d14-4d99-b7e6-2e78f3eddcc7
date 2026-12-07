"""洞洞板工具换挂演示。

规则模型（单位均为格）：
- 工具为矩形，(x, y) 是左上角孔位，w/h 为宽高，lift 为脱钩需向上抬的格数。
- 换挂一件工具分两段校验（其余工具保持不动，每次只抬一件）：
  1) 脱钩：从原位向上抬 lift 格，扫掠矩形 (x, y-lift, w, h+lift) 不得碰到其他工具；
  2) 落入：在新位上方 lift 格处放下，扫掠矩形 (nx, ny-lift, w, h+lift) 不得碰到其他工具。
- 新挂位必须在板内且与其他工具互不重叠。
- 确认时服务端按 SQLite 里的最新挂位重新校验，冲突则拒绝并保持原挂位。
"""
import os
import sqlite3

from flask import Flask, g, jsonify, render_template, request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE_DIR, "pegboard.db"))

app = Flask(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS board (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    width INTEGER NOT NULL,
    height INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS tools (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    w INTEGER NOT NULL,
    h INTEGER NOT NULL,
    x INTEGER NOT NULL,
    y INTEGER NOT NULL,
    lift INTEGER NOT NULL DEFAULT 1
);
"""

SEED_BOARD = (16, 10)
# (name, w, h, x, y, lift)；套筒上方 2 格内有角尺，演示"抬起被挡"
SEED_TOOLS = [
    ("扳手", 2, 3, 1, 1, 1),
    ("锤子", 3, 2, 4, 1, 1),
    ("角尺", 2, 2, 7, 1, 1),
    ("套筒", 2, 2, 7, 4, 2),
    ("卷尺", 2, 2, 4, 6, 1),
    ("螺丝刀组", 2, 4, 10, 0, 2),
    ("钳子", 2, 2, 13, 6, 1),
]


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA)
    if db.execute("SELECT COUNT(*) FROM board").fetchone()[0] == 0:
        db.execute("INSERT INTO board (id, width, height) VALUES (1, ?, ?)", SEED_BOARD)
    if db.execute("SELECT COUNT(*) FROM tools").fetchone()[0] == 0:
        db.executemany(
            "INSERT INTO tools (name, w, h, x, y, lift) VALUES (?,?,?,?,?,?)", SEED_TOOLS
        )
    db.commit()
    db.close()


def overlaps(ax, ay, aw, ah, bx, by, bw, bh):
    """矩形 [x, x+w) x [y, y+h) 是否相交（相邻不算重叠）。"""
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def check_move(board, others, tool, nx, ny):
    """按最新挂位校验把 tool 移到 (nx, ny)。可行返回 None，否则返回原因。"""
    bw, bh = board["width"], board["height"]
    w, h, lift = tool["w"], tool["h"], tool["lift"]
    if nx < 0 or ny < 0 or nx + w > bw or ny + h > bh:
        return f"新挂位 ({nx},{ny}) 超出挂板范围（板 {bw}x{bh}，工具 {w}x{h}）"
    for o in others:
        if overlaps(nx, ny, w, h, o["x"], o["y"], o["w"], o["h"]):
            return f"新挂位与「{o['name']}」重叠"
    # 脱钩：从原位向上抬 lift 格，扫掠区域不得碰到其余工具
    ox, oy = tool["x"], tool["y"]
    for o in others:
        if overlaps(ox, oy - lift, w, h + lift, o["x"], o["y"], o["w"], o["h"]):
            return f"从原位向上抬 {lift} 格脱钩会碰到「{o['name']}」"
    # 落入：从新位上方 lift 格放下，扫掠区域不得碰到其余工具
    for o in others:
        if overlaps(nx, ny - lift, w, h + lift, o["x"], o["y"], o["w"], o["h"]):
            return f"抬 {lift} 格落入新挂位时会碰到「{o['name']}」"
    return None


def get_board(db):
    return dict(db.execute("SELECT * FROM board WHERE id = 1").fetchone())


def get_tools(db, exclude_id=None):
    if exclude_id is None:
        rows = db.execute("SELECT * FROM tools ORDER BY id").fetchall()
    else:
        rows = db.execute("SELECT * FROM tools WHERE id != ? ORDER BY id", (exclude_id,)).fetchall()
    return [dict(r) for r in rows]


def parse_int(data, key):
    """严格取整数：布尔、浮点、非数字字符串一律拒绝。"""
    v = data.get(key)
    if isinstance(v, bool):
        raise ValueError(key)
    if isinstance(v, int):
        return v
    if isinstance(v, str) and v.strip().lstrip("-").isdigit():
        return int(v.strip())
    raise ValueError(key)


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/state")
def state():
    db = get_db()
    return jsonify({"board": get_board(db), "tools": get_tools(db)})


@app.post("/api/board")
def set_board():
    data = request.get_json(force=True, silent=True) or {}
    try:
        width = parse_int(data, "width")
        height = parse_int(data, "height")
    except ValueError:
        return jsonify({"error": "宽高必须是整数"}), 400
    if width < 1 or height < 1:
        return jsonify({"error": "宽高至少为 1 格"}), 400
    db = get_db()
    outsiders = [
        t["name"] for t in get_tools(db) if t["x"] + t["w"] > width or t["y"] + t["h"] > height
    ]
    if outsiders:
        return jsonify({"error": f"缩小后以下工具超出挂板：{'、'.join(outsiders)}"}), 409
    db.execute("UPDATE board SET width = ?, height = ? WHERE id = 1", (width, height))
    db.commit()
    return jsonify({"ok": True, "board": get_board(db)})


@app.post("/api/tools")
def add_tool():
    data = request.get_json(force=True, silent=True) or {}
    name = str(data.get("name", "")).strip()
    if not name:
        return jsonify({"error": "名称不能为空"}), 400
    try:
        w = parse_int(data, "w")
        h = parse_int(data, "h")
        x = parse_int(data, "x")
        y = parse_int(data, "y")
        lift = parse_int(data, "lift")
    except ValueError:
        return jsonify({"error": "尺寸、孔位、抬高格数必须是整数"}), 400
    if w < 1 or h < 1:
        return jsonify({"error": "宽高至少为 1 格"}), 400
    if lift < 0:
        return jsonify({"error": "脱钩抬高格数不能为负"}), 400
    db = get_db()
    board = get_board(db)
    if x < 0 or y < 0 or x + w > board["width"] or y + h > board["height"]:
        return jsonify({"error": f"位置 ({x},{y}) 超出挂板范围"}), 409
    for o in get_tools(db):
        if overlaps(x, y, w, h, o["x"], o["y"], o["w"], o["h"]):
            return jsonify({"error": f"与已挂工具「{o['name']}」重叠"}), 409
    cur = db.execute(
        "INSERT INTO tools (name, w, h, x, y, lift) VALUES (?,?,?,?,?,?)",
        (name, w, h, x, y, lift),
    )
    db.commit()
    tool = dict(db.execute("SELECT * FROM tools WHERE id = ?", (cur.lastrowid,)).fetchone())
    return jsonify({"ok": True, "tool": tool}), 201


@app.post("/api/tools/<int:tid>/delete")
def delete_tool(tid):
    db = get_db()
    cur = db.execute("DELETE FROM tools WHERE id = ?", (tid,))
    db.commit()
    if cur.rowcount == 0:
        return jsonify({"error": "工具不存在"}), 404
    return jsonify({"ok": True})


@app.get("/api/tools/<int:tid>/candidates")
def candidates(tid):
    """列出该工具当前所有可换挂的左上角孔位（按最新挂位计算）。"""
    db = get_db()
    row = db.execute("SELECT * FROM tools WHERE id = ?", (tid,)).fetchone()
    if row is None:
        return jsonify({"error": "工具不存在"}), 404
    tool = dict(row)
    board = get_board(db)
    others = get_tools(db, exclude_id=tid)
    spots = []
    for ny in range(0, board["height"] - tool["h"] + 1):
        for nx in range(0, board["width"] - tool["w"] + 1):
            if check_move(board, others, tool, nx, ny) is None:
                spots.append({"x": nx, "y": ny})
    return jsonify(
        {
            "tool": tool,
            "candidates": spots,
            "current": {"x": tool["x"], "y": tool["y"]},
        }
    )


@app.post("/api/tools/<int:tid>/move")
def move_tool(tid):
    """确认换挂：按数据库里的最新挂位重查，冲突则拒绝且原挂位照旧。"""
    data = request.get_json(force=True, silent=True) or {}
    try:
        nx = parse_int(data, "x")
        ny = parse_int(data, "y")
    except ValueError:
        return jsonify({"error": "缺少目标孔位 x/y 或不是整数"}), 400
    db = get_db()
    row = db.execute("SELECT * FROM tools WHERE id = ?", (tid,)).fetchone()
    if row is None:
        return jsonify({"error": "工具不存在"}), 404
    tool = dict(row)
    board = get_board(db)
    others = get_tools(db, exclude_id=tid)
    reason = check_move(board, others, tool, nx, ny)
    if reason is not None:
        return jsonify({"error": reason, "tool": tool}), 409
    db.execute("UPDATE tools SET x = ?, y = ? WHERE id = ?", (nx, ny, tid))
    db.commit()
    tool = dict(db.execute("SELECT * FROM tools WHERE id = ?", (tid,)).fetchone())
    return jsonify({"ok": True, "tool": tool})


@app.post("/api/reset")
def reset():
    db = get_db()
    db.execute("DELETE FROM tools")
    db.execute("UPDATE board SET width = ?, height = ? WHERE id = 1", SEED_BOARD)
    db.executemany(
        "INSERT INTO tools (name, w, h, x, y, lift) VALUES (?,?,?,?,?,?)", SEED_TOOLS
    )
    db.commit()
    return jsonify({"board": get_board(db), "tools": get_tools(db)})


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
