import { parseTriggerDelivery } from "@neon/functions/triggers";

const TARGET_URL = "https://jurisai-kccw.onrender.com/health";
const PING_TIMEOUT_MS = 120_000;

export default {
  async fetch(request: Request): Promise<Response> {
    if (request.method !== "POST") {
      return new Response("Method not allowed", {
        status: 405,
        headers: { Allow: "POST" },
      });
    }

    const parsed = await parseTriggerDelivery(request);
    if (!parsed.ok) {
      const status = parsed.error === "invalid_body" ? 400 : 401;
      return new Response(parsed.error, { status });
    }

    if (parsed.invocation.type !== "schedule") {
      return new Response("Unsupported trigger type", { status: 400 });
    }

    const startedAt = Date.now();
    try {
      const res = await fetch(TARGET_URL, {
        method: "GET",
        headers: { "User-Agent": "JurisAI-Neon-KeepAlive/1.0" },
        signal: AbortSignal.timeout(PING_TIMEOUT_MS),
      });
      const durationMs = Date.now() - startedAt;
      const body = await res.text();

      console.log(
        `[keepalive] ping ${TARGET_URL} -> ${res.status} (${durationMs}ms)`,
      );

      return Response.json(
        {
          ok: res.ok,
          status: res.status,
          durationMs,
          scheduledAt: parsed.invocation.data.scheduledAt,
          response: body.slice(0, 200),
        },
        { status: res.ok ? 200 : 502 },
      );
    } catch (err) {
      const durationMs = Date.now() - startedAt;
      const message = err instanceof Error ? err.message : String(err);
      console.error(
        `[keepalive] ping failed after ${durationMs}ms: ${message}`,
      );
      return Response.json(
        { ok: false, durationMs, error: message },
        { status: 502 },
      );
    }
  },
};
