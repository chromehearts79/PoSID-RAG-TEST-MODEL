const statusGrid = document.querySelector("#statusGrid");
const askButton = document.querySelector("#askButton");
const questionInput = document.querySelector("#question");
const topKInput = document.querySelector("#topK");
const ragModeInput = document.querySelector("#ragMode");
const compareGrid = document.querySelector("#compareGrid");
const metrics = document.querySelector("#metrics");
const metricTemplate = document.querySelector("#metricTemplate");

let appConfig = null;

function statusChip(label, ok = null) {
  const className = ok === null ? "status muted" : ok ? "status ok" : "status bad";
  return `<span class="${className}">${escapeHtml(label)}</span>`;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function formatNumber(value, digits = 3) {
  if (typeof value !== "number" || Number.isNaN(value)) return "n/a";
  return value.toFixed(digits);
}

function formatMs(value) {
  if (typeof value !== "number" || Number.isNaN(value)) return "n/a";
  if (value >= 1000) return `${(value / 1000).toFixed(2)}s`;
  return `${value}ms`;
}

async function loadConfig() {
  const response = await fetch("/api/config");
  appConfig = await response.json();
  topKInput.value = appConfig.retrieval.top_k || 5;
  ragModeInput.value = appConfig.retrieval.default_rag_mode || "naive";
  renderStatus(appConfig);
  renderEmptyPanels(appConfig.candidates);
}

function renderStatus(config) {
  const parts = [
    statusChip(`chat ${config.chat.provider}`, config.chat.provider === "openrouter" ? config.openrouter.api_key_present : config.openai.api_key_present),
    statusChip(`OpenRouter ${config.openrouter.model}`, config.openrouter.api_key_present),
    statusChip(`embed ${config.openai.embedding_model}`, config.openai.api_key_present),
    statusChip(`Cohere ${config.cohere.rerank_model}`, config.cohere.api_key_present),
    statusChip("OpenAI key", config.openai.api_key_present),
    statusChip("Supabase URL", config.supabase.url_present),
    statusChip("Supabase key", config.supabase.key_present),
    statusChip(`retrieval ${config.retrieval.mode}`, null),
    statusChip(`schema ${config.supabase.schema}`, null),
  ];
  statusGrid.innerHTML = parts.join("");
}

function renderEmptyPanels(candidates) {
  compareGrid.innerHTML = candidates
    .map(
      (candidate) => `
        <article class="result-panel empty">
          <div class="result-title">
            <span class="label-pill ${candidate.label === "A" ? "a" : "b"}">${escapeHtml(candidate.label)}</span>
            <span class="chunking-name">${escapeHtml(candidate.chunking || "")}</span>
          </div>
          <h2>${escapeHtml(candidate.table)}</h2>
          <p>${escapeHtml(candidate.rpc)}</p>
        </article>
      `,
    )
    .join("");
}

function renderLoading() {
  metrics.hidden = true;
  const candidates = appConfig?.candidates || [
    { label: "A", chunking: "Semantic" },
    { label: "B", chunking: "Hierarchical" },
  ];
  compareGrid.innerHTML = candidates
    .map(
      (candidate) => `
        <article class="result-panel empty">
          <div class="result-title">
            <span class="label-pill ${candidate.label === "A" ? "a" : "b"}">${escapeHtml(candidate.label)}</span>
            <span class="chunking-name">${escapeHtml(candidate.chunking || "")}</span>
          </div>
          <p>running</p>
        </article>
      `,
    )
    .join("");
}

async function ask() {
  const question = questionInput.value.trim();
  if (!question) {
    questionInput.focus();
    return;
  }
  askButton.disabled = true;
  askButton.textContent = "실행 중";
  renderLoading();

  try {
    const response = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        top_k: Number(topKInput.value || 5),
        rag_mode: ragModeInput.value || "naive",
      }),
    });
    const data = await response.json();
    if (!response.ok || data.ok === false) {
      throw new Error(data.error?.message || "request failed");
    }
    renderResults(data);
  } catch (error) {
    metrics.hidden = true;
    compareGrid.innerHTML = `
      <article class="result-panel">
        <div class="error">${escapeHtml(error.message)}</div>
      </article>
    `;
  } finally {
    askButton.disabled = false;
    askButton.textContent = "실행";
  }
}

function renderResults(data) {
  renderMetrics(data);
  compareGrid.innerHTML = data.results.map(renderPanel).join("");
}

function renderMetrics(data) {
  const [a, b] = data.results;
  const rows = [
    {
      title: "최고 유사도",
      a: a?.stats?.max_score,
      b: b?.stats?.max_score,
      format: (value) => formatNumber(value, 4),
      scale: (value) => Math.max(0, Math.min(1, value || 0)),
    },
    {
      title: "평균 유사도",
      a: a?.stats?.avg_score,
      b: b?.stats?.avg_score,
      format: (value) => formatNumber(value, 4),
      scale: (value) => Math.max(0, Math.min(1, value || 0)),
    },
    {
      title: "검색 청크 수",
      a: a?.stats?.chunk_count,
      b: b?.stats?.chunk_count,
      format: (value) => String(value ?? 0),
      scale: (value) => Math.max(0, Math.min(1, (value || 0) / Number(data.top_k || 1))),
    },
    {
      title: "Rerank 시간",
      a: a?.stats?.rerank_ms,
      b: b?.stats?.rerank_ms,
      format: formatMs,
      scale: (value) => {
        const max = Math.max(a?.stats?.rerank_ms || 0, b?.stats?.rerank_ms || 0, 1);
        return Math.max(0.04, Math.min(1, (value || 0) / max));
      },
    },
    {
      title: "총 응답 시간",
      a: a?.stats?.total_ms,
      b: b?.stats?.total_ms,
      format: formatMs,
      scale: (value) => {
        const max = Math.max(a?.stats?.total_ms || 0, b?.stats?.total_ms || 0, 1);
        return Math.max(0.04, Math.min(1, (value || 0) / max));
      },
    },
  ];

  metrics.innerHTML = "";
  rows.forEach((row) => metrics.appendChild(metricRow(row)));
  const footer = document.createElement("div");
  footer.className = "metric-row";
  footer.innerHTML = `
    <div class="metric-title">${escapeHtml((data.rag_mode || "naive").toUpperCase())}</div>
    <div class="metric-value" style="text-align:left">공통 임베딩 ${formatMs(data.embedding_ms)} · 전체 ${formatMs(data.total_ms)}</div>
  `;
  metrics.appendChild(footer);
  metrics.hidden = false;
}

function metricRow(row) {
  const node = metricTemplate.content.cloneNode(true);
  node.querySelector(".metric-title").textContent = row.title;
  node.querySelector(".a-value").textContent = row.format(row.a);
  node.querySelector(".b-value").textContent = row.format(row.b);
  node.querySelector(".a-bar").style.width = `${row.scale(row.a) * 100}%`;
  node.querySelector(".b-bar").style.width = `${row.scale(row.b) * 100}%`;
  return node;
}

function renderPanel(result) {
  const labelClass = result.label === "A" ? "a" : "b";
  if (!result.ok) {
    return `
      <article class="result-panel">
        <div class="result-head">
          <div class="result-title">
            <span class="label-pill ${labelClass}">${escapeHtml(result.label)}</span>
            <span class="chunking-name">${escapeHtml(result.chunking || "")}</span>
            <h2>${escapeHtml(result.table)}</h2>
            <p class="rpc-name">${escapeHtml(result.rpc)}</p>
          </div>
        </div>
        <div class="error">${escapeHtml(result.error?.message || "error")}
${escapeHtml(JSON.stringify(result.error?.payload || {}, null, 2))}</div>
      </article>
    `;
  }

  return `
    <article class="result-panel">
      <div class="result-head">
        <div class="result-title">
          <span class="label-pill ${labelClass}">${escapeHtml(result.label)}</span>
          <span class="chunking-name">${escapeHtml(result.chunking || "")}</span>
          <h2>${escapeHtml(result.table)}</h2>
          <p class="rpc-name">${escapeHtml(result.rag_mode || "naive")} · ${escapeHtml(result.retrieval_mode || "rpc")} · ${escapeHtml(result.rpc)} · ${escapeHtml(result.chat_provider || "")} · ${escapeHtml(result.api_style)}</p>
        </div>
        <div class="statline">
          <span class="chip">${result.stats.chunk_count} chunks</span>
          <span class="chip">${result.stats.candidate_count} candidates</span>
          <span class="chip">max ${formatNumber(result.stats.max_score, 4)}</span>
          <span class="chip">${formatMs(result.stats.total_ms)}</span>
        </div>
      </div>
      <div class="answer">
        <h3>답변</h3>
        <div class="answer-text">${escapeHtml(result.answer || "답변 없음")}</div>
      </div>
      <div class="chunks">
        <h3>근거 청크</h3>
        <div class="chunk-list">
          ${result.chunks.length ? result.chunks.map(renderChunk).join("") : '<div class="empty">검색 결과 없음</div>'}
        </div>
      </div>
    </article>
  `;
}

function renderChunk(chunk) {
  const metadata = JSON.stringify(chunk.metadata || {}, null, 2);
  return `
    <section class="chunk">
      <div class="chunk-head">
        <span>#${escapeHtml(chunk.rank)} · id ${escapeHtml(chunk.id ?? "n/a")}</span>
        <span class="score">${formatNumber(chunk.score, 4)}</span>
      </div>
      <div class="chunk-body">${escapeHtml(chunk.content || "")}</div>
      <pre class="metadata">${escapeHtml(metadata)}</pre>
    </section>
  `;
}

askButton.addEventListener("click", ask);
questionInput.addEventListener("keydown", (event) => {
  if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
    ask();
  }
});

loadConfig().catch((error) => {
  statusGrid.innerHTML = statusChip(error.message, false);
});
