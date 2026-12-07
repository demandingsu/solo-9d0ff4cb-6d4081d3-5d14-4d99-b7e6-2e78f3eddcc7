#!/usr/bin/env python3
"""洞洞板换挂 API 冒烟测试。

覆盖：候选孔位、重叠、脱钩抬起被挡、落入被挡、越界、成功换挂、
旧页确认（确认时按最新挂位重查）、新增/删除工具、缩放挂板。

用法: python3 scripts/smoke_test.py [base_url]   默认 http://127.0.0.1:5000
"""
import json
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5000"
failures = []


def req(method, path, body=None):
    data = headers = None
    if body is not None:
        data = json.dumps(body).encode()
        headers = {"Content-Type": "application/json"}
    r = urllib.request.Request(BASE + path, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(r) as resp:
            raw = resp.read().decode()
            try:
                return resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return resp.status, {"_raw": raw}
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def check(name, cond, detail=""):
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + ("" if cond else f" — {detail}"))
    if not cond:
        failures.append(name)


def tool(state, name):
    return next(t for t in state["tools"] if t["name"] == name)


# 0. 重置为示例数据
s, _ = req("POST", "/api/reset")
check("重置示例数据", s == 200)
s, state = req("GET", "/api/state")
check("挂板为 16x10", state["board"]["width"] == 16 and state["board"]["height"] == 10, str(state["board"]))
check("示例工具 7 件", len(state["tools"]) == 7, str(len(state["tools"])))

taotong = tool(state, "套筒")    # (7,4) 2x2 抬2，正上方 2 格内有角尺 → 脱钩被挡
juanchi = tool(state, "卷尺")    # (4,6) 2x2 抬1
qianzi = tool(state, "钳子")     # (13,6) 2x2 抬1
luosi = tool(state, "螺丝刀组")  # (10,0) 2x4 抬2

# 1. 改挂被别件工具挡住：套筒脱钩抬起会碰角尺 → 候选为空、确认被拒
s, d = req("GET", f"/api/tools/{taotong['id']}/candidates")
check("套筒可换挂孔位为空（抬起被角尺挡）", s == 200 and d["candidates"] == [], str(d))
s, d = req("POST", f"/api/tools/{taotong['id']}/move", {"x": 1, "y": 6})
check("套筒确认被拒（脱钩抬起碰角尺）", s == 409 and "脱钩" in d.get("error", "") and "角尺" in d["error"], str(d))

# 2. 卷尺 → (5,1)：与锤子重叠
s, d = req("POST", f"/api/tools/{juanchi['id']}/move", {"x": 5, "y": 1})
check("卷尺确认被拒（与锤子重叠）", s == 409 and "重叠" in d.get("error", "") and "锤子" in d["error"], str(d))

# 3. 卷尺 → (4,3)：目标位空闲但落入路径碰锤子
s, d = req("POST", f"/api/tools/{juanchi['id']}/move", {"x": 4, "y": 3})
check("卷尺确认被拒（落入碰锤子）", s == 409 and "落入" in d.get("error", "") and "锤子" in d["error"], str(d))

# 4. 卷尺 → (9,9)：超出挂板
s, d = req("POST", f"/api/tools/{juanchi['id']}/move", {"x": 9, "y": 9})
check("卷尺确认被拒（超出挂板）", s == 409 and "超出" in d.get("error", ""), str(d))

# 5. 卷尺 → (4,4)：合法，成功
s, d = req("POST", f"/api/tools/{juanchi['id']}/move", {"x": 4, "y": 4})
check("卷尺换挂成功 → (4,4)", s == 200 and d["tool"]["x"] == 4 and d["tool"]["y"] == 4, str(d))
s, d = req("GET", f"/api/tools/{juanchi['id']}/candidates")
check("卷尺候选含当前位 (4,4)", any(c["x"] == 4 and c["y"] == 4 for c in d["candidates"]), str(d))

# 6. 旧页确认：钳子旧候选 (13,3)；螺丝刀组先挂到 (13,1) 占住 → 钳子确认应 409 且原位不变
s, d = req("GET", f"/api/tools/{qianzi['id']}/candidates")
check("钳子旧页候选含 (13,3)", any(c["x"] == 13 and c["y"] == 3 for c in d["candidates"]), str(d))
s, d = req("POST", f"/api/tools/{luosi['id']}/move", {"x": 13, "y": 1})
check("螺丝刀组换挂成功 → (13,1)", s == 200, str(d))
s, d = req("POST", f"/api/tools/{qianzi['id']}/move", {"x": 13, "y": 3})
check("旧页确认被拒（与螺丝刀组重叠）", s == 409 and "重叠" in d.get("error", "") and "螺丝刀组" in d["error"], str(d))
s, state = req("GET", "/api/state")
q = tool(state, "钳子")
check("钳子原挂位照旧 (13,6)", q["x"] == 13 and q["y"] == 6, str(q))

# 7. 新增工具校验：重叠 / 越界 / 成功 / 删除
s, d = req("POST", "/api/tools", {"name": "电钻", "w": 2, "h": 2, "x": 13, "y": 6, "lift": 1})
check("新增与钳子重叠被拒", s == 409 and "重叠" in d.get("error", ""), str(d))
s, d = req("POST", "/api/tools", {"name": "电钻", "w": 2, "h": 2, "x": 15, "y": 0, "lift": 1})
check("新增越界被拒", s == 409 and "超出" in d.get("error", ""), str(d))
s, d = req("POST", "/api/tools", {"name": "电钻", "w": 2, "h": 2, "x": 0, "y": 8, "lift": 1})
check("新增电钻成功 (0,8)", s == 201 and d["tool"]["x"] == 0, str(d))
new_id = d.get("tool", {}).get("id")
s, d = req("POST", f"/api/tools/{new_id}/delete")
check("删除电钻", s == 200, str(d))

# 8. 缩放挂板：缩小被现有工具挡住，放大成功
s, d = req("POST", "/api/board", {"width": 8, "height": 10})
check("缩小挂板被拒（工具在板外）", s == 409 and "超出" in d.get("error", ""), str(d))
s, d = req("POST", "/api/board", {"width": 20, "height": 12})
check("扩大挂板成功 20x12", s == 200 and d["board"]["width"] == 20, str(d))

# 9. 页面可访问
s, _ = req("GET", "/")
check("首页返回 200", s == 200)

print()
if failures:
    print(f"{len(failures)} 项失败: {failures}")
    sys.exit(1)
print("全部通过")
