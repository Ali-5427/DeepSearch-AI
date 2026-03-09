/**
 * report.js — Streaming report renderer with markdown parsing and export
 */

const Report = (() => {
  let fullReport = "";
  let isStreaming = false;
  let wordCount = 0;
  let sourceCount = 0;
  let confidence = 0;
  let reportStartTime = null;

  function init() {
    fullReport = "";
    isStreaming = true;
    wordCount = 0;
    reportStartTime = Date.now();

    const container = document.getElementById("report-content");
    if (container) {
      container.innerHTML = '<span class="streaming-cursor">▋</span>';
    }

    const statsEl = document.getElementById("report-stats");
    if (statsEl) statsEl.style.display = "none";

    const actionsEl = document.getElementById("report-actions");
    if (actionsEl) actionsEl.style.display = "none";

    // Scroll to report area
    const reportSection = document.getElementById("report-section");
    if (reportSection) {
      reportSection.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  function appendChunk(chunk) {
    if (!isStreaming) return;

    fullReport += chunk;

    const container = document.getElementById("report-content");
    if (!container) return;

    // Render markdown to HTML
    container.innerHTML =
      markdownToHtml(fullReport) + '<span class="streaming-cursor">▋</span>';

    // Auto-scroll report
    container.scrollTop = container.scrollHeight;
  }

  function markdownToHtml(md) {
    if (!md) return "";

    let html = md;

    // Escape dangerous HTML first (except our own tags)
    html = html
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");

    // Headers
    html = html.replace(/^#{6}\s+(.+)$/gm, "<h6>$1</h6>");
    html = html.replace(/^#{5}\s+(.+)$/gm, "<h5>$1</h5>");
    html = html.replace(/^#{4}\s+(.+)$/gm, "<h4>$1</h4>");
    html = html.replace(/^#{3}\s+(.+)$/gm, "<h3>$1</h3>");
    html = html.replace(/^#{2}\s+(.+)$/gm, "<h2>$1</h2>");
    html = html.replace(/^#{1}\s+(.+)$/gm, "<h1>$1</h1>");

    // Bold and italic
    html = html.replace(/\*\*\*(.+?)\*\*\*/g, "<strong><em>$1</em></strong>");
    html = html.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    html = html.replace(/\*(.+?)\*/g, "<em>$1</em>");
    html = html.replace(/__(.+?)__/g, "<strong>$1</strong>");
    html = html.replace(/_(.+?)_/g, "<em>$1</em>");

    // Inline code
    html = html.replace(/`([^`]+)`/g, "<code>$1</code>");

    // Code blocks
    html = html.replace(
      /```[\w]*\n?([\s\S]*?)```/g,
      "<pre><code>$1</code></pre>"
    );

    // Horizontal rules
    html = html.replace(/^---+$/gm, "<hr>");

    // Unordered lists
    html = html.replace(/^[\*\-\+]\s+(.+)$/gm, "<li>$1</li>");
    html = html.replace(/(<li>.*<\/li>)/s, (match) => `<ul>${match}</ul>`);

    // Ordered lists
    html = html.replace(/^\d+\.\s+(.+)$/gm, "<li>$1</li>");

    // Blockquotes
    html = html.replace(/^>\s+(.+)$/gm, "<blockquote>$1</blockquote>");

    // Links
    html = html.replace(
      /\[([^\]]+)\]\(([^)]+)\)/g,
      '<a href="$2" target="_blank" rel="noopener">$1</a>'
    );

    // Citations [1], [2], etc.
    html = html.replace(
      /\[(\d+)\]/g,
      '<sup class="citation">[$1]</sup>'
    );

    // Paragraphs — wrap lines not already in HTML tags
    const lines = html.split("\n");
    const processed = [];
    let inList = false;

    for (let i = 0; i < lines.length; i++) {
      const line = lines[i].trim();

      if (!line) {
        if (inList) {
          processed.push("</ul>");
          inList = false;
        }
        processed.push("");
        continue;
      }

      if (
        line.startsWith("<h") ||
        line.startsWith("<ul") ||
        line.startsWith("<ol") ||
        line.startsWith("<li") ||
        line.startsWith("<pre") ||
        line.startsWith("<hr") ||
        line.startsWith("<blockquote") ||
        line.startsWith("</")
      ) {
        processed.push(line);
      } else {
        processed.push(`<p>${line}</p>`);
      }
    }

    return processed.join("\n");
  }

  function complete(data) {
    isStreaming = false;

    const container = document.getElementById("report-content");
    if (container) {
      // Remove streaming cursor
      container.innerHTML = markdownToHtml(fullReport);
    }

    // Update stats
    wordCount = fullReport.split(/\s+/).filter(Boolean).length;
    sourceCount = data?.verified_count || 0;
    confidence = data?.confidence || 0;

    const statsEl = document.getElementById("report-stats");
    if (statsEl) {
      statsEl.style.display = "flex";
      document.getElementById("stat-words").textContent = wordCount.toLocaleString();
      document.getElementById("stat-sources").textContent = sourceCount;
      document.getElementById("stat-confidence").textContent = `${Math.round(confidence * 100)}%`;
    }

    const actionsEl = document.getElementById("report-actions");
    if (actionsEl) {
      actionsEl.style.display = "flex";
    }
  }

  function copyReport() {
    if (!fullReport) return;

    navigator.clipboard
      .writeText(fullReport)
      .then(() => {
        window._didCopy = true;
        const btn = document.getElementById("btn-copy");
        if (btn) {
          const orig = btn.innerHTML;
          btn.innerHTML = "✓ Copied!";
          btn.classList.add("success");
          setTimeout(() => {
            btn.innerHTML = orig;
            btn.classList.remove("success");
          }, 2000);
        }
      })
      .catch((e) => {
        console.error("Copy failed:", e);
        // Fallback
        const ta = document.createElement("textarea");
        ta.value = fullReport;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
        window._didCopy = true;
      });
  }

  function exportMarkdown() {
    if (!fullReport) return;

    window._didExport = true;

    const blob = new Blob([fullReport], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `research-report-${Date.now()}.md`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);

    const btn = document.getElementById("btn-export");
    if (btn) {
      const orig = btn.innerHTML;
      btn.innerHTML = "✓ Exported!";
      btn.classList.add("success");
      setTimeout(() => {
        btn.innerHTML = orig;
        btn.classList.remove("success");
      }, 2000);
    }
  }

  function sendFeedback(rating) {
    // Highlight selected button
    const thumbsUp = document.getElementById("btn-thumbs-up");
    const thumbsDown = document.getElementById("btn-thumbs-down");

    if (thumbsUp && thumbsDown) {
      thumbsUp.classList.remove("selected");
      thumbsDown.classList.remove("selected");

      if (rating > 0) thumbsUp.classList.add("selected");
      else thumbsDown.classList.add("selected");
    }

    Agent.sendFeedback(rating);
  }

  function getReport() {
    return fullReport;
  }

  return {
    init,
    appendChunk,
    complete,
    copyReport,
    exportMarkdown,
    sendFeedback,
    getReport,
  };
})();
