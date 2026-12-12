"""Regenerate the three-page team report from the recorded measurements."""

import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Table, TableStyle


ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "docs/CSEN503-Team-Report.pdf"
INK = colors.HexColor("#192536")
ACCENT = colors.HexColor("#115A61")
RULE = colors.HexColor("#C4CFD8")
TINT = colors.HexColor("#F0F5F6")
BODY = ParagraphStyle("Body", fontName="Helvetica", fontSize=11, leading=12.5, textColor=INK, spaceAfter=5)
BULLET = ParagraphStyle("Bullet", parent=BODY, leftIndent=13, bulletIndent=0, bulletFontSize=11)
HEADING = ParagraphStyle("Heading", parent=BODY, fontName="Helvetica-Bold", fontSize=12,
                         leading=13.5, textColor=ACCENT, spaceBefore=7, keepWithNext=True)
TITLE = ParagraphStyle("Title", parent=HEADING, textColor=INK, spaceBefore=0)
CELL = ParagraphStyle("Cell", parent=BODY, spaceAfter=0)
LABEL = ParagraphStyle("Label", parent=CELL, fontName="Helvetica-Bold")
CODE = ParagraphStyle("Code", parent=BODY, fontName="Courier", leftIndent=13)


def section(title, bullets):
    return [Paragraph(title, HEADING), *(Paragraph(line, BULLET, bulletText="•") for line in bullets)]


def table(headers, rows, widths):
    cells = [[Paragraph(value, LABEL) for value in headers]]
    cells.extend([Paragraph(str(value), CELL) for value in row] for row in rows)
    result = Table(cells, colWidths=widths, hAlign="LEFT", spaceAfter=5)
    result.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), TINT),
        ("LINEBELOW", (0, 0), (-1, -1), .4, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return result


def recorded_rows(filename):
    source = (ROOT / filename).read_text(encoding="utf-8")
    return [line.strip("|").split("|") for line in source.splitlines() if line.startswith("|")]


def frame(canvas, doc):
    width, height = A4
    canvas.setStrokeColor(RULE)
    canvas.line(48, height - 43, width - 48, height - 43)
    canvas.line(48, 43, width - 48, 43)
    canvas.setFillColor(INK)
    canvas.setFont("Helvetica", 11)
    canvas.drawString(48, height - 33, "CSEN 503  |  Winter 2026")
    canvas.drawRightString(width - 48, height - 33, "Design and evaluation")
    canvas.drawString(48, 28, "Real-time messaging")
    canvas.drawRightString(width - 48, 28, f"Page {doc.page}/3")


def system_page(websocket_mean, http_mean):
    return [
        Paragraph("Real-Time Client-Server Messaging System", TITLE),
        Paragraph("Team: Mohamed, Bassem, Hassan, and Mamdouh", BODY),
        Paragraph("Repository: <link href='https://github.com/hassanooii/csen503-messaging-system'>"
                  "hassanooii/csen503-messaging-system</link>", BODY),
        *section("Network and link layer", [
            "<b>Local topology.</b> One laptop runs FastAPI and Uvicorn. Phones join the same Wi-Fi or hotspot. "
            "For phones, bind to 0.0.0.0 on TCP port 8000 and open the laptop's HTTPS address. "
            "The certificate comes from a local mkcert CA and covers that address. In the tested demo flow, tap Proceed once on the browser's certificate warning. No phone setting is changed.",
            "<b>Interface.</b> The browser provides account access, separate conversation logs, a connection "
            "indicator, and a protocol switch. Received text is displayed as text.",
        ]),
        *section("Transport and delivery", [
            "Both protocols use TCP. The server handles connections asynchronously and runs SQLite operations "
            "in worker threads. WebSocket heartbeat detects a disconnected device. HTTP registrations expire "
            "after 10 seconds without polling.",
            "SQLite stores the message before sender confirmation. Matching retries reuse the existing ID. "
            "Conflicting reuse is rejected. Active devices receive new messages. On reconnect the server replays "
            "pending messages. A recipient acknowledgment clears pending delivery for the account and keeps "
            "the history row. The browser suppresses repeated IDs.",
            "The live <font name='Courier'>/stats</font> page shows active connections, accepted messages, "
            "message rate, awaiting acknowledgments, and duplicate IDs.",
        ]),
        *section("Application protocols", [
            "<b>A, WebSocket.</b> An authenticated persistent connection to <font name='Courier'>/ws/{user}</font> "
            "carries JSON chat and ACK frames. The server pushes messages and sends the sender an ACK after storage.",
            "<b>B, HTTP polling.</b> Signed-in clients POST chats to <font name='Courier'>/http/send</font>, "
            "GET <font name='Courier'>/http/poll/{user}</font> about once a second, and POST receipts to "
            "<font name='Courier'>/http/ack/{user}</font>. A successful send returns its ID.",
            "<b>Shared fields.</b> <b>type</b> identifies chat or ACK. <b>id</b> identifies the message for deduplication "
            "and acknowledgment. <b>from</b> must match the account authenticated by its session cookie. "
            "<b>to</b> names the recipient. <b>text</b> carries the encrypted envelope. <b>time</b> is a nonnegative "
            "integer in Unix seconds. Both transports reject malformed or invalid messages.",
            f"<b>Difference.</b> WebSocket pushes on an open connection (mean {websocket_mean:.1f} ms in this run). "
            f"HTTP waits for the next poll (mean {http_mean:.1f} ms). Even an empty poll requires a request.",
        ]),
        Paragraph('Chat: {"type":"chat","id":"m1","from":"alice","to":"bob",<br/>'
                  '"text":"v1.&lt;nonce&gt;.&lt;ciphertext&gt;","time":1234567890}<br/>'
                  'ACK: {"type":"ack","id":"m1"} | Empty poll: {"messages":[]}', CODE),
    ]


def features_page():
    return [
        Paragraph("Additional functionality and verification", TITLE),
        *section("Registration and persistent history", [
            "<b>Accounts.</b> SQLite stores a username, random salt, and PBKDF2-HMAC-SHA-256 password hash. "
            "Login hashes the entered password with the saved salt and compares it with the stored hash.",
            "<b>Sessions.</b> The browser gets a random token in an HttpOnly cookie. SQLite stores its hash, "
            "account, and expiry. The server checks the token and restricts history to that account.",
            "<b>History and reconnect.</b> SQLite stores IDs, sender, recipient, encrypted text, timestamp, and "
            "acknowledgment status. A signed-in user can retrieve sent and received messages on another device. "
            "WebSocket pushes missed messages on reconnect. HTTP returns them when it polls.",
            "<b>Known limits.</b> The application implements no password reset or login rate limit. Sessions expire "
            "after 24 hours. The session cookie uses the Secure flag on HTTPS.",
        ]),
        *section("Symmetric end-to-end encryption", [
            "<b>Encryption.</b> The sender's browser uses AES-256-GCM with a fresh random 12-byte nonce per message. "
            "The ID, sender, recipient, and timestamp are authenticated. The server stores ciphertext. "
            "The receiving browser verifies and decrypts it.",
            "<b>Key sharing.</b> One participant generates a conversation key and shares it privately. "
            "Both participants save it in their browsers. A new device needs that key to read encrypted history.",
            "<b>Known limits.</b> Key sharing is manual. Scripts on the same origin can access keys in localStorage. "
            "Clearing browser data can remove those keys. Phone browsers require an HTTPS page for Web Crypto.",
        ]),
        *section("Verification and demo rehearsal", [
            "Automated checks cover login, restricted history, offline replay, retries, duplicate IDs, receipts, multiple "
            "connections, and delivery across both protocols. The crypto tests check altered input and wrong keys.",
            "On two phones, confirm the HTTPS page loads, disconnect one phone, and verify automatic replay without a "
            "refresh. Repeat for both protocols.",
            "Entry point: <font name='Courier'>server/core.py</font>. Transport code: "
            "<font name='Courier'>server/protocols/</font>. Browser encryption: <font name='Courier'>client/crypto.js</font>.",
        ]),
    ]


def performance_page(protocols):
    wifi = recorded_rows("docs/hassan_report.md")
    scale = recorded_rows("tests/scalability_results.md")
    protocol_cells = [[r["protocol"], f"{r['delivered']}/100", f"{r['avg_ms']:.1f}",
                       f"{r['max_ms']:.1f}", f"{r['msgs_per_sec']:.1f}"] for r in protocols]
    performance = [Paragraph("Performance evaluation", TITLE)]
    performance += section("1. Sender-to-recipient latency by protocol", [
        "One laptop ran the server and authenticated clients over loopback. Each protocol sent 100 messages with "
        "a 144-byte synthetic ciphertext body. Delay used a monotonic clock. HTTP polled about once a second.",
    ])
    performance.append(table(["Protocol", "Received", "Mean (ms)", "Max (ms)", "Received/s"],
                             protocol_cells, [129, 87, 90, 94, 99]))
    performance.append(Paragraph("WebSocket pushes on a persistent connection. HTTP delivery waits for the next "
                                 "poll, which adds delay in this run.", BULLET, bulletText="•"))
    performance += section("2. Wi-Fi network conditions", [
        "One phone made 50 GET round trips per position on the same hotspot. Request and response byte sizes "
        "were not recorded. The probe measured round-trip time.",
    ])
    performance.append(table(["Position", "Conditions", "Mean RTT (ms)", "p95 (ms)", "Failed"],
                             [[*row[:4], row[4].strip() + "/50"] for row in wifi[2:]], [69, 152, 117, 86, 75]))
    performance.append(Paragraph("Mean RTT rose about 6.2× (15.1 to 93.4 ms), and p95 rose from 17.8 to "
                                 "154.5 ms. The probe did not record packet-level retransmissions, so it cannot "
                                 "confirm the cause.", BULLET, bulletText="•"))
    performance += section("3. Scalability with concurrent WebSocket clients", [
        "Bots and server shared one laptop. Each bot sent 20 messages at 0.1 s intervals in a ring. "
        "The synthetic ciphertext body was 116 bytes. Unique IDs were counted with a 15 s window after sending.",
    ])
    performance.append(table(["Clients", "Received/sent", "Cutoff misses", "Mean (ms)", "p95 (ms)"],
                             [[r[0], f"{r[2].strip()}/{r[1].strip()}", r[3], r[4], r[6]]
                              for r in scale[2:]], [72, 122, 114, 98, 93]))
    performance.append(Paragraph("Delay and cutoff misses increased with client count. The server saves to SQLite "
                                 "before delivery in one Python process. The test did not profile the bottleneck. "
                                 "A cutoff miss means delivery was unobserved in the window. The load script "
                                 "observes server resends but does not retry rejected sends.", BULLET, bulletText="•"))
    performance += section("Additional functionality comparison", [
        "Local HTTP relay, 300 messages per mode, 128-byte plaintext. Mean RTT was 0.388 ms without encryption "
        "and 0.595 ms with encryption and decryption, a difference of 0.207 ms.",
    ])
    return performance


def main():
    protocols = json.loads((ROOT / "tests/protocol_results.json").read_text(encoding="utf-8"))
    means = {row["protocol"]: row["avg_ms"] for row in protocols}
    story = [*system_page(means["WebSocket"], means["HTTP polling"]), PageBreak(),
             *features_page(), PageBreak(), *performance_page(protocols)]
    doc = SimpleDocTemplate(str(REPORT), pagesize=A4, invariant=True, leftMargin=42, rightMargin=42,
                            topMargin=52, bottomMargin=49, title="CSEN 503 Team Design and Evaluation",
                            author="CSEN 503 Project Team")
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    if doc.page != 3:
        raise RuntimeError(f"Expected three pages, generated {doc.page}")
    print(REPORT)


if __name__ == "__main__":
    main()
