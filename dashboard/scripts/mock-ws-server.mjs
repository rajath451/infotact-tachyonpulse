import http from "node:http";
import { WebSocketServer } from "ws";

const PORT = Number(process.env.WS_MOCK_PORT || 8000);
const TICK_MS = Number(process.env.WS_TICK_MS || 1000);
const PID = Number(process.env.WS_PID || 42420);
const HANG_DELAY_MS = Number(process.env.WS_HANG_DELAY_MS || 3000);
const ALERT_DELAY_MS = Number(process.env.WS_ALERT_DELAY_MS || 1500);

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

function buildMockBlockerAlert({
  pid = PID,
  severity = "warning",
  coroutine = "RequestResponseCycle.run_asgi",
  culprit = "json.loads",
  durationMs = 148,
  thresholdMs = 100,
  message = "Event-loop blocked while parsing JSON request body",
  stack = "uvicorn.server;RequestResponseCycle.run_asgi;parse_body;json.loads",
  timestamp = Date.now(),
} = {}) {
  return {
    type: "blocker_alert",
    pid,
    timestamp,
    severity,
    coroutine,
    culprit,
    duration_ms: durationMs,
    threshold_ms: thresholdMs,
    message,
    stack,
  };
}

function buildMockHangDumpEvent(pid = PID, dumpId = `mock-hang-${Date.now()}`) {
  const now = new Date().toISOString();
  return {
    event: "hang_dump",
    timestamp: now,
    pid,
    data: {
      dump_id: dumpId,
      type: "hang_dump",
      pid,
      reason: "Health-check timeout exceeded 5000ms threshold",
      timestamp: now,
      thread_count: 1,
      async_task_count: 1,
      async_tasks: [
        {
          name: "Task-health_check_worker",
          cancelled: false,
          frames: [
            'File "simulator/routes/health.py", line 42, in health_check',
            "  await db_pool.acquire_with_timeout()",
            'File "simulator/db.py", line 88, in acquire_with_timeout',
            "  return await lock.wait()",
          ],
        },
      ],
      threads: [
        {
          thread_id: 0,
          name: "MainThread",
          daemon: false,
          frames: [
            'File "uvicorn/server.py", line 65, in run',
            "  asyncio.run(self.serve(sockets=sockets))",
          ],
        },
      ],
    },
  };
}

const server = http.createServer((req, res) => {
  res.writeHead(200, { "Content-Type": "application/json" });
  res.end(
    JSON.stringify({
      ok: true,
      wsPath: "/ws/profile",
      tickMs: TICK_MS,
      hangDelayMs: HANG_DELAY_MS,
      alertDelayMs: ALERT_DELAY_MS,
    })
  );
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
  const timers = [];
  console.log(`[mock-ws] client connected on /ws/profile (seq starting at ${seq})`);

  const safeSend = (payload) => {
    if (ws.readyState === ws.OPEN) {
      ws.send(JSON.stringify(payload));
    }
  };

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
  safeSend(buildFrame(0));
  seq += 1;

  // Send a warning blocker_alert + immediate duplicate to test ALERT_DEDUPE_WINDOW_MS (2000ms)
  timers.push(
    setTimeout(() => {
      const alertTs = Date.now();
      const warningAlert = buildMockBlockerAlert({ timestamp: alertTs });
      safeSend(warningAlert);
      console.log("[mock-ws] sent warning blocker_alert (+ dedupe copy)");

      timers.push(
        setTimeout(() => {
          safeSend(warningAlert);
        }, 200)
      );
    }, ALERT_DELAY_MS)
  );

  // Send a schema-compliant hang_dump event
  timers.push(
    setTimeout(() => {
      const dumpEvent = buildMockHangDumpEvent(PID, `mock-hang-day6-${seq}`);
      safeSend(dumpEvent);
      console.log(`[mock-ws] sent hang_dump (${dumpEvent.data.dump_id})`);
    }, HANG_DELAY_MS)
  );

  // Send a critical blocker_alert later to verify severity filtering and unread badge
  timers.push(
    setTimeout(() => {
      safeSend(
        buildMockBlockerAlert({
          severity: "critical",
          coroutine: "get_session",
          culprit: "psycopg.connect",
          durationMs: 320,
          thresholdMs: 100,
          message: "Critical event-loop block waiting on DB pool connection",
          stack: "fastapi.routing;get_session;QueuePool.connect;psycopg.connect",
        })
      );
      console.log("[mock-ws] sent critical blocker_alert");
    }, Math.max(HANG_DELAY_MS + 2000, 5000))
  );

  const interval = setInterval(() => {
    if (ws.readyState !== ws.OPEN) return;

    // Send patch frame every tick; optionally burst a second sub-patch to stress throttling.
    safeSend(buildFrame(0));
    seq += 1;

    if (process.env.WS_BURST === "1") {
      timers.push(
        setTimeout(() => {
          if (ws.readyState === ws.OPEN) {
            safeSend(buildFrame(1));
            seq += 1;
          }
        }, 250)
      );
    }
  }, TICK_MS);

  ws.on("close", () => {
    clearInterval(interval);
    timers.forEach((timerId) => clearTimeout(timerId));
    console.log("[mock-ws] client disconnected");
  });
});

server.listen(PORT, "127.0.0.1", () => {
  console.log(`[mock-ws] listening on ws://127.0.0.1:${PORT}/ws/profile (${TICK_MS}ms tick)`);
});