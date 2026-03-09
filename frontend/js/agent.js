/**
 * agent.js — WebSocket connection manager and message router
 * Handles all communication with the Deep Search Agent backend
 */

const Agent = (() => {
  let ws = null;
  let sessionId = null;
  let currentSettings = {};
  let reconnectAttempts = 0;
  const MAX_RECONNECT = 3;
  let reconnectTimer = null;
  let researchStartTime = null;
  let isResearching = false;

  // Message handlers registered by other modules
  const handlers = {
    log: [],
    source_found: [],
    confidence_update: [],
    report_chunk: [],
    complete: [],
    error: [],
    node_activated: [],
  };

  function generateSessionId() {
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
      const r = (Math.random() * 16) | 0;
      const v = c === "x" ? r : (r & 0x3) | 0x8;
      return v.toString(16);
    });
  }

  function on(type, handler) {
    if (handlers[type]) {
      handlers[type].push(handler);
    }
  }

  function emit(type, data) {
    if (handlers[type]) {
      handlers[type].forEach((fn) => {
        try {
          fn(data);
        } catch (e) {
          console.error(`Handler error for ${type}:`, e);
        }
      });
    }
  }

  function connect(query, niche, settings) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.close();
    }

    sessionId = generateSessionId();
    currentSettings = settings || {};
    researchStartTime = Date.now();

    const wsUrl = `ws://localhost:8000/ws/${sessionId}`;
    ws = new WebSocket(wsUrl);

    ws.onopen = () => {
      reconnectAttempts = 0;
      console.log("[Agent] WebSocket connected, session:", sessionId);

      // Send initial query and settings
      ws.send(
        JSON.stringify({
          query,
          niche,
          settings: currentSettings,
          session_id: sessionId,
        })
      );

      emit("log", {
        timestamp: new Date().toISOString(),
        node: "agent",
        message: `WebSocket connected. Session: ${sessionId.slice(0, 8)}`,
        type: "info",
      });
    };

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        const { type, data } = msg;
        emit(type, data);
      } catch (e) {
        console.error("[Agent] Message parse error:", e);
      }
    };

    ws.onerror = (error) => {
      console.error("[Agent] WebSocket error:", error);
      emit("error", {
        message: "WebSocket connection error. Is the backend running on port 8000?",
      });
    };

    ws.onclose = (event) => {
      console.log("[Agent] WebSocket closed:", event.code, event.reason);

      if (isResearching && reconnectAttempts < MAX_RECONNECT) {
        reconnectAttempts++;
        const delay = reconnectAttempts * 2000;
        console.log(
          `[Agent] Reconnecting in ${delay}ms (attempt ${reconnectAttempts}/${MAX_RECONNECT})`
        );

        emit("log", {
          timestamp: new Date().toISOString(),
          node: "agent",
          message: `Connection dropped. Reconnecting... (${reconnectAttempts}/${MAX_RECONNECT})`,
          type: "warn",
        });

        reconnectTimer = setTimeout(() => {
          connect(query, niche, settings);
        }, delay);
      } else if (reconnectAttempts >= MAX_RECONNECT) {
        emit("error", {
          message: "Lost connection to backend after multiple attempts.",
        });
        isResearching = false;
      }
    };
  }

  function startResearch(query, niche, settings) {
    if (!query || !query.trim()) {
      emit("error", { message: "Please enter a research query." });
      return;
    }

    isResearching = true;
    reconnectAttempts = 0;

    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }

    connect(query.trim(), niche, settings);
  }

  function resetAgent() {
    isResearching = false;
    reconnectAttempts = 0;

    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }

    if (ws) {
      ws.onclose = null; // Prevent reconnect on manual close
      ws.close();
      ws = null;
    }

    sessionId = null;
    researchStartTime = null;
  }

  function updateSettings(settings) {
    currentSettings = { ...currentSettings, ...settings };
  }

  function getSessionId() {
    return sessionId;
  }

  function getElapsedTime() {
    if (!researchStartTime) return 0;
    return Math.floor((Date.now() - researchStartTime) / 1000);
  }

  function sendFeedback(rating) {
    if (!sessionId) return;

    const reportEl = document.getElementById("report-content");
    const wordCount = reportEl
      ? reportEl.innerText.split(/\s+/).length
      : 0;

    fetch("/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId,
        rating,
        time_on_report: getElapsedTime(),
        did_copy: window._didCopy || false,
        did_export: window._didExport || false,
      }),
    })
      .then((r) => r.json())
      .then(() => console.log("[Agent] Feedback sent"))
      .catch((e) => console.error("[Agent] Feedback error:", e));
  }

  return {
    on,
    startResearch,
    resetAgent,
    updateSettings,
    getSessionId,
    getElapsedTime,
    sendFeedback,
  };
})();
