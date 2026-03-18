import asyncio, json, websockets, uuid
from datetime import datetime

connected_users = {}   # ws -> {id, name}


def online_list():
    return [{"id": v["id"], "name": v["name"]} for v in connected_users.values()]


async def push_user_list():
    if not connected_users:
        return
    msg = json.dumps({"type": "user_list", "users": online_list()})
    await asyncio.gather(*[ws.send(msg) for ws in connected_users],
                         return_exceptions=True)


async def handler(websocket):
    uid = str(uuid.uuid4())[:8]
    try:
        async for raw in websocket:
            # files can be large — raw is already a str (JSON)
            data = json.loads(raw)
            t    = data.get("type")
            ts   = datetime.now().strftime("%H:%M")

            # ── register ──────────────────────────────────────────────
            if t == "register":
                name = data.get("name", "").strip() or f"User-{uid}"
                connected_users[websocket] = {"id": uid, "name": name}
                await websocket.send(json.dumps(
                    {"type": "registered", "id": uid, "name": name}))
                await push_user_list()

            # ── group created notification ────────────────────────────
            elif t == "group_created":
                info       = connected_users.get(websocket, {})
                sender_id  = info.get("id", uid)
                sender_nm  = info.get("name", "?")
                recipients = data.get("to", [])
                group_name = data.get("group_name", "Group")

                payload = json.dumps({
                    "type":       "group_created",
                    "from_id":    sender_id,
                    "from":       sender_nm,
                    "to":         recipients,
                    "group_name": group_name,
                    "time":       ts,
                })
                # deliver to all members (NOT the creator — they already see it)
                targets = [ws for ws, v in connected_users.items()
                           if v["id"] in recipients]
                for ws in targets:
                    try:
                        await ws.send(payload)
                    except Exception:
                        pass

            # ── group left notification ──────────────────────────────
            elif t == "group_left":
                info       = connected_users.get(websocket, {})
                sender_id  = info.get("id", uid)
                sender_nm  = info.get("name", "?")
                recipients = data.get("remaining", [])   # members still in group
                group_name = data.get("group_name", "Group")

                payload = json.dumps({
                    "type":       "group_left",
                    "from_id":    sender_id,
                    "from":       sender_nm,
                    "remaining":  recipients,
                    "group_name": group_name,
                    "time":       ts,
                })
                targets = [ws for ws, v in connected_users.items()
                           if v["id"] in recipients]
                for ws in targets:
                    try:
                        await ws.send(payload)
                    except Exception:
                        pass

            # ── private / group (text or file) ────────────────────────
            elif t == "private":
                info       = connected_users.get(websocket, {})
                sender_id  = info.get("id", uid)
                sender_nm  = info.get("name", "?")
                recipients = data.get("to", [])
                group_name = data.get("group_name", "")   # empty for DM

                payload = {
                    "type":       "private",
                    "from_id":    sender_id,
                    "from":       sender_nm,
                    "to":         recipients,
                    "group_name": group_name,
                    "time":       ts,
                }

                # text or file
                if data.get("file_data"):
                    payload["file_data"]     = data["file_data"]
                    payload["file_name"]     = data.get("file_name", "file")
                    payload["file_mimetype"] = data.get("file_mimetype", "")
                    payload["msg_kind"]      = "file"
                else:
                    payload["text"]     = data.get("text", "")
                    payload["msg_kind"] = "text"

                raw_out = json.dumps(payload)
                targets = [ws for ws, v in connected_users.items()
                           if v["id"] in recipients]
                for ws in set(targets + [websocket]):
                    try:
                        await ws.send(raw_out)
                    except Exception:
                        pass

            # ── broadcast (text or file) ──────────────────────────────
            elif t == "broadcast":
                info      = connected_users.get(websocket, {})
                sender_nm = info.get("name", "?")

                payload = {
                    "type":  "broadcast",
                    "from":  sender_nm,
                    "time":  ts,
                }
                if data.get("file_data"):
                    payload["file_data"]     = data["file_data"]
                    payload["file_name"]     = data.get("file_name", "file")
                    payload["file_mimetype"] = data.get("file_mimetype", "")
                    payload["msg_kind"]      = "file"
                else:
                    payload["text"]     = data.get("text", "")
                    payload["msg_kind"] = "text"

                raw_out = json.dumps(payload)
                await asyncio.gather(
                    *[ws.send(raw_out) for ws in connected_users],
                    return_exceptions=True)

    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        connected_users.pop(websocket, None)
        await push_user_list()


async def main():
    print("Server running on ws://localhost:8765")
    async with websockets.serve(handler, "localhost", 8765,
                                max_size=50 * 1024 * 1024):   # 50 MB limit
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())