/**
 * dashboard.js — State machine animation and UI updates
 */

const Dashboard = (() => {
  const NODE_IDS = [
    "node-init",
    "node-planner",
    "node-searcher",
    "node-scraper",
    "node-verifier",
    "node-cop",
    "node-reporter",
  ];

  const NODE_MAP = {
    init: "node-init",
    planner: "node-planner",
    searcher: "node-searcher",
    scraper: "node-scraper",
    verifier: "node-verifier",
    cop: "node-cop",
    reporter: "node-reporter",
    corrector: "node-cop", // Corrector shares cop visual
  };

  const ARROW_MAP = {
    "node-init": "arrow-0",
    "node-planner": "arrow-1",
    "node-searcher": "arrow-2",
    "node-scraper": "arrow-3",
    "node-verifier": "arrow-4",
    "node-cop": "arrow-5",
  };

  const toolCalls = {
    ollama: 0,
    duckduckgo: 0,
    crawl4ai: 0,
    claude: 0,
    chromadb: 0,
  };

  let elapsedInterval = null;
  let startTime = null;
  let sourceCount = 0;
  let verifiedCount = 0;
  let rejectedCount = 0;
  let loopCount = 0;

  // Arc meter state
  let currentConfidence = 0;
  let targetConfidence = 0;
  let arcAnimFrame = null;

  function init() {
    resetAll();
    startTime = Date.now();

    if (elapsedInterval) clearInterval(elapsedInterval);
    elapsedInterval = setInterval(updateElapsed, 1000);

    // Activate init node
    activateNode("init");
  }

  function resetAll() {
    // Reset all nodes to idle
    NODE_IDS.forEach((id) => {
      const el = document.getElementById(id);
      if (el) {
        el.className = "sm-node idle";
      }
    });

    // Reset all arrows
    document.querySelectorAll(".sm-arrow").forEach((el) => {
      el.classList.remove("active");
    });

    // Reset metrics
    updateMetric("sources-found", 0);
    updateMetric("sources-verified", 0);
    updateMetric("sources-rejected", 0);
    updateMetric("loop-count", 0);

    sourceCount = 0;
    verifiedCount = 0;
    rejectedCount = 0;
    loopCount = 0;
    currentConfidence = 0;
    targetConfidence = 0;
    animateArc(0);

    // Reset tool counts
    Object.keys(toolCalls).forEach((k) => (toolCalls[k] = 0));
    updateToolRegistry();

    // Clear log feed
    const logFeed = document.getElementById("log-feed");
    if (logFeed) logFeed.innerHTML = "";

    // Clear source cards
    const sourcesGrid = document.getElementById("sources-grid");
    if (sourcesGrid) sourcesGrid.innerHTML = "";
  }

  function activateNode(nodeName) {
    const nodeId = NODE_MAP[nodeName];
    if (!nodeId) return;

    // Set previous active nodes to done
    NODE_IDS.forEach((id) => {
      const el = document.getElementById(id);
      if (el && el.classList.contains("active")) {
        el.className = "sm-node done";
      }
    });

    const el = document.getElementById(nodeId);
    if (el) {
      el.className = "sm-node active";

      // Animate corresponding arrow
      const arrowId = ARROW_MAP[nodeId];
      if (arrowId) {
        const arrow = document.getElementById(arrowId);
        if (arrow) {
          arrow.classList.add("active");
        }
      }
    }

    // Update tool counts based on node
    const nodeToolMap = {
      planner: "ollama",
      searcher: "duckduckgo",
      scraper: "crawl4ai",
      verifier: "ollama",
      reporter: "claude",
    };

    if (nodeToolMap[nodeName]) {
      toolCalls[nodeToolMap[nodeName]]++;
      updateToolRegistry();
    }
  }

  function completeNode(nodeName) {
    const nodeId = NODE_MAP[nodeName];
    if (!nodeId) return;

    const el = document.getElementById(nodeId);
    if (el) {
      el.className = "sm-node done";
    }
  }

  function errorNode(nodeName) {
    const nodeId = NODE_MAP[nodeName];
    if (!nodeId) return;

    const el = document.getElementById(nodeId);
    if (el) {
      el.className = "sm-node error";
    }
  }

  function addLog(logEntry) {
    const logFeed = document.getElementById("log-feed");
    if (!logFeed) return;

    const item = document.createElement("div");
    item.className = `log-item log-${logEntry.type || "info"}`;

    const time = new Date(logEntry.timestamp || Date.now()).toLocaleTimeString(
      [],
      { hour: "2-digit", minute: "2-digit", second: "2-digit" }
    );
    const node = (logEntry.node || "system").toUpperCase();
    const msg = logEntry.message || "";

    item.innerHTML = `
      <span class="log-time">${time}</span>
      <span class="log-node">[${node}]</span>
      <span class="log-msg">${escapeHtml(msg)}</span>
    `;

    logFeed.appendChild(item);
    logFeed.scrollTop = logFeed.scrollHeight;

    // Activate node if we can infer it
    if (logEntry.node && logEntry.node !== "agent" && logEntry.node !== "init") {
      activateNode(logEntry.node);
    }

    // Cap log entries at 200
    while (logFeed.children.length > 200) {
      logFeed.removeChild(logFeed.firstChild);
    }
  }

  function addSourceCard(source) {
    const grid = document.getElementById("sources-grid");
    if (!grid) return;

    sourceCount++;
    updateMetric("sources-found", sourceCount);

    const card = document.createElement("div");
    card.className = "source-card";
    card.style.animationDelay = `${Math.min(sourceCount * 0.1, 1)}s`;

    const domain = source.domain || extractDomain(source.url || "");
    const score = source.score || 0;
    const scoreClass =
      score >= 80 ? "score-high" : score >= 60 ? "score-mid" : "score-low";

    card.innerHTML = `
      <div class="source-domain">${escapeHtml(domain)}</div>
      <div class="source-url">${escapeHtml((source.url || "").slice(0, 50))}...</div>
      <div class="source-score ${scoreClass}">${score}/100</div>
    `;

    grid.prepend(card);

    // Limit cards shown
    while (grid.children.length > 24) {
      grid.removeChild(grid.lastChild);
    }
  }

  function updateConfidence(data) {
    const confidence = data.confidence || 0;
    verifiedCount = data.verified_count || 0;
    rejectedCount = data.rejected_count || 0;
    loopCount = data.loop_count || 0;

    updateMetric("sources-verified", verifiedCount);
    updateMetric("sources-rejected", rejectedCount);
    updateMetric("loop-count", loopCount);
    updateMetric("sources-found", data.urls_found || sourceCount);

    // Animate confidence arc
    targetConfidence = confidence;
    animateConfidenceTo(confidence);

    // Update status badge
    const statusEl = document.getElementById("status-badge");
    if (statusEl && data.status) {
      statusEl.textContent = data.status.replace(/_/g, " ").toUpperCase();
      statusEl.className = "status-badge " + (data.status === "complete" ? "complete" : "running");
    }
  }

  function animateConfidenceTo(target) {
    if (arcAnimFrame) cancelAnimationFrame(arcAnimFrame);

    const start = currentConfidence;
    const end = target;
    const duration = 800;
    const startTime = performance.now();

    function step(now) {
      const elapsed = now - startTime;
      const t = Math.min(elapsed / duration, 1);
      const eased = 1 - Math.pow(1 - t, 3);
      currentConfidence = start + (end - start) * eased;

      animateArc(currentConfidence);

      if (t < 1) {
        arcAnimFrame = requestAnimationFrame(step);
      }
    }

    arcAnimFrame = requestAnimationFrame(step);
  }

  function animateArc(value) {
    const arc = document.getElementById("confidence-arc");
    const arcText = document.getElementById("confidence-text");
    if (!arc || !arcText) return;

    const radius = 54;
    const circumference = 2 * Math.PI * radius;
    const dashOffset = circumference * (1 - Math.min(1, value));

    arc.style.strokeDasharray = circumference;
    arc.style.strokeDashoffset = dashOffset;

    const pct = Math.round(value * 100);
    arcText.textContent = `${pct}%`;

    // Color transition
    if (pct >= 85) {
      arc.style.stroke = "#00e5ff";
    } else if (pct >= 60) {
      arc.style.stroke = "#ffa726";
    } else {
      arc.style.stroke = "#ef5350";
    }
  }

  function updateMetric(id, value) {
    const el = document.getElementById(id);
    if (el) {
      el.textContent = value;
    }
  }

  function updateElapsed() {
    if (!startTime) return;
    const elapsed = Math.floor((Date.now() - startTime) / 1000);
    const mins = Math.floor(elapsed / 60)
      .toString()
      .padStart(2, "0");
    const secs = (elapsed % 60).toString().padStart(2, "0");
    const el = document.getElementById("elapsed-time");
    if (el) el.textContent = `${mins}:${secs}`;
  }

  function updateToolRegistry() {
    const tools = [
      { id: "tool-ollama", key: "ollama", label: "Qwen (Ollama)" },
      { id: "tool-ddgs", key: "duckduckgo", label: "DuckDuckGo" },
      { id: "tool-crawl", key: "crawl4ai", label: "Crawl4AI" },
      { id: "tool-claude", key: "claude", label: "Claude API" },
      { id: "tool-chroma", key: "chromadb", label: "ChromaDB" },
    ];

    tools.forEach(({ id, key, label }) => {
      const el = document.getElementById(id);
      if (el) {
        el.querySelector(".tool-count").textContent = toolCalls[key];
        if (toolCalls[key] > 0) {
          el.classList.add("tool-active");
        }
      }
    });
  }

  function markComplete(data) {
    // Mark reporter as done
    completeNode("reporter");

    if (elapsedInterval) {
      clearInterval(elapsedInterval);
    }

    // Update final metrics
    if (data) {
      updateMetric("sources-verified", data.verified_count || verifiedCount);
      updateMetric("sources-rejected", data.rejected_count || rejectedCount);
      animateConfidenceTo(data.confidence || currentConfidence);
    }

    const statusEl = document.getElementById("status-badge");
    if (statusEl) {
      statusEl.textContent = "COMPLETE";
      statusEl.className = "status-badge complete";
    }
  }

  function extractDomain(url) {
    try {
      return new URL(url).hostname;
    } catch {
      return url;
    }
  }

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.appendChild(document.createTextNode(str));
    return div.innerHTML;
  }

  return {
    init,
    resetAll,
    activateNode,
    completeNode,
    errorNode,
    addLog,
    addSourceCard,
    updateConfidence,
    markComplete,
    animateArc,
  };
})();
