import http from "node:http";
import { WebSocketServer } from "ws";

const PORT = Number(process.env.WS_MOCK_PORT || 8000);
const TICK_MS = Number(process.env.WS_TICK_MS || 1000);
const PID = Number(process.env.WS_PID || 42420);

const BASE_STACKS = [
  {
    id: "async-io-loop",
    stack: "asyncio.run;Runner.run;BaseEventLoop.run_forever;_run_once;epoll.poll",
    view_type: "async",
    mode: "cpu",
    value: 140,
  },
  {
    id: "json-parse",
    stack: "uvicorn.server;RequestResponseCycle.run_asgi;parse_body;json.loads",
    view_type: "async",
    mode: "cpu",
    value: 65,
  },
  {
    id: "db-pool",
    stack: "fastapi.routing;get_session;QueuePool.connect;psycopg.connect",
    view_type: "thread",
    mode: "io",
    value: 45,
  },
];

const server = http.createServer((req, res) => {
  res.writeHead(200, { "Content-Type": "application/json" });
  res.end(JSON.stringify({ ok: true, wsPath: "/ws/profile", tickMs: TICK_MS }));
});

const wss = new WebSocketServer({ noServer: true });

server.on("upgrade", (req, socket, head) => {
  const url = new URL(req.url || "/", `http://127.0.0.1:${PORT}`);
  if (url.pathname !== "/ws/profile") {
    socket.write("HTTP/1.1 404 Not Found\r\n\r\n");
    socket.destroy();
    return;
  }

  wss.handleUpgrade(req, socket, head, (ws) => {
    wss.emit("connection", ws, req);
  });
});

wss.on("connection", (ws) => {
  let seq = 1;
  console.log(`[mock-ws] client connected on /ws/profile (seq starting at ${seq})`);

  const buildFrame = (patchOffset = 0) => ({
    type: "profile_frame",
    seq,
    pid: PID,
    timestamp: Date.now(),
    stack_aggregates: BASE_STACKS.map((entry, idx) => {
      const wave = Math.round(Math.sin((seq + idx + patchOffset) * 0.85) * 35 + 45);
      return {
        ...entry,
        value: Math.max(10, entry.value + wave),
      };
    }),
  });

  // Initial full frame
  ws.send(JSON.stringify(buildFrame(0)));
  seq += 1;

  const interval = setInterval(() => {
    if (ws.readyState !== ws.OPEN) return;

    // Send patch frame every tick; optionally burst a second sub-patch to stress throttling.
    ws.send(JSON.stringify(buildFrame(0)));
    seq += 1;

    if (process.env.WS_BURST === "1") {
      setTimeout(() => {
        if (ws.readyState === ws.OPEN) {
          ws.send(JSON.stringify(buildFrame(1)));
          seq += 1;
        }
      }, 250);
    }
  }, TICK_MS);

  ws.on("close", () => {
    clearInterval(interval);
    console.log("[mock-ws] client disconnected");
  });
});

server.listen(PORT, "127.0.0.1", () => {
  console.log(`[mock-ws] listening on ws://127.0.0.1:${PORT}/ws/profile (${TICK_MS}ms tick)`);
});