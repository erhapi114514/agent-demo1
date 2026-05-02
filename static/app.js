const state = {
  mode: "mock",
};

const elements = {
  productName: document.querySelector("#productName"),
  brief: document.querySelector("#brief"),
  targetUser: document.querySelector("#targetUser"),
  constraints: document.querySelector("#constraints"),
  baseUrl: document.querySelector("#baseUrl"),
  model: document.querySelector("#model"),
  apiKey: document.querySelector("#apiKey"),
  runButton: document.querySelector("#runButton"),
  status: document.querySelector("#status"),
  emptyState: document.querySelector("#emptyState"),
  result: document.querySelector("#result"),
  liveFields: document.querySelector("#liveFields"),
  modeChips: [...document.querySelectorAll(".mode-chip")],
  artifactTemplate: document.querySelector("#artifactTemplate"),
};

function setMode(mode) {
  state.mode = mode;
  elements.modeChips.forEach((chip) => {
    chip.classList.toggle("active", chip.dataset.mode === mode);
  });
  elements.liveFields.classList.toggle("hidden", mode !== "live");
  elements.status.textContent = mode === "live" ? "真实模型模式已启用" : "离线 Mock 模式已启用";
}

function renderList(target, items) {
  target.innerHTML = "";
  items.forEach((item) => {
    const li = document.createElement("li");
    li.textContent = item;
    target.appendChild(li);
  });
}

function renderAgents(target, agents) {
  target.innerHTML = "";
  agents.forEach((agent, index) => {
    const card = document.createElement("article");
    card.className = "agent-card";
    card.innerHTML = `
      <div class="agent-index">0${index + 1}</div>
      <div class="agent-header">
        <h3>${agent.title}</h3>
        <span>${agent.elapsed_ms} ms</span>
      </div>
      <div class="agent-objective">${agent.objective}</div>
      <div class="agent-section">
        <div class="agent-label">Prompt 摘要</div>
        <p>${agent.prompt_preview}</p>
      </div>
      <div class="agent-section">
        <div class="agent-label">输出</div>
        <pre>${agent.output}</pre>
      </div>
    `;
    target.appendChild(card);
  });
}

function renderResult(payload) {
  const fragment = elements.artifactTemplate.content.cloneNode(true);
  const artifact = payload.artifact;

  fragment.querySelector('[data-field="headline"]').textContent = artifact.headline;
  fragment.querySelector('[data-field="elevator_pitch"]').textContent = artifact.elevator_pitch;
  fragment.querySelector('[data-field="mode"]').textContent = payload.mode;
  fragment.querySelector('[data-field="model"]').textContent = payload.meta.model;
  fragment.querySelector('[data-field="total_ms"]').textContent = `${payload.meta.total_ms} ms`;

  renderList(fragment.querySelector('[data-list="mvp_features"]'), artifact.mvp_features || []);
  renderList(fragment.querySelector('[data-list="deliverables"]'), artifact.deliverables || []);
  renderList(fragment.querySelector('[data-list="application_angle"]'), artifact.application_angle || []);
  renderList(fragment.querySelector('[data-list="suggested_demo_script"]'), artifact.suggested_demo_script || []);
  renderAgents(fragment.querySelector('[data-field="agents"]'), payload.agents || []);

  elements.emptyState.classList.add("hidden");
  elements.result.classList.remove("hidden");
  elements.result.innerHTML = "";
  elements.result.appendChild(fragment);
}

async function runWorkflow() {
  const payload = {
    product_name: elements.productName.value.trim(),
    brief: elements.brief.value.trim(),
    target_user: elements.targetUser.value.trim(),
    constraints: elements.constraints.value.trim(),
    mode: state.mode,
    base_url: elements.baseUrl.value.trim(),
    model: elements.model.value.trim(),
    api_key: elements.apiKey.value.trim(),
  };

  elements.runButton.disabled = true;
  elements.status.textContent = "Agent 运行中...";

  try {
    const response = await fetch("/api/run", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });
    const result = await response.json();
    if (!response.ok || !result.ok) {
      throw new Error(result.error || "运行失败");
    }
    renderResult(result.data);
    elements.status.textContent = `完成：${result.data.run_id}`;
  } catch (error) {
    elements.status.textContent = `失败：${error.message}`;
  } finally {
    elements.runButton.disabled = false;
  }
}

elements.modeChips.forEach((chip) => {
  chip.addEventListener("click", () => setMode(chip.dataset.mode));
});
elements.runButton.addEventListener("click", runWorkflow);

setMode("mock");
